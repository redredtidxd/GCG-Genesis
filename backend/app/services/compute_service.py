"""GPU Watcher: monitoring protocol, transitions, eligible jobs and notifications.

This module is pure backend code and never imports torch. Agent credentials are
temporary bearer tokens stored only as SHA-256 hashes. State transitions are derived
only from fresh, explicitly authorized agent reports; stale snapshots become Unknown
and never report a GPU as available.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import ArtifactStore
from app.core.rate_limit import RedisError, backend as rate_limit_backend
from app.core.utils import new_id, utcnow
from app.engine.config import TrainingConfig, compatibility_errors
from app.engine.registry import ArchitectureError, default_registry
from app.models.artifact import Artifact
from app.models.compute import (
    ComputeAgentToken,
    ComputeEnvironment,
    ComputeEvent,
    ComputeGpuDevice,
)
from app.models.dataset import Dataset, DatasetVersion
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.schemas.compute import (
    AgentDatasetItem,
    AgentDatasetListResponse,
    AgentDisconnectRequest,
    AgentDisconnectResponse,
    AgentHeartbeatRequest,
    AgentHeartbeatResponse,
    AgentPairRequest,
    AgentPairResponse,
    ComputeEnvironmentCreate,
    ComputeEnvironmentListResponse,
    ComputeEnvironmentResponse,
    ComputeEventListResponse,
    ComputeEventResponse,
    ComputeSummaryResponse,
    EligibleJobResponse,
    GpuDeviceResponse,
    PairingCodeResponse,
    WorkloadResponse,
)
from app.schemas.model import ModelConfig
from app.services import artifact_service, audit_service, notification_service

PROVIDERS = (
    "colab",
    "kaggle",
    "runpod",
    "vast_ai",
    "lambda_labs",
    "paperspace",
    "lightning_ai",
    "custom",
    "local",
    "remote_linux",
)
TRAINING_JOB_KIND = "training.run"
GPU_AVAILABLE_MAX_UTILIZATION = 10.0
GPU_AVAILABLE_MAX_MEMORY_RATIO = 0.10
MAX_RUNNING_JOBS_PER_ENVIRONMENT = 200


# ---------------------------------------------------------------------------
# Rate limiting / throttling
# ---------------------------------------------------------------------------


class SlidingWindowLimiter:
    """Rate limiter shared through Redis when configured, memory otherwise."""

    def __init__(self, name: str = "sliding") -> None:
        self.name = name
        self._events: dict[str, deque[float]] = {}

    def clear(self) -> None:
        store = rate_limit_backend()
        if store is not None:
            try:
                store.delete_prefix(f"{self.name}:")
            except RedisError:
                pass
        self._events.clear()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: float,
        now: float | None = None,
    ) -> tuple[bool, int]:
        if now is None:
            store = rate_limit_backend()
            if store is not None:
                try:
                    count, ttl = store.increment(
                        f"{self.name}:{key}", max(1, int(window_seconds))
                    )
                    if count > limit:
                        return False, max(1, ttl)
                    return True, 0
                except RedisError:
                    pass
        current = time.monotonic() if now is None else now
        events = self._events.setdefault(key, deque())
        while events and current - events[0] >= window_seconds:
            events.popleft()
        if len(events) >= limit:
            retry_after = max(1, int(window_seconds - (current - events[0])) + 1)
            return False, retry_after
        events.append(current)
        return True, 0


class HeartbeatThrottle:
    """Minimum interval between accepted heartbeats per environment."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}

    def clear(self) -> None:
        self._last.clear()

    def allow(
        self, key: str, *, min_interval_seconds: float, now: float | None = None
    ) -> tuple[bool, int]:
        if min_interval_seconds <= 0:
            return True, 0
        current = time.monotonic() if now is None else now
        previous = self._last.get(key)
        if previous is not None and current - previous < min_interval_seconds:
            retry_after = max(
                1, int(min_interval_seconds - (current - previous)) + 1
            )
            return False, retry_after
        self._last[key] = current
        return True, 0


pairing_limiter = SlidingWindowLimiter("pairing")
heartbeat_throttle = HeartbeatThrottle()


def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _new_secret(prefix: str) -> str:
    return f"gcg_{prefix}_{secrets.token_urlsafe(24)}"


def _heartbeat_interval_seconds() -> int:
    timeout = get_settings().compute_heartbeat_timeout_seconds
    return max(1, min(20, timeout // 3))


def _agent_token_ttl_seconds() -> int:
    return get_settings().agent_token_ttl_minutes * 60


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _settings():
    return get_settings()


def _owned_environment(
    db: Session, owner_id: str, environment_id: str, *, lock: bool = False
) -> ComputeEnvironment:
    statement = select(ComputeEnvironment).where(
        ComputeEnvironment.id == environment_id,
        ComputeEnvironment.owner_id == owner_id,
    )
    if lock:
        statement = statement.with_for_update()
    env = db.scalar(statement)
    if env is None:
        raise AppError(
            status_code=404,
            code="compute_environment_not_found",
            message="Compute environment not found.",
        )
    return env


def _environment_gpus(db: Session, environment_id: str) -> list[ComputeGpuDevice]:
    return list(
        db.scalars(
            select(ComputeGpuDevice)
            .where(ComputeGpuDevice.environment_id == environment_id)
            .order_by(ComputeGpuDevice.device_index.asc())
        )
    )


def _gpu_status(
    env: ComputeEnvironment,
    gpu: ComputeGpuDevice,
    now: datetime,
    timeout_seconds: int,
) -> str:
    if env.status != "connected" or env.runtime_status != "active":
        return "unknown"
    if not gpu.present or gpu.last_seen_at is None:
        return "unknown"
    if (now - gpu.last_seen_at).total_seconds() > timeout_seconds:
        return "unknown"
    return gpu.last_status if gpu.last_status in ("available", "occupied") else "unknown"


def _derive_gpu_status(
    *,
    workload_kind: str,
    runtime_status: str,
    utilization_percent: float | None,
    memory_used_mb: int | None,
    memory_total_mb: int,
    present: bool = True,
) -> str:
    """Compute availability from a fresh report. Unknown never becomes available."""

    if not present or runtime_status != "active":
        return "unknown"
    if workload_kind in ("genesis_job", "external"):
        return "occupied"
    if workload_kind != "idle":
        return "unknown"
    if (
        utilization_percent is None
        or memory_used_mb is None
        or memory_total_mb <= 0
    ):
        return "unknown"
    if (
        utilization_percent <= GPU_AVAILABLE_MAX_UTILIZATION
        and memory_used_mb <= memory_total_mb * GPU_AVAILABLE_MAX_MEMORY_RATIO
    ):
        return "available"
    return "occupied"


def _record_event(
    db: Session,
    env: ComputeEnvironment,
    *,
    revision: int,
    event_type: str,
    summary: str,
    device_index: int | None = None,
    details: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> ComputeEvent | None:
    dedupe_key = f"{env.id}:{revision}:{event_type}:{device_index if device_index is not None else 'env'}"
    existing = db.scalar(
        select(ComputeEvent.id).where(
            ComputeEvent.owner_id == env.owner_id, ComputeEvent.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return None
    occurred_at = created_at or utcnow()
    event = ComputeEvent(
        id=new_id(),
        owner_id=env.owner_id,
        environment_id=env.id,
        device_index=device_index,
        event_type=event_type,
        summary=summary[:300],
        details=details,
        dedupe_key=dedupe_key,
        created_at=occurred_at,
    )
    db.add(event)
    audit_service.record(
        db,
        owner_id=env.owner_id,
        actor_id=env.owner_id,
        action=f"compute.{event_type.replace('.', '_')}",
        resource_type="compute_environment",
        resource_id=env.id,
        summary=summary,
        details={
            "environment_id": env.id,
            "revision": revision,
            "device_index": device_index,
            **(details or {}),
        },
    )
    return event


def _notify(
    db: Session,
    env: ComputeEnvironment,
    *,
    revision: int,
    event_type: str,
    category: str,
    title: str,
    body: str,
    severity: str = "info",
    device_index: int | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    created_at: datetime | None = None,
) -> None:
    suffix = device_index if device_index is not None else "env"
    extra = f":{resource_id}" if resource_id else ""
    notification_service.notify(
        db,
        owner_id=env.owner_id,
        event_type=event_type,
        category=category,
        title=title,
        body=body,
        severity=severity,
        environment_id=env.id,
        resource_type=resource_type,
        resource_id=resource_id,
        dedupe_key=f"{env.id}:{revision}:{event_type}:{suffix}{extra}",
        created_at=created_at,
    )


def _running_jobs_for_environment(db: Session, env: ComputeEnvironment) -> list[Job]:
    jobs = list(
        db.scalars(
            select(Job)
            .where(
                Job.owner_id == env.owner_id,
                Job.kind == TRAINING_JOB_KIND,
                Job.state == "running",
            )
            .limit(MAX_RUNNING_JOBS_PER_ENVIRONMENT)
        )
    )
    return [
        job
        for job in jobs
        if isinstance(job.params, dict) and job.params.get("environment_id") == env.id
    ]


def _disconnect_environment(
    db: Session,
    env: ComputeEnvironment,
    now: datetime,
    *,
    reason: str,
    summary_override: str | None = None,
) -> int | None:
    """Move an environment to disconnected, invalidate GPU availability and notify."""

    if env.status == "disconnected":
        return None
    was_connected = env.status == "connected"
    env.status = "disconnected"
    env.updated_at = now
    # Without fresh agent reports the runtime state is unverified unless a
    # termination was explicitly reported (that path sets "terminated" first).
    if env.runtime_status != "terminated":
        env.runtime_status = "unknown"
    env.workload_kind = "unknown"
    env.workload_job_id = None
    env.state_revision += 1
    revision = env.state_revision

    gpus = _environment_gpus(db, env.id)
    for gpu in gpus:
        if gpu.last_status == "available":
            _record_event(
                db,
                env,
                revision=revision,
                event_type="gpu.unavailable",
                device_index=gpu.device_index,
                summary=f"GPU {gpu.device_index} is no longer available because the environment disconnected.",
                details={"reason": reason},
                created_at=now,
            )
        gpu.last_status = "unknown"
        gpu.updated_at = now

    if was_connected:
        timeout = _settings().compute_heartbeat_timeout_seconds
        default_summary = (
            f"{env.name} disconnected: no valid heartbeat was received for more than "
            f"{timeout} seconds."
            if reason == "heartbeat_timeout"
            else f"{env.name} disconnected ({reason})."
        )
        summary = summary_override or default_summary
        _record_event(
            db,
            env,
            revision=revision,
            event_type="environment.disconnected",
            summary=summary,
            details={"reason": reason},
            created_at=now,
        )
        _notify(
            db,
            env,
            revision=revision,
            event_type="environment.disconnected",
            category="session_disconnected",
            title=f"{env.name} disconnected",
            body=summary,
            severity="warning",
            created_at=now,
        )
        for job in _running_jobs_for_environment(db, env):
            body = (
                f"Training job '{job.title}' can no longer continue because {env.name} "
                "disconnected. No automatic restart was attempted."
            )
            notification_service.notify(
                db,
                owner_id=env.owner_id,
                event_type="job.interrupted",
                category="job_interrupted",
                title=f"Training job interrupted: {job.title}",
                body=body,
                severity="critical",
                environment_id=env.id,
                resource_type="job",
                resource_id=job.id,
                dedupe_key=f"{env.id}:{revision}:job.interrupted:{job.id}",
                created_at=now,
            )
    return revision


def _apply_terminated(
    db: Session, env: ComputeEnvironment, now: datetime, *, reason: str
) -> None:
    previous_runtime = env.runtime_status
    env.runtime_status = "terminated"
    env.updated_at = now
    if env.status == "connected":
        _disconnect_environment(db, env, now, reason="runtime_terminated")
    elif previous_runtime != "terminated":
        env.state_revision += 1
    if previous_runtime == "terminated":
        return
    revision = env.state_revision
    summary = f"The runtime on {env.name} reported that it terminated."
    _record_event(
        db,
        env,
        revision=revision,
        event_type="runtime.terminated",
        summary=summary,
        details={"reason": reason},
        created_at=now,
    )
    _notify(
        db,
        env,
        revision=revision,
        event_type="runtime.terminated",
        category="runtime_terminated",
        title=f"Runtime terminated on {env.name}",
        body=summary,
        severity="warning",
        created_at=now,
    )


def reconcile_stale_environments(
    db: Session, owner_id: str | None = None, *, now: datetime | None = None
) -> int:
    """Persist stale transitions for connected environments whose heartbeat expired."""

    current = now or utcnow()
    timeout = _settings().compute_heartbeat_timeout_seconds
    cutoff = current - timedelta(seconds=timeout)
    conditions = [
        ComputeEnvironment.status == "connected",
        (ComputeEnvironment.last_heartbeat_at.is_(None))
        | (ComputeEnvironment.last_heartbeat_at < cutoff),
    ]
    if owner_id is not None:
        conditions.append(ComputeEnvironment.owner_id == owner_id)
    envs = list(
        db.scalars(
            select(ComputeEnvironment).where(*conditions).with_for_update()
        )
    )
    changed = 0
    for env in envs:
        revision = _disconnect_environment(
            db, env, current, reason="heartbeat_timeout"
        )
        if revision is not None:
            changed += 1
    if changed:
        db.commit()
    return changed


# ---------------------------------------------------------------------------
# Queued training jobs: compatibility inspection only, never auto-start
# ---------------------------------------------------------------------------


def _static_job_requirements(
    db: Session, owner_id: str, job: Job
) -> dict[str, Any]:
    params = job.params if isinstance(job.params, dict) else {}
    reasons: list[str] = []
    required_memory_mb: int | None = None

    raw_memory = params.get("required_memory_mb")
    if raw_memory is not None:
        if (
            isinstance(raw_memory, bool)
            or not isinstance(raw_memory, int)
            or raw_memory <= 0
            or raw_memory > 1_048_576
        ):
            reasons.append("required_memory_mb must be a positive integer up to 1048576.")
        else:
            required_memory_mb = raw_memory

    model_config: ModelConfig | None = None
    model_version_id = params.get("model_version_id")
    if not isinstance(model_version_id, str) or not model_version_id:
        reasons.append("Model version is not specified.")
    else:
        version = db.scalar(
            select(ModelVersion)
            .join(RegisteredModel, RegisteredModel.id == ModelVersion.model_id)
            .where(
                ModelVersion.id == model_version_id,
                RegisteredModel.owner_id == owner_id,
            )
        )
        if version is None:
            reasons.append("Model version is missing or not owned by this workspace.")
        else:
            try:
                model_config = ModelConfig.model_validate(version.config)
            except Exception:
                reasons.append("Model configuration is invalid.")
            if model_config is not None:
                try:
                    default_registry.get(model_config.architecture)
                except ArchitectureError:
                    reasons.append(
                        f"Architecture '{model_config.architecture}' is not supported by this build."
                    )

    dataset_version_id = params.get("dataset_version_id")
    if not isinstance(dataset_version_id, str) or not dataset_version_id:
        reasons.append("Dataset version is not specified.")
    else:
        dataset_version = db.scalar(
            select(DatasetVersion)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == dataset_version_id,
                Dataset.owner_id == owner_id,
            )
        )
        if dataset_version is None:
            reasons.append("Dataset version is missing or not owned by this workspace.")
        else:
            artifact = db.scalar(
                select(Artifact).where(
                    Artifact.id == dataset_version.source_artifact_id,
                    Artifact.owner_id == owner_id,
                )
            )
            if artifact is None:
                reasons.append("Dataset source artifact metadata is missing.")
            else:
                try:
                    file_exists = artifact_service.get_store().exists(artifact.storage_key)
                except ValueError:
                    file_exists = False
                if not file_exists:
                    reasons.append("Dataset source artifact file is missing from storage.")

    raw_training = params.get("training_config")
    if raw_training is not None and model_config is not None:
        try:
            training_config = TrainingConfig.model_validate(raw_training)
        except Exception:
            reasons.append("training_config is invalid.")
        else:
            for error in compatibility_errors(training_config, model_config):
                reasons.append(f"{error['field']}: {error['message']}")

    pinned_environment_id = params.get("environment_id")
    if not isinstance(pinned_environment_id, str) or not pinned_environment_id:
        pinned_environment_id = None

    return {
        "reasons": reasons,
        "required_memory_mb": required_memory_mb,
        "pinned_environment_id": pinned_environment_id,
    }


def _queued_training_jobs(
    db: Session, owner_id: str
) -> list[tuple[Job, str]]:
    return list(
        db.execute(
            select(Job, Project.name)
            .join(Project, Project.id == Job.project_id)
            .where(
                Job.owner_id == owner_id,
                Project.owner_id == owner_id,
                Job.state == "queued",
                Job.kind == TRAINING_JOB_KIND,
            )
            .order_by(Job.created_at.asc(), Job.id.asc())
        ).all()
    )


def _evaluate_jobs_for_environment(
    env: ComputeEnvironment,
    gpus: list[ComputeGpuDevice],
    jobs: list[tuple[Job, str, dict[str, Any]]],
    *,
    now: datetime,
) -> list[EligibleJobResponse]:
    timeout = _settings().compute_heartbeat_timeout_seconds
    fresh = env.status == "connected" and env.runtime_status == "active"
    available = (
        [
            gpu
            for gpu in gpus
            if gpu.present and _gpu_status(env, gpu, now, timeout) == "available"
        ]
        if fresh
        else []
    )
    results: list[EligibleJobResponse] = []
    for job, project_name, static in jobs:
        reasons = list(static["reasons"])
        if env.status == "revoked":
            reasons.append("Environment is revoked.")
        elif not fresh:
            reasons.append("Environment is not connected and running.")
        pinned = static["pinned_environment_id"]
        if pinned is not None and pinned != env.id:
            reasons.append("Job is pinned to a different compute environment.")
        compatible_indexes: list[int] = []
        if fresh:
            if not available:
                reasons.append("No GPU is currently available in this environment.")
            else:
                needed = static["required_memory_mb"]
                compatible_indexes = [
                    gpu.device_index
                    for gpu in available
                    if needed is None or gpu.memory_total_mb >= needed
                ]
                if needed is not None and not compatible_indexes:
                    reasons.append(
                        f"No available GPU has at least {needed} MB of memory."
                    )
        eligible = fresh and not reasons and bool(compatible_indexes)
        results.append(
            EligibleJobResponse(
                job_id=job.id,
                title=job.title,
                project_id=job.project_id,
                project_name=project_name,
                state=job.state,
                eligible=eligible,
                reasons=reasons,
                required_memory_mb=static["required_memory_mb"],
                compatible_gpu_indexes=compatible_indexes,
            )
        )
    return results


def _evaluate_all_jobs(
    db: Session, owner_id: str
) -> list[tuple[Job, str, dict[str, Any]]]:
    return [
        (job, project_name, _static_job_requirements(db, owner_id, job))
        for job, project_name in _queued_training_jobs(db, owner_id)
    ]


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _environment_response(
    env: ComputeEnvironment,
    gpus: list[ComputeGpuDevice],
    jobs: list[tuple[Job, str, dict[str, Any]]],
    *,
    now: datetime,
) -> ComputeEnvironmentResponse:
    timeout = _settings().compute_heartbeat_timeout_seconds
    age_seconds: int | None = None
    if env.last_heartbeat_at is not None:
        age_seconds = max(0, int((now - env.last_heartbeat_at).total_seconds()))
    stale = env.status == "connected" and (
        env.last_heartbeat_at is None
        or (now - env.last_heartbeat_at).total_seconds() > timeout
    )
    gpu_items = [
        GpuDeviceResponse(
            device_index=gpu.device_index,
            name=gpu.name,
            memory_total_mb=gpu.memory_total_mb,
            memory_used_mb=gpu.memory_used_mb,
            free_memory_mb=(
                max(0, gpu.memory_total_mb - gpu.memory_used_mb)
                if gpu.memory_used_mb is not None
                else None
            ),
            utilization_percent=gpu.utilization_percent,
            present=bool(gpu.present and env.status == "connected"),
            status=_gpu_status(env, gpu, now, timeout),
            last_seen_at=gpu.last_seen_at,
        )
        for gpu in sorted(gpus, key=lambda item: item.device_index)
    ]
    return ComputeEnvironmentResponse(
        id=env.id,
        name=env.name,
        provider=env.provider,
        status=env.status,
        runtime_status=env.runtime_status,
        workload=WorkloadResponse(
            kind=env.workload_kind,
            job_id=env.workload_job_id,
        ),
        agent_version=env.agent_version,
        last_heartbeat_at=env.last_heartbeat_at,
        heartbeat_age_seconds=age_seconds,
        heartbeat_timeout_seconds=timeout,
        stale=stale,
        gpus=gpu_items,
        eligible_jobs=_evaluate_jobs_for_environment(env, gpus, jobs, now=now),
        connected_at=env.connected_at,
        revoked_at=env.revoked_at,
        created_at=env.created_at,
        updated_at=env.updated_at,
    )


# ---------------------------------------------------------------------------
# Owner operations
# ---------------------------------------------------------------------------


def _issue_pairing_code(env: ComputeEnvironment, now: datetime) -> tuple[str, datetime]:
    settings = _settings()
    code = _new_secret("pair")
    expires_at = now + timedelta(minutes=settings.pairing_code_ttl_minutes)
    env.pairing_code_hash = _hash_secret(code)
    env.pairing_expires_at = expires_at
    env.updated_at = now
    return code, expires_at


def _revoke_tokens(db: Session, env: ComputeEnvironment, now: datetime) -> None:
    db.execute(
        update(ComputeAgentToken)
        .where(
            ComputeAgentToken.environment_id == env.id,
            ComputeAgentToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


def create_environment(
    db: Session, owner_id: str, actor_id: str, payload: ComputeEnvironmentCreate
) -> PairingCodeResponse:
    if payload.provider not in PROVIDERS:  # pragma: no cover - schema literal guards this
        raise AppError(status_code=422, code="provider_invalid", message="Unsupported provider.")

    now = utcnow()
    env = ComputeEnvironment(
        id=new_id(),
        owner_id=owner_id,
        name=payload.name,
        provider=payload.provider,
        status="pending",
        runtime_status="unknown",
        workload_kind="unknown",
        state_revision=0,
        created_at=now,
        updated_at=now,
    )
    pairing_code, expires_at = _issue_pairing_code(env, now)
    db.add(env)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="compute.environment_created",
        resource_type="compute_environment",
        resource_id=env.id,
        summary=f"Created compute environment {env.name} ({env.provider}).",
        details={"provider": env.provider, "name": env.name},
    )
    db.commit()
    db.refresh(env)
    jobs = _evaluate_all_jobs(db, owner_id)
    return PairingCodeResponse(
        environment=_environment_response(env, [], jobs, now=now),
        pairing_code=pairing_code,
        pairing_expires_at=expires_at,
        pairing_code_ttl_minutes=_settings().pairing_code_ttl_minutes,
        message=(
            "Run the official Genesis agent with this one-time pairing code before it expires. "
            "The code is shown only once."
        ),
    )


def issue_pairing_code(
    db: Session, owner_id: str, actor_id: str, environment_id: str
) -> PairingCodeResponse:
    env = _owned_environment(db, owner_id, environment_id)
    if env.status == "revoked":
        raise AppError(
            status_code=409,
            code="compute_environment_revoked",
            message="This compute environment is revoked. Create a new environment to reconnect.",
        )
    now = utcnow()
    if env.status == "connected":
        _disconnect_environment(db, env, now, reason="pairing_code_reissued")
    pairing_code, expires_at = _issue_pairing_code(env, now)
    _revoke_tokens(db, env, now)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="compute.pairing_code_issued",
        resource_type="compute_environment",
        resource_id=env.id,
        summary=f"Issued a new one-time pairing code for {env.name}.",
        details={"environment_id": env.id, "previous_agent_tokens_revoked": True},
    )
    db.commit()
    db.refresh(env)
    gpus = _environment_gpus(db, env.id)
    jobs = _evaluate_all_jobs(db, owner_id)
    return PairingCodeResponse(
        environment=_environment_response(env, gpus, jobs, now=now),
        pairing_code=pairing_code,
        pairing_expires_at=expires_at,
        pairing_code_ttl_minutes=_settings().pairing_code_ttl_minutes,
        message=(
            "New pairing code issued. Existing agent tokens for this environment were revoked."
        ),
    )


def revoke_environment(
    db: Session, owner_id: str, actor_id: str, environment_id: str
) -> ComputeEnvironmentResponse:
    env = _owned_environment(db, owner_id, environment_id, lock=True)
    now = utcnow()
    if env.status == "revoked":
        gpus = _environment_gpus(db, env.id)
        jobs = _evaluate_all_jobs(db, owner_id)
        return _environment_response(env, gpus, jobs, now=now)
    _disconnect_environment(db, env, now, reason="environment_revoked")
    env.status = "revoked"
    env.revoked_at = now
    env.runtime_status = "unknown"
    env.workload_kind = "unknown"
    env.workload_job_id = None
    env.pairing_code_hash = None
    env.pairing_expires_at = None
    env.updated_at = now
    env.state_revision += 1
    _revoke_tokens(db, env, now)
    for gpu in _environment_gpus(db, env.id):
        gpu.last_status = "unknown"
        gpu.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="compute.environment_revoked",
        resource_type="compute_environment",
        resource_id=env.id,
        summary=f"Revoked compute environment {env.name}.",
        details={"environment_id": env.id, "agent_tokens_revoked": True},
    )
    db.commit()
    db.refresh(env)
    jobs = _evaluate_all_jobs(db, owner_id)
    return _environment_response(env, _environment_gpus(db, env.id), jobs, now=now)


def list_environments(
    db: Session, owner_id: str, *, now: datetime | None = None
) -> ComputeEnvironmentListResponse:
    current = now or utcnow()
    reconcile_stale_environments(db, owner_id, now=current)
    envs = list(
        db.scalars(
            select(ComputeEnvironment)
            .where(ComputeEnvironment.owner_id == owner_id)
            .order_by(ComputeEnvironment.created_at.desc(), ComputeEnvironment.id.desc())
        )
    )
    jobs = _evaluate_all_jobs(db, owner_id)
    items = [
        _environment_response(env, _environment_gpus(db, env.id), jobs, now=current)
        for env in envs
    ]
    return ComputeEnvironmentListResponse(items=items, total=len(items))


def get_environment(
    db: Session, owner_id: str, environment_id: str, *, now: datetime | None = None
) -> ComputeEnvironmentResponse:
    current = now or utcnow()
    reconcile_stale_environments(db, owner_id, now=current)
    env = _owned_environment(db, owner_id, environment_id)
    jobs = _evaluate_all_jobs(db, owner_id)
    return _environment_response(
        env, _environment_gpus(db, env.id), jobs, now=current
    )


def compute_summary(
    db: Session, owner_id: str, *, now: datetime | None = None
) -> ComputeSummaryResponse:
    current = now or utcnow()
    reconcile_stale_environments(db, owner_id, now=current)
    envs = list(
        db.scalars(
            select(ComputeEnvironment).where(ComputeEnvironment.owner_id == owner_id)
        )
    )
    counts = {"pending": 0, "connected": 0, "disconnected": 0, "revoked": 0}
    for env in envs:
        counts[env.status] = counts.get(env.status, 0) + 1

    gpus_total = 0
    gpus_available = 0
    available_by_env: dict[str, list[ComputeGpuDevice]] = {}
    for env in envs:
        if env.status == "revoked":
            continue
        gpus = _environment_gpus(db, env.id)
        if env.status == "connected":
            available_by_env[env.id] = [
                gpu
                for gpu in gpus
                if gpu.present and _gpu_status(env, gpu, current, _settings().compute_heartbeat_timeout_seconds) == "available"
            ]
        for gpu in gpus:
            if gpu.present and env.status == "connected":
                gpus_total += 1
                if gpu in available_by_env.get(env.id, []):
                    gpus_available += 1

    static_jobs = _evaluate_all_jobs(db, owner_id)
    eligible_ids: set[str] = set()
    for env in envs:
        if env.status != "connected" or env.runtime_status != "active":
            continue
        results = _evaluate_jobs_for_environment(
            env, _environment_gpus(db, env.id), static_jobs, now=current
        )
        eligible_ids.update(item.job_id for item in results if item.eligible)

    return ComputeSummaryResponse(
        environments_total=len(envs),
        environments_connected=counts["connected"],
        environments_disconnected=counts["disconnected"],
        environments_pending=counts["pending"],
        environments_revoked=counts["revoked"],
        gpus_total=gpus_total,
        gpus_available=gpus_available,
        queued_training_jobs=len(static_jobs),
        eligible_jobs=len(eligible_ids),
        generated_at=current,
    )


def list_events(
    db: Session,
    owner_id: str,
    *,
    environment_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ComputeEventListResponse:
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    conditions = [ComputeEvent.owner_id == owner_id]
    if environment_id:
        _owned_environment(db, owner_id, environment_id)
        conditions.append(ComputeEvent.environment_id == environment_id)
    from sqlalchemy import func

    total = db.scalar(select(func.count(ComputeEvent.id)).where(*conditions)) or 0
    rows = db.scalars(
        select(ComputeEvent)
        .where(*conditions)
        .order_by(ComputeEvent.created_at.desc(), ComputeEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ComputeEventListResponse(
        items=[
            ComputeEventResponse(
                id=row.id,
                environment_id=row.environment_id,
                device_index=row.device_index,
                event_type=row.event_type,
                summary=row.summary,
                details=row.details,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
    )


# ---------------------------------------------------------------------------
# Agent protocol
# ---------------------------------------------------------------------------


def pair_agent(
    db: Session, payload: AgentPairRequest, *, client_key: str = "unknown"
) -> AgentPairResponse:
    settings = _settings()
    allowed, retry_after = pairing_limiter.check(
        f"pair:{client_key}",
        limit=settings.pairing_rate_limit_per_minute,
        window_seconds=60,
    )
    if not allowed:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many pairing attempts. Wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )

    now = utcnow()
    code_hash = _hash_secret(payload.pairing_code.strip())
    env = db.scalar(
        select(ComputeEnvironment).where(
            ComputeEnvironment.pairing_code_hash == code_hash
        )
    )
    if (
        env is None
        or env.status == "revoked"
        or env.pairing_expires_at is None
        or env.pairing_expires_at <= now
    ):
        raise AppError(
            status_code=401,
            code="pairing_code_invalid",
            message="The pairing code is invalid, expired, or already used. Generate a new code in Genesis.",
        )

    # One-time use: clear the code before issuing the token.
    env.pairing_code_hash = None
    env.pairing_expires_at = None
    env.updated_at = now
    if env.status == "disconnected":
        env.status = "pending"
    _revoke_tokens(db, env, now)

    raw_token = _new_secret("agent")
    expires_at = now + timedelta(seconds=_agent_token_ttl_seconds())
    token = ComputeAgentToken(
        id=new_id(),
        environment_id=env.id,
        owner_id=env.owner_id,
        token_hash=_hash_secret(raw_token),
        created_at=now,
        expires_at=expires_at,
    )
    db.add(token)
    audit_service.record(
        db,
        owner_id=env.owner_id,
        actor_id=env.owner_id,
        action="compute.agent_paired",
        resource_type="compute_environment",
        resource_id=env.id,
        summary=f"Authorized Genesis agent for {env.name}.",
        details={
            "environment_id": env.id,
            "agent_version": payload.agent_version,
            "token_expires_at": expires_at.isoformat(),
        },
    )
    db.commit()
    return AgentPairResponse(
        environment_id=env.id,
        environment_name=env.name,
        agent_token=raw_token,
        token_expires_at=expires_at,
        token_ttl_seconds=_agent_token_ttl_seconds(),
        heartbeat_interval_seconds=_heartbeat_interval_seconds(),
        message=(
            "Pairing succeeded. Send heartbeats with 'Authorization: Bearer <agent_token>'. "
            "The token expires and must not be shared."
        ),
    )


def _resolve_agent_token(
    db: Session, raw_token: str
) -> tuple[ComputeAgentToken, ComputeEnvironment]:
    if not raw_token:
        raise AppError(
            status_code=401,
            code="agent_token_invalid",
            message="An agent token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    now = utcnow()
    token = db.scalar(
        select(ComputeAgentToken).where(
            ComputeAgentToken.token_hash == _hash_secret(raw_token)
        )
    )
    if token is None or token.revoked_at is not None or token.expires_at <= now:
        raise AppError(
            status_code=401,
            code="agent_token_invalid",
            message="The agent token is invalid, expired, or revoked. Pair the agent again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    env = db.scalar(
        select(ComputeEnvironment).where(ComputeEnvironment.id == token.environment_id)
    )
    if (
        env is None
        or env.owner_id != token.owner_id
        or env.status == "revoked"
        or env.revoked_at is not None
    ):
        raise AppError(
            status_code=401,
            code="agent_token_invalid",
            message="The agent token is no longer valid for this environment.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token, env


def list_agent_datasets(
    db: Session, raw_token: str
) -> AgentDatasetListResponse:
    """List the paired account's dataset versions for the GPU Watcher agent."""

    token, _env = _resolve_agent_token(db, raw_token)
    rows = db.execute(
        select(Dataset, DatasetVersion)
        .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.id)
        .where(Dataset.owner_id == token.owner_id)
        .order_by(DatasetVersion.created_at.desc(), DatasetVersion.id.desc())
        .limit(100)
    ).all()
    return AgentDatasetListResponse(
        items=[
            AgentDatasetItem(
                dataset_id=dataset.id,
                dataset_name=dataset.name,
                dataset_identifier=dataset.identifier,
                version_id=version.id,
                version=version.version,
                format=version.format,
                source_filename=version.source_filename,
                byte_size=version.byte_size,
                sha256=version.sha256,
                record_count=version.record_count,
                created_at=version.created_at,
            )
            for dataset, version in rows
        ],
        total=len(rows),
    )


def resolve_agent_dataset_file(
    db: Session,
    raw_token: str,
    dataset_id: str,
    *,
    version_id: str | None = None,
) -> tuple[Path, str]:
    """Return the stored source file for one owner-authorized dataset version."""

    token, _env = _resolve_agent_token(db, raw_token)
    dataset = db.scalar(
        select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.owner_id == token.owner_id,
        )
    )
    if dataset is None:
        raise AppError(
            status_code=404,
            code="agent_dataset_not_found",
            message="Dataset not found for this account.",
        )
    statement = select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id)
    if version_id:
        statement = statement.where(DatasetVersion.id == version_id)
    version = db.scalar(
        statement.order_by(DatasetVersion.created_at.desc(), DatasetVersion.id.desc()).limit(1)
    )
    if version is None:
        raise AppError(
            status_code=404,
            code="agent_dataset_not_found",
            message="Dataset version not found for this account.",
        )
    artifact = db.scalar(
        select(Artifact).where(
            Artifact.id == version.source_artifact_id,
            Artifact.owner_id == token.owner_id,
        )
    )
    if artifact is None:
        raise AppError(
            status_code=404,
            code="agent_dataset_not_found",
            message="Dataset source file is not available.",
        )
    try:
        path = ArtifactStore(get_settings().artifact_root).path_for(artifact.storage_key)
    except ValueError:
        path = Path("/nonexistent")
    if not path.is_file():
        raise AppError(
            status_code=404,
            code="agent_dataset_not_found",
            message="Dataset source file is missing from storage.",
        )
    return path, version.source_filename


def _lock_environment(db: Session, env: ComputeEnvironment) -> ComputeEnvironment:
    locked = db.scalar(
        select(ComputeEnvironment)
        .where(ComputeEnvironment.id == env.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked is None or locked.status == "revoked":
        raise AppError(
            status_code=401,
            code="agent_token_invalid",
            message="The compute environment is no longer available.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return locked


def _check_heartbeat_throttle(env_id: str) -> None:
    allowed, retry_after = heartbeat_throttle.allow(
        env_id,
        min_interval_seconds=_settings().compute_heartbeat_min_interval_ms / 1000.0,
    )
    if not allowed:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Heartbeats are arriving too quickly. Slow down to the advertised interval.",
            headers={"Retry-After": str(retry_after)},
        )


def _hardware_signature(items: list[tuple[int, str, int]]) -> list[dict[str, Any]]:
    return [
        {"device_index": index, "name": name, "memory_total_mb": total}
        for index, name, total in sorted(items)
    ]


def heartbeat_agent(
    db: Session, raw_token: str, payload: AgentHeartbeatRequest
) -> AgentHeartbeatResponse:
    now = utcnow()
    token, env_ref = _resolve_agent_token(db, raw_token)
    env = _lock_environment(db, env_ref)
    _check_heartbeat_throttle(env.id)

    # Materialize a pending stale transition before applying this new report.
    timeout_seconds = _settings().compute_heartbeat_timeout_seconds
    if (
        env.status == "connected"
        and env.last_heartbeat_at is not None
        and (now - env.last_heartbeat_at).total_seconds() > timeout_seconds
    ):
        _disconnect_environment(db, env, now, reason="heartbeat_timeout")

    previous_status = env.status
    previous_runtime = env.runtime_status
    had_heartbeat = env.last_heartbeat_at is not None
    token.last_used_at = now
    env.last_heartbeat_at = now
    env.agent_version = payload.agent_version
    env.updated_at = now
    env.state_revision += 1
    revision = env.state_revision

    if payload.runtime_status == "terminated":
        env.last_heartbeat_at = now
        _apply_terminated(db, env, now, reason="agent_reported_terminated")
        db.commit()
        return AgentHeartbeatResponse(
            environment_id=env.id,
            environment_status="disconnected",
            runtime_status="terminated",
            server_time=now,
            next_heartbeat_seconds=_heartbeat_interval_seconds(),
        )

    env.runtime_status = "active"
    env.workload_kind = payload.workload.kind
    env.workload_job_id = (
        payload.workload.job_id if payload.workload.kind == "genesis_job" else None
    )

    if previous_status != "connected":
        env.status = "connected"
        env.connected_at = now
        if previous_status == "disconnected":
            _record_event(
                db,
                env,
                revision=revision,
                event_type="environment.recovered",
                summary=f"{env.name} reconnected and resumed sending valid heartbeats.",
                details={"previous_status": previous_status},
                created_at=now,
            )
            _notify(
                db,
                env,
                revision=revision,
                event_type="environment.recovered",
                category="environment_recovered",
                title=f"{env.name} reconnected",
                body=f"{env.name} is reporting again after a disconnect.",
                created_at=now,
            )
        else:
            _record_event(
                db,
                env,
                revision=revision,
                event_type="environment.connected",
                summary=f"Genesis agent connected on {env.name} ({env.provider}).",
                details={"previous_status": previous_status},
                created_at=now,
            )
            _notify(
                db,
                env,
                revision=revision,
                event_type="environment.connected",
                category="environment_recovered",
                title=f"{env.name} connected",
                body=f"The authorized agent is reporting status for {env.name}.",
                created_at=now,
            )
    if previous_runtime == "terminated":
        _record_event(
            db,
            env,
            revision=revision,
            event_type="runtime.recovered",
            summary=f"Runtime on {env.name} recovered and is active again.",
            created_at=now,
        )
        _notify(
            db,
            env,
            revision=revision,
            event_type="runtime.recovered",
            category="environment_recovered",
            title=f"Runtime recovered on {env.name}",
            body=f"{env.name} reported an active runtime after a termination.",
            created_at=now,
        )

    existing = {
        gpu.device_index: gpu for gpu in _environment_gpus(db, env.id)
    }
    reported = {item.device_index: item for item in payload.gpus}
    old_signature = _hardware_signature(
        [
            (gpu.device_index, gpu.name, gpu.memory_total_mb)
            for gpu in existing.values()
            if gpu.present
        ]
    )
    new_signature = _hardware_signature(
        [
            (item.device_index, item.name, item.memory_total_mb)
            for item in payload.gpus
        ]
    )
    if had_heartbeat and old_signature != new_signature:
        hardware_summary = f"Hardware changed on {env.name}."
        _record_event(
            db,
            env,
            revision=revision,
            event_type="hardware.changed",
            summary=hardware_summary,
            details={"previous": old_signature, "current": new_signature},
            created_at=now,
        )
        _notify(
            db,
            env,
            revision=revision,
            event_type="hardware.changed",
            category="hardware_changed",
            title=f"Hardware changed on {env.name}",
            body=hardware_summary,
            created_at=now,
        )

    newly_available: list[int] = []
    for item in payload.gpus:
        gpu = existing.get(item.device_index)
        previous_gpu_status = gpu.last_status if gpu is not None else "unknown"
        new_status = _derive_gpu_status(
            workload_kind=env.workload_kind,
            runtime_status="active",
            utilization_percent=item.utilization_percent,
            memory_used_mb=item.memory_used_mb,
            memory_total_mb=item.memory_total_mb,
        )
        if gpu is None:
            gpu = ComputeGpuDevice(
                id=new_id(),
                environment_id=env.id,
                owner_id=env.owner_id,
                device_index=item.device_index,
                created_at=now,
            )
            db.add(gpu)
            existing[item.device_index] = gpu
        gpu.name = item.name
        gpu.memory_total_mb = item.memory_total_mb
        gpu.memory_used_mb = item.memory_used_mb
        gpu.utilization_percent = item.utilization_percent
        gpu.present = True
        gpu.last_status = new_status
        gpu.last_seen_at = now
        gpu.updated_at = now

        if new_status == "available" and previous_gpu_status != "available":
            newly_available.append(item.device_index)
            free_memory = (
                max(0, item.memory_total_mb - item.memory_used_mb)
                if item.memory_used_mb is not None
                else None
            )
            gpu_summary = (
                f"GPU {item.device_index} ({item.name}) is available on {env.name}."
            )
            _record_event(
                db,
                env,
                revision=revision,
                event_type="gpu.available",
                device_index=item.device_index,
                summary=gpu_summary,
                details={
                    "name": item.name,
                    "memory_total_mb": item.memory_total_mb,
                    "memory_free_mb": free_memory,
                    "utilization_percent": item.utilization_percent,
                },
                created_at=now,
            )
            _notify(
                db,
                env,
                revision=revision,
                event_type="gpu.available",
                category="gpu_available",
                title=f"GPU {item.device_index} available on {env.name}",
                body=(
                    f"{item.name} · {free_memory if free_memory is not None else 'unknown'} MB free "
                    f"of {item.memory_total_mb} MB."
                ),
                device_index=item.device_index,
                created_at=now,
            )
        elif previous_gpu_status == "available" and new_status != "available":
            unavailable_summary = (
                f"GPU {item.device_index} on {env.name} is no longer available "
                f"({new_status})."
            )
            _record_event(
                db,
                env,
                revision=revision,
                event_type="gpu.unavailable",
                device_index=item.device_index,
                summary=unavailable_summary,
                details={
                    "status": new_status,
                    "utilization_percent": item.utilization_percent,
                    "memory_used_mb": item.memory_used_mb,
                },
                created_at=now,
            )
            _notify(
                db,
                env,
                revision=revision,
                event_type="gpu.unavailable",
                category="gpu_unavailable",
                title=f"GPU {item.device_index} unavailable on {env.name}",
                body=unavailable_summary,
                severity="warning",
                device_index=item.device_index,
                created_at=now,
            )

    for index, gpu in existing.items():
        if index in reported or not gpu.present:
            continue
        if gpu.last_status == "available":
            _record_event(
                db,
                env,
                revision=revision,
                event_type="gpu.unavailable",
                device_index=index,
                summary=f"GPU {index} disappeared from {env.name}.",
                details={"reason": "removed_from_report"},
                created_at=now,
            )
        gpu.present = False
        gpu.memory_used_mb = None
        gpu.utilization_percent = None
        gpu.last_status = "unknown"
        gpu.last_seen_at = now
        gpu.updated_at = now

    if newly_available:
        queued = _evaluate_all_jobs(db, env.owner_id)
        if queued:
            db.flush()
            gpu_rows = list(existing.values())
            evaluations = _evaluate_jobs_for_environment(
                env, gpu_rows, queued, now=now
            )
            for evaluation in evaluations:
                if not evaluation.eligible:
                    continue
                indexes = ", ".join(str(i) for i in evaluation.compatible_gpu_indexes)
                body = (
                    f"'{evaluation.title}' is compatible with {env.name} "
                    f"(GPU {indexes}). Genesis did not start it automatically; "
                    "explicit authorization is required."
                )
                notification_service.notify(
                    db,
                    owner_id=env.owner_id,
                    event_type="job.eligible",
                    category="job_eligible",
                    title="Compatible GPU available for pending job",
                    body=body,
                    environment_id=env.id,
                    resource_type="job",
                    resource_id=evaluation.job_id,
                    dedupe_key=f"{env.id}:{revision}:job.eligible:{evaluation.job_id}",
                    created_at=now,
                )

    db.commit()
    db.refresh(env)
    return AgentHeartbeatResponse(
        environment_id=env.id,
        environment_status="connected",
        runtime_status="active",
        server_time=now,
        next_heartbeat_seconds=_heartbeat_interval_seconds(),
    )


def disconnect_agent(
    db: Session, raw_token: str, payload: AgentDisconnectRequest
) -> AgentDisconnectResponse:
    now = utcnow()
    token, env_ref = _resolve_agent_token(db, raw_token)
    env = _lock_environment(db, env_ref)
    token.last_used_at = now
    env.updated_at = now
    if payload.runtime_status == "terminated":
        _apply_terminated(db, env, now, reason=payload.reason)
        env.last_heartbeat_at = now
    else:
        _disconnect_environment(db, env, now, reason=payload.reason)
        env.workload_kind = "unknown"
        env.workload_job_id = None
    db.commit()
    db.refresh(env)
    return AgentDisconnectResponse(
        environment_id=env.id,
        environment_status=env.status,
        server_time=now,
    )


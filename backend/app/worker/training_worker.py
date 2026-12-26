"""Lease-based training worker for M4 jobs.

The worker is the only place that loads PyTorch and executes the training
engine. It claims one queued+dispatched job with an atomic conditional update,
renews a lease and heartbeat through guarded callbacks, observes cancellation at
microbatch and optimizer-step boundaries, and finalizes jobs with clear errors.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import utcnow
from app.engine.config import TrainingConfig, config_hash as training_config_hash
from app.engine.tokenizers import TokenizerAdapterError, TokenizerConfigError, get_adapter
from app.engine.training.errors import (
    TrainingCancelled,
    TrainingEngineError,
    TrainingLeaseLost,
)
from app.engine.training.validator import TrainingValidator
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.tokenizer import Tokenizer
from app.models.training import TRAINING_ACTIVE_STATUSES, TrainingJob, TrainingMetric
from app.schemas.model import ModelConfig
from app.services import artifact_service, audit_service, event_service, tokenizer_service
from app.engine.checkpointing.registry import CHECKPOINT_FORMAT_VERSION
from app.worker.leases import WorkerLeaseManager
from app.worker.policy import WorkerPolicyManager

logger = logging.getLogger("genesis.training_worker")
ACTIVE_STATUSES = ("preparing", "running", "validating")
LEASE_STATUSES = ("preparing", "running", "validating", "cancelling")
TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _factory_for_bind(bind=None):
    if bind is None:
        from app.db.session import SessionLocal

        return SessionLocal
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


def _safe_message(exc: BaseException, limit: int = 300) -> str:
    if isinstance(exc, (TrainingEngineError, AppError)):
        return exc.message[:limit]
    if isinstance(exc, TokenizerAdapterError):
        return str(exc)[:limit]
    text = str(exc).strip()
    first_line = text.splitlines()[0] if text else type(exc).__name__
    return first_line[:limit]


def _is_out_of_memory(exc: BaseException) -> bool:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    return "outofmemory" in name or "out of memory" in text or "cuda error: out of memory" in text


def _failure_info(exc: BaseException) -> tuple[str, str, dict[str, Any] | None]:
    if isinstance(exc, TrainingEngineError):
        return exc.code, exc.message[:300], exc.details
    if isinstance(exc, AppError):
        return exc.code[:64], exc.message[:300], None
    if isinstance(exc, TokenizerAdapterError):
        return "tokenizer_artifact_corrupted", _safe_message(exc), None
    if _is_out_of_memory(exc):
        return (
            "training_out_of_memory",
            "Training ran out of memory on the assigned device. Reduce micro_batch_size or "
            "sequence_length, or choose a device with more memory.",
            {"exception": type(exc).__name__},
        )
    return "training_failed", _safe_message(exc), {"exception": type(exc).__name__}


def _train_sequence_count(pipeline: DatasetPipelineRun) -> int:
    stats = pipeline.split_stats or {}
    train = stats.get("train") if isinstance(stats, dict) else None
    if isinstance(train, dict) and train.get("sequences") is not None:
        return int(train.get("sequences") or 0)
    return int(pipeline.sequence_count or 0)


def _build_checkpoint_context(
    *,
    job: TrainingJob,
    model: RegisteredModel,
    version: ModelVersion,
    dataset_version: DatasetVersion,
    pipeline: DatasetPipelineRun,
    tokenizer: Tokenizer,
    artifact: Artifact,
    model_config: ModelConfig,
    device: str,
    precision: str,
) -> Any:
    from app.engine.checkpointing.manager import CheckpointJobContext

    tokenizer_vocab = (
        tokenizer.actual_vocab_size
        if tokenizer.actual_vocab_size is not None
        else tokenizer.vocab_size
    )
    return CheckpointJobContext(
        owner_id=job.owner_id,
        project_id=job.project_id,
        training_job_id=job.id,
        model_id=model.id,
        model_version_id=version.id,
        strategy=job.strategy,
        precision=precision,
        device=device,
        config_hash=job.config_hash,
        model_config=model_config.model_dump(mode="json"),
        training_config=dict(job.training_config or {}),
        model_snapshot=dict(job.model_snapshot or {}),
        dataset_snapshot=dict(job.dataset_snapshot or {}),
        strategy_snapshot=dict(job.strategy_snapshot or {}),
        dataset_version_id=dataset_version.id,
        pipeline_run_id=pipeline.id,
        dataset_artifact_id=artifact.id,
        dataset_artifact_sha256=artifact.sha256,
        tokenizer_id=tokenizer.id,
        tokenizer_version=tokenizer.version,
        tokenizer_algorithm=tokenizer.algorithm,
        tokenizer_vocab_size=int(tokenizer_vocab),
        tokenizer_artifact_sha256=tokenizer.artifact_sha256 or "",
    )


def _fresh_state(db: Session, job_id: str):
    row = db.execute(
        select(
            TrainingJob.status,
            TrainingJob.cancel_requested,
            TrainingJob.lease_owner,
        ).where(TrainingJob.id == job_id)
    ).first()
    return row


def _lost_reason(db: Session, job_id: str, worker_id: str) -> str:
    db.rollback()
    db.expire_all()
    row = _fresh_state(db, job_id)
    if row is None:
        return "lease_lost"
    status, cancel_requested, lease_owner = row
    if cancel_requested or status in ("cancelling", "cancelled"):
        return "cancelled"
    if lease_owner != worker_id or status in TERMINAL_STATUSES:
        return "lease_lost"
    return "lease_lost"


def _guarded_update(
    db: Session,
    job_id: str,
    worker_id: str,
    values: dict[str, Any] | None = None,
    *,
    fence: int | None = None,
) -> str:
    """Renew the lease and apply values while the worker holds the exact fence.

    Returns ``ok``, ``cancelled``, or ``lease_lost``. The caller must not keep
    uncommitted work across this call.
    """

    if fence is None:
        db.rollback()
        row = db.execute(
            select(TrainingJob.lease_fence).where(
                TrainingJob.id == job_id,
                TrainingJob.lease_owner == worker_id,
            )
        ).first()
        if row is None:
            return _lost_reason(db, job_id, worker_id)
        fence = int(row[0] or 0)
    return WorkerLeaseManager().guarded_update(
        db, job_id=job_id, worker_id=worker_id, fence=int(fence), values=values
    )


def claim_job(
    db: Session,
    job_id: str | None,
    *,
    worker_id: str,
    require_assignment: bool = False,
) -> TrainingJob | None:
    """Atomically claim one queued and explicitly dispatched training job."""

    claimed = WorkerLeaseManager().claim_training_job(
        db, job_id, worker_id=worker_id, require_assignment=require_assignment
    )
    if claimed is None:
        return None
    event_service.record(
        db,
        owner_id=claimed.owner_id,
        project_id=claimed.project_id,
        training_job_id=claimed.id,
        job_id=claimed.job_id,
        worker_id=worker_id,
        event_type="worker.accepted",
        summary=f"Worker '{worker_id}' claimed training job {claimed.id}.",
        details={"lease_fence": int(claimed.lease_fence or 0), "attempt": claimed.attempt_count},
    )
    db.commit()
    return claimed


def _finalize_cancelled(
    db: Session, job_id: str, worker_id: str, *, fence: int | None = None
) -> str:
    db.rollback()
    job = db.get(TrainingJob, job_id)
    if job is None:
        return "missing"
    if job.status == "cancelled":
        return "cancelled"
    if job.status in ("completed", "failed"):
        return job.status
    if job.lease_owner != worker_id:
        return "lease_lost"
    if fence is not None and int(job.lease_fence or 0) != int(fence):
        return "lease_lost"
    now = utcnow()
    conditions = [
        TrainingJob.id == job_id,
        TrainingJob.lease_owner == worker_id,
        TrainingJob.status.in_(LEASE_STATUSES),
    ]
    if fence is not None:
        conditions.append(TrainingJob.lease_fence == int(fence))
    result = db.execute(
        update(TrainingJob)
        .where(*conditions)
        .values(
            status="cancelled",
            cancel_requested=True,
            cancel_requested_at=func.coalesce(TrainingJob.cancel_requested_at, now),
            finished_at=now,
            lease_owner=None,
            lease_expires_at=None,
            checkpoint_requested=False,
            checkpoint_request_type=None,
            error_code=None,
            error_message=None,
            error_details=None,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        fresh = db.get(TrainingJob, job_id)
        if fresh is not None and fresh.status == "cancelled":
            return "cancelled"
        return "lease_lost"
    mirror = db.get(Job, job.job_id)
    if mirror is not None:
        mirror.state = "cancelled"
        mirror.error_code = None
        mirror.error_message = None
        mirror.finished_at = now
    from app.worker.scheduler import WorkerScheduler

    WorkerScheduler().release_job_reservations(db, job_id, "job_cancelled", commit=False)
    event_service.record(
        db,
        owner_id=job.owner_id,
        project_id=job.project_id,
        training_job_id=job_id,
        job_id=job.job_id,
        worker_id=worker_id,
        event_type="job.cancelled",
        summary=f"Training job {job_id} cancelled at step {job.current_step}.",
        details={"step": job.current_step, "epoch": job.current_epoch},
    )
    audit_service.record(
        db,
        owner_id=job.owner_id,
        actor_id=job.owner_id,
        action="training.cancelled",
        resource_type="training_job",
        resource_id=job_id,
        summary=(
            f"Cancelled training job {job_id} at step {job.current_step} "
            f"(worker observed the cancellation request)."
        ),
        details={
            "training_job_id": job_id,
            "job_id": job.job_id,
            "step": job.current_step,
            "epoch": job.current_epoch,
            "status": "cancelled",
        },
    )
    db.commit()
    return "cancelled"


def _fail_job(
    db: Session,
    job_id: str,
    worker_id: str,
    code: str,
    message: str,
    details: dict[str, Any] | None,
    *,
    fence: int | None = None,
) -> str:
    db.rollback()
    job = db.get(TrainingJob, job_id)
    if job is None:
        return "missing"
    if job.status in TERMINAL_STATUSES:
        return job.status
    if job.lease_owner != worker_id:
        return "lease_lost"
    if fence is not None and int(job.lease_fence or 0) != int(fence):
        return "lease_lost"
    if job.cancel_requested or job.status == "cancelling":
        return _finalize_cancelled(db, job_id, worker_id, fence=fence)
    now = utcnow()
    conditions = [
        TrainingJob.id == job_id,
        TrainingJob.lease_owner == worker_id,
        TrainingJob.status.in_(ACTIVE_STATUSES),
    ]
    if fence is not None:
        conditions.append(TrainingJob.lease_fence == int(fence))
    result = db.execute(
        update(TrainingJob)
        .where(*conditions)
        .values(
            status="failed",
            error_code=code[:64],
            error_message=message[:300],
            error_details=details,
            finished_at=now,
            lease_owner=None,
            lease_expires_at=None,
            checkpoint_requested=False,
            checkpoint_request_type=None,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        fresh = db.get(TrainingJob, job_id)
        if fresh is not None and (
            fresh.cancel_requested or fresh.status in ("cancelling", "cancelled")
        ):
            if fresh.lease_owner in (worker_id, None):
                return _finalize_cancelled(db, job_id, worker_id, fence=fence) if fresh.lease_owner == worker_id else "cancelled"
            return "lease_lost"
        return "lease_lost"
    mirror = db.get(Job, job.job_id)
    if mirror is not None:
        mirror.state = "failed"
        mirror.error_code = code[:64]
        mirror.error_message = message[:300]
        mirror.finished_at = now
    from app.worker.scheduler import WorkerScheduler

    WorkerScheduler().release_job_reservations(db, job_id, "job_failed", commit=False)
    event_service.record(
        db,
        owner_id=job.owner_id,
        project_id=job.project_id,
        training_job_id=job_id,
        job_id=job.job_id,
        worker_id=worker_id,
        event_type="job.failed",
        summary=f"Training job {job_id} failed: {message[:180]}",
        details={"error_code": code[:64], "step": job.current_step},
    )
    audit_service.record(
        db,
        owner_id=job.owner_id,
        actor_id=job.owner_id,
        action="training.failed",
        resource_type="training_job",
        resource_id=job_id,
        summary=f"Training job {job_id} failed at step {job.current_step}: {message[:180]}",
        details={
            "training_job_id": job_id,
            "job_id": job.job_id,
            "error_code": code[:64],
            "step": job.current_step,
            "epoch": job.current_epoch,
            "error_details": details,
        },
    )
    db.commit()
    return "failed"


def _finalize_completed(
    db: Session, job_id: str, worker_id: str, result: Any, *, fence: int | None = None
) -> str:
    db.rollback()
    job = db.get(TrainingJob, job_id)
    if job is None:
        return "missing"
    if job.status in TERMINAL_STATUSES:
        return job.status
    if job.cancel_requested or job.status == "cancelling":
        return _finalize_cancelled(db, job_id, worker_id, fence=fence)
    if job.lease_owner != worker_id:
        return "lease_lost"
    if fence is not None and int(job.lease_fence or 0) != int(fence):
        return "lease_lost"
    now = utcnow()
    result_payload = result.as_dict()
    metrics = result_payload.pop("metrics", [])
    result_payload["metric_count"] = len(metrics)
    repro = dict(job.reproducibility or {})
    durable_checkpoints = bool(getattr(result, "durable_checkpoints", False))
    repro.update(
        {
            "worker_id": worker_id,
            "torch_version": (result.precision or {}).get("torch_version"),
            "device_used": job.device_used,
            "assigned_device": job.assigned_device,
            "precision_used": job.precision_used,
            "precision_metadata": result.precision,
            "stop_reason": result.stop_reason,
            "final_step": result.steps,
            "final_epoch": result.epochs,
            "durable_checkpoint": durable_checkpoints,
            "checkpoint_format_version": CHECKPOINT_FORMAT_VERSION,
            "checkpoint_contract_version": "genesis.training_state.v1",
            "resumed": bool(job.resumed_from_checkpoint_id),
            "resume_mode": job.resume_mode,
            "resumed_from_checkpoint_id": job.resumed_from_checkpoint_id,
        }
    )
    payload = {
        "status": "completed",
        "current_epoch": result.epochs,
        "current_step": result.steps,
        "tokens_processed": result.tokens_processed,
        "train_loss": result.train_loss,
        "validation_loss": result.validation_loss,
        "throughput_tokens_per_second": result.throughput_tokens_per_second,
        "dataset_summary": result.dataset,
        "result_metadata": result_payload,
        "reproducibility": repro,
        "device_used": job.device_used or job.assigned_device,
        "precision_used": job.precision_used or result.precision.get("precision"),
        "error_code": None,
        "error_message": None,
        "error_details": None,
        "checkpoint_requested": False,
        "checkpoint_request_type": None,
        "lease_owner": None,
        "lease_expires_at": None,
        "finished_at": now,
        "updated_at": now,
    }
    conditions = [
        TrainingJob.id == job_id,
        TrainingJob.lease_owner == worker_id,
        TrainingJob.status.in_(ACTIVE_STATUSES),
        TrainingJob.cancel_requested.is_(False),
    ]
    if fence is not None:
        conditions.append(TrainingJob.lease_fence == int(fence))
    updated = db.execute(
        update(TrainingJob).where(*conditions).values(**payload)
    )
    if updated.rowcount != 1:
        reason = _lost_reason(db, job_id, worker_id)
        if reason == "cancelled":
            return _finalize_cancelled(db, job_id, worker_id, fence=fence)
        return reason
    from app.worker.scheduler import WorkerScheduler

    WorkerScheduler().release_job_reservations(db, job_id, "job_completed", commit=False)
    event_service.record(
        db,
        owner_id=job.owner_id,
        project_id=job.project_id,
        training_job_id=job_id,
        job_id=job.job_id,
        worker_id=worker_id,
        event_type="job.completed",
        summary=(
            f"Training job {job_id} completed at step {result.steps} "
            f"(stop reason: {result.stop_reason})."
        ),
        details={
            "steps": result.steps,
            "epochs": result.epochs,
            "stop_reason": result.stop_reason,
            "tokens_processed": result.tokens_processed,
            "train_loss": result.train_loss,
            "validation_loss": result.validation_loss,
            "device_used": payload["device_used"],
            "precision_used": payload["precision_used"],
        },
    )
    mirror = db.get(Job, job.job_id)
    if mirror is not None:
        mirror.state = "completed"
        mirror.result = {
            "training_job_id": job_id,
            "strategy": job.strategy,
            "steps": result.steps,
            "epochs": result.epochs,
            "tokens_processed": result.tokens_processed,
            "train_loss": result.train_loss,
            "validation_loss": result.validation_loss,
            "throughput_tokens_per_second": result.throughput_tokens_per_second,
            "config_hash": job.config_hash,
            "device_used": payload["device_used"],
            "precision_used": payload["precision_used"],
            "stop_reason": result.stop_reason,
            "durable_checkpoint": durable_checkpoints,
            "resumed_from_checkpoint_id": job.resumed_from_checkpoint_id,
            "resume_mode": job.resume_mode,
        }
        mirror.error_code = None
        mirror.error_message = None
        mirror.finished_at = now
    audit_service.record(
        db,
        owner_id=job.owner_id,
        actor_id=job.owner_id,
        action="training.completed",
        resource_type="training_job",
        resource_id=job_id,
        summary=(
            f"Training job {job_id} completed {result.steps} step(s) on "
            f"{payload['device_used']} ({payload['precision_used']}) with "
            f"{result.tokens_processed:,} tokens processed."
        ),
        details={
            "training_job_id": job_id,
            "job_id": job.job_id,
            "strategy": job.strategy,
            "steps": result.steps,
            "epochs": result.epochs,
            "tokens_processed": result.tokens_processed,
            "train_loss": result.train_loss,
            "validation_loss": result.validation_loss,
            "device_used": payload["device_used"],
            "assigned_device": job.assigned_device,
            "precision_used": payload["precision_used"],
            "cpu_fallback_used": bool(job.cpu_fallback_used),
            "config_hash": job.config_hash,
            "dataset_artifact_sha256": (job.dataset_snapshot or {}).get("artifact", {}).get("sha256"),
            "stop_reason": result.stop_reason,
            "durable_checkpoints": durable_checkpoints,
            "resumed_from_checkpoint_id": job.resumed_from_checkpoint_id,
            "resume_mode": job.resume_mode,
        },
    )
    db.commit()
    return "completed"


def process_claimed_job(
    db: Session,
    job: TrainingJob,
    *,
    worker_id: str,
    checkpoint_handler: Any = None,
    fence: int | None = None,
) -> str:
    """Prepare references, resolve hardware, execute real training, and finalize."""

    job_id = job.id
    owner_id = job.owner_id
    job_project_id = job.project_id
    fence = int(job.lease_fence or 0) if fence is None else int(fence)
    try:
        db.rollback()
        job = db.get(TrainingJob, job_id)
        if job is None:
            return "missing"
        if job.lease_owner != worker_id or job.status not in LEASE_STATUSES:
            return "lease_lost"
        if int(job.lease_fence or 0) != fence:
            return "lease_lost"
        if job.cancel_requested or job.status == "cancelling":
            return _finalize_cancelled(db, job_id, worker_id, fence=fence)

        config = TrainingConfig.model_validate(job.training_config)
        model_config = ModelConfig.model_validate(job.model_config)
        if training_config_hash(config, model_config) != job.config_hash:
            raise TrainingEngineError(
                "training_config_changed",
                "The stored training configuration no longer matches its recorded config hash.",
            )
        model = db.scalar(
            select(RegisteredModel).where(
                RegisteredModel.id == job.model_id, RegisteredModel.owner_id == owner_id
            )
        )
        version = db.scalar(
            select(ModelVersion).where(
                ModelVersion.id == job.model_version_id,
                ModelVersion.model_id == job.model_id,
            )
        )
        dataset_version = db.scalar(
            select(DatasetVersion)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == job.dataset_version_id,
                Dataset.owner_id == owner_id,
            )
        )
        dataset = db.get(Dataset, job.dataset_id) if dataset_version is not None else None
        pipeline = db.scalar(
            select(DatasetPipelineRun).where(
                DatasetPipelineRun.id == job.pipeline_run_id,
                DatasetPipelineRun.owner_id == owner_id,
            )
        )
        tokenizer = db.scalar(
            select(Tokenizer).where(
                Tokenizer.id == job.tokenizer_id, Tokenizer.owner_id == owner_id
            )
        )
        if (
            model is None
            or version is None
            or dataset_version is None
            or dataset is None
            or pipeline is None
            or tokenizer is None
        ):
            raise TrainingEngineError(
                "training_references_missing",
                "A model, dataset, pipeline run, or tokenizer referenced by this job no longer exists.",
            )
        stored_model_config = ModelConfig.model_validate(version.config)
        if stored_model_config.model_dump(mode="json") != model_config.model_dump(mode="json"):
            raise TrainingEngineError(
                "training_model_snapshot_mismatch",
                "The job model snapshot does not match the immutable model version configuration.",
            )
        if model.status == "archived":
            raise TrainingEngineError(
                "training_model_archived", "The model was archived after this job was queued."
            )
        if dataset.status == "archived":
            raise TrainingEngineError(
                "training_dataset_archived", "The dataset was archived after this job was queued."
            )
        if pipeline.status != "completed":
            raise TrainingEngineError(
                "training_pipeline_not_ready",
                "The dataset pipeline run is no longer completed.",
            )
        if pipeline.dataset_version_id != dataset_version.id:
            raise TrainingEngineError(
                "training_pipeline_mismatch",
                "The dataset pipeline run no longer matches the recorded dataset version.",
            )
        if pipeline.tokenizer_id != tokenizer.id:
            raise TrainingEngineError(
                "training_tokenizer_incompatible",
                "The pipeline artifact tokenizer does not match the recorded tokenizer version.",
            )
        if version.tokenizer_id is not None and version.tokenizer_id != tokenizer.id:
            raise TrainingEngineError(
                "training_tokenizer_incompatible",
                "The model version is linked to a different tokenizer version.",
            )
        if tokenizer.status != "ready":
            raise TrainingEngineError(
                "training_tokenizer_incompatible",
                "The tokenizer version is not ready for training.",
            )

        artifact = db.scalar(
            select(Artifact).where(
                Artifact.id == pipeline.artifact_id, Artifact.owner_id == owner_id
            )
        )
        if artifact is None:
            raise TrainingEngineError(
                "training_dataset_artifact_missing",
                "The completed pipeline artifact metadata is missing.",
            )
        if pipeline.artifact_sha256 and artifact.sha256 != pipeline.artifact_sha256:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "The pipeline artifact checksum metadata does not match its stored record.",
            )
        snapshot_artifact = (job.dataset_snapshot or {}).get("artifact") or {}
        if snapshot_artifact.get("artifact_id") and snapshot_artifact["artifact_id"] != artifact.id:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "The job dataset snapshot does not match the pipeline artifact record.",
            )
        if snapshot_artifact.get("sha256") and snapshot_artifact["sha256"] != artifact.sha256:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "The job dataset snapshot SHA-256 does not match the pipeline artifact.",
            )
        store = artifact_service.get_store()
        try:
            dataset_path = store.path_for(artifact.storage_key)
        except Exception:
            raise TrainingEngineError(
                "training_dataset_artifact_missing",
                "The pipeline artifact storage key is invalid.",
            ) from None
        if not dataset_path.is_file():
            raise TrainingEngineError(
                "training_dataset_artifact_missing",
                "The pipeline artifact file is missing from storage.",
            )

        # M2: verify the tokenizer artifact with M2's checksum-verifying reader.
        tokenizer_data = tokenizer_service.read_verified_tokenizer_artifact(
            db, owner_id, tokenizer
        )
        adapter = get_adapter(tokenizer.algorithm)
        try:
            encoder = adapter.open_batch_encoder(tokenizer_data)
        except TokenizerConfigError as exc:
            raise TrainingEngineError("tokenizer_runtime_unavailable", str(exc)) from None
        except TokenizerAdapterError as exc:
            raise TrainingEngineError("tokenizer_artifact_corrupted", str(exc)) from None

        tokenizer_vocab = (
            tokenizer.actual_vocab_size
            if tokenizer.actual_vocab_size is not None
            else tokenizer.vocab_size
        )
        train_count = _train_sequence_count(pipeline)
        TrainingValidator.validate_model_and_config(
            strategy=job.strategy,
            config=config,
            model_config=model_config,
            model_series=model.series,
            tokenizer_algorithm=tokenizer.algorithm,
            tokenizer_vocab_size=int(tokenizer_vocab),
            artifact_sequence_length=pipeline.sequence_length,
            train_sequence_count=train_count,
        )

        processing_config = (pipeline.processing_config or {}).get("config") or {}
        configured_pad = (
            processing_config.get("pad_token") if isinstance(processing_config, dict) else None
        )
        pad_id: int | None = None
        if configured_pad:
            pid = encoder.token_to_id(str(configured_pad))
            if pid is not None:
                pad_id = int(pid)
        if pad_id is None:
            for candidate in ("<pad>", "[PAD]", "<|pad|>"):
                pid = encoder.token_to_id(candidate)
                if pid is not None:
                    pad_id = int(pid)
                    break
        pad_fallback = False
        if pad_id is None:
            pad_id = 0
            pad_fallback = True

        # Device/precision preflight happens before any model weights are built.
        from app.engine.training.devices import DeviceManager

        selection = DeviceManager().resolve(
            job.requested_device,
            job.precision,
            allow_cpu_fallback=config.allow_cpu_fallback,
            model_config=model_config,
            training_config=config,
        )

        resume_mode: str | None = job.resume_mode if job.resumed_from_checkpoint_id else None
        resumed_checkpoint: Checkpoint | None = None
        resume_full_state = None
        resume_weights_state = None
        if job.resumed_from_checkpoint_id:
            from app.engine.checkpointing.resume import ResumeManager

            resumed_checkpoint = db.scalar(
                select(Checkpoint).where(
                    Checkpoint.id == job.resumed_from_checkpoint_id,
                    Checkpoint.owner_id == owner_id,
                )
            )
            if resumed_checkpoint is None:
                raise TrainingEngineError(
                    "checkpoint_not_found",
                    "The checkpoint selected for this training job no longer exists.",
                )
            if resume_mode not in ("full", "weights_only"):
                raise TrainingEngineError(
                    "checkpoint_resume_mode_invalid",
                    "The resumed training job has an invalid resume mode.",
                )
            resume_manager = ResumeManager()
            assessment = resume_manager.assess(
                db,
                owner_id,
                resumed_checkpoint,
                mode=resume_mode,
                target_model_version_id=version.id if resume_mode == "weights_only" else None,
                include_verification=True,
            )
            if assessment["blockers"]:
                raise TrainingEngineError(
                    "checkpoint_resume_incompatible",
                    " ".join(assessment["blockers"]),
                )
            manifest = dict(resumed_checkpoint.manifest or {})
            if resume_mode == "full":
                if resumed_checkpoint.checkpoint_type != "full" or not resumed_checkpoint.resumable:
                    raise TrainingEngineError(
                        "checkpoint_not_resumable",
                        "Only a full resumable checkpoint can resume training.",
                    )
                if manifest.get("dataset_artifact_sha256") != artifact.sha256:
                    raise TrainingEngineError(
                        "checkpoint_resume_incompatible",
                        "Checkpoint dataset artifact checksum does not match the current pipeline artifact.",
                    )
                if manifest.get("tokenizer_artifact_sha256") != (tokenizer.artifact_sha256 or ""):
                    raise TrainingEngineError(
                        "checkpoint_resume_incompatible",
                        "Checkpoint tokenizer artifact checksum does not match the current tokenizer.",
                    )
                if manifest.get("model_version_id") != version.id:
                    raise TrainingEngineError(
                        "checkpoint_resume_incompatible",
                        "Checkpoint model version does not match the training job.",
                    )
                if manifest.get("strategy") != job.strategy:
                    raise TrainingEngineError(
                        "checkpoint_resume_incompatible",
                        "Checkpoint training strategy does not match the training job.",
                    )
                if resumed_checkpoint.step >= config.max_steps:
                    raise TrainingEngineError(
                        "checkpoint_resume_incompatible",
                        "The checkpoint has already reached the job's max_steps.",
                    )
                if (
                    manifest.get("device") != selection.assigned_device
                    or manifest.get("precision") != selection.precision
                ):
                    raise TrainingEngineError(
                        "checkpoint_device_incompatible",
                        (
                            "Full resume requires the checkpoint's original device and precision "
                            f"({manifest.get('device')} / {manifest.get('precision')}); this worker selected "
                            f"{selection.assigned_device} / {selection.precision}."
                        ),
                    )
                loaded = resume_manager.load_checkpoint(
                    db, owner_id, resumed_checkpoint, mode="full"
                )
                if loaded.training_state is None:
                    raise TrainingEngineError(
                        "checkpoint_state_missing",
                        "Full checkpoint did not contain training state.",
                    )
                resume_full_state = loaded.training_state
                if (
                    resume_full_state.config_hash != job.config_hash
                    or resume_full_state.step != resumed_checkpoint.step
                ):
                    raise TrainingEngineError(
                        "checkpoint_state_invalid",
                        "Checkpoint training state does not match the job configuration or checkpoint record.",
                    )
            else:
                loaded = resume_manager.load_checkpoint(
                    db, owner_id, resumed_checkpoint, mode="weights_only"
                )
                resume_weights_state = loaded.model_state
            db.rollback()
            job = db.get(TrainingJob, job_id)
            if job is None:
                return "missing"

        checkpoint_context = _build_checkpoint_context(
            job=job,
            model=model,
            version=version,
            dataset_version=dataset_version,
            pipeline=pipeline,
            tokenizer=tokenizer,
            artifact=artifact,
            model_config=model_config,
            device=selection.assigned_device,
            precision=selection.precision,
        )
        if checkpoint_handler is None:
            from app.engine.checkpointing.handler import TrainingCheckpointHandler

            checkpoint_handler = TrainingCheckpointHandler(
                _factory_for_bind(db.get_bind()),
                owner_id=owner_id,
                training_job_id=job_id,
                worker_id=worker_id,
                job_context=checkpoint_context,
                fence=fence,
            )

        reproducibility = dict(job.reproducibility or {})
        reproducibility.update(
            {
                "worker_id": worker_id,
                "assigned_device": selection.assigned_device,
                "device_selection_reason": selection.selection_reason,
                "cpu_fallback_used": selection.cpu_fallback_used,
                "fallback_reason": selection.fallback_reason,
                "memory_estimate": selection.memory_estimate,
                "torch_version": selection.torch_version,
                "cuda_version": selection.cuda_version,
                "cuda_available": selection.cuda_available,
                "pad_token_id": pad_id,
                "pad_token_fallback": pad_fallback,
                "tokenizer_verified": True,
                "resumed": bool(resumed_checkpoint is not None),
                "resume_mode": resume_mode,
                "resumed_from_checkpoint_id": job.resumed_from_checkpoint_id,
                "resumed_from_step": resumed_checkpoint.step if resumed_checkpoint is not None else None,
                "durable_checkpoint": bool(getattr(checkpoint_handler, "durable", False)),
                "checkpoint_format_version": CHECKPOINT_FORMAT_VERSION,
            }
        )
        runtime_limit_minutes = WorkerPolicyManager().effective_runtime_limit_minutes(
            config.max_runtime_minutes
        )
        reproducibility["runtime_limit_minutes"] = runtime_limit_minutes
        reproducibility["requested_runtime_limit_minutes"] = config.max_runtime_minutes
        guard = _guarded_update(
            db,
            job_id,
            worker_id,
            {
                "assigned_device": selection.assigned_device,
                "cpu_fallback_used": selection.cpu_fallback_used,
                "fallback_reason": selection.fallback_reason,
                "reproducibility": reproducibility,
            },
            fence=fence,
        )
        if guard == "cancelled":
            return _finalize_cancelled(db, job_id, worker_id, fence=fence)
        if guard != "ok":
            return "lease_lost"
        db.rollback()
        job = db.get(TrainingJob, job_id)
        if job is None:
            return "missing"
        mirror_job_id = job.job_id

        # Full resume carries historical metrics into the new job's metric
        # history once, so the Training Center shows step continuity.
        if resume_mode == "full" and resume_full_state is not None:
            existing_metric_count = int(
                db.scalar(
                    select(func.count(TrainingMetric.id)).where(
                        TrainingMetric.training_job_id == job_id,
                        TrainingMetric.owner_id == owner_id,
                    )
                )
                or 0
            )
            if existing_metric_count == 0:
                history = (resume_full_state.progress or {}).get("metrics") or []
                now = utcnow()
                copied: list[TrainingMetric] = []
                for item in history:
                    if not isinstance(item, dict):
                        continue
                    kind = str(item.get("kind"))
                    if kind not in ("train", "validation"):
                        continue
                    copied.append(
                        TrainingMetric(
                            training_job_id=job_id,
                            owner_id=owner_id,
                            kind=kind,
                            step=int(item.get("step") or 0),
                            epoch=int(item.get("epoch") or 0),
                            loss=float(item.get("loss") or 0.0),
                            learning_rate=(
                                float(item["learning_rate"])
                                if item.get("learning_rate") is not None
                                else None
                            ),
                            grad_norm=(
                                float(item["grad_norm"])
                                if item.get("grad_norm") is not None
                                else None
                            ),
                            tokens_processed=int(item.get("tokens_processed") or 0),
                            tokens_per_second=(
                                float(item["tokens_per_second"])
                                if item.get("tokens_per_second") is not None
                                else None
                            ),
                            created_at=now,
                        )
                    )
                if copied:
                    db.add_all(copied)
                    db.commit()
                    db.rollback()

        notify = False

        def on_heartbeat() -> None:
            result = _guarded_update(db, job_id, worker_id, fence=fence)
            if result == "cancelled":
                raise TrainingCancelled("Cancellation requested.")
            if result != "ok":
                raise TrainingLeaseLost("The training worker lease was lost.")

        def on_status(status: str) -> None:
            nonlocal notify
            values: dict[str, Any] = {"status": status}
            if status == "running":
                values["device_used"] = selection.assigned_device
                values["precision_used"] = selection.precision
                repro = dict(reproducibility)
                repro["device_used"] = selection.assigned_device
                repro["precision_used"] = selection.precision
                values["reproducibility"] = repro
                notify = True
            result = _guarded_update(db, job_id, worker_id, values, fence=fence)
            if result == "cancelled":
                raise TrainingCancelled("Cancellation requested.")
            if result != "ok":
                raise TrainingLeaseLost("The training worker lease was lost.")
            if status in ("running", "validating", "preparing"):
                now = utcnow()
                db.execute(
                    update(Job)
                    .where(Job.id == mirror_job_id)
                    .values(
                        state=status,
                        started_at=func.coalesce(Job.started_at, now),
                    )
                )
                if status == "running":
                    event_service.record(
                        db,
                        owner_id=owner_id,
                        project_id=job_project_id,
                        training_job_id=job_id,
                        job_id=mirror_job_id,
                        worker_id=worker_id,
                        event_type="worker.started",
                        summary=(
                            f"Worker '{worker_id}' started training job {job_id} on "
                            f"{selection.assigned_device} ({selection.precision})."
                        ),
                        details={
                            "device": selection.assigned_device,
                            "precision": selection.precision,
                            "resumed": bool(resume_mode),
                        },
                    )
                db.commit()

        def on_prepared(summary: dict[str, Any]) -> None:
            repro = dict(reproducibility)
            repro["dataset"] = {
                "sequence_length": summary.get("sequence_length"),
                "splits": summary.get("splits"),
                "artifact_sha256": summary.get("artifact_sha256"),
                "artifact_size_bytes": summary.get("artifact_size_bytes"),
                "pad_token_fallback": summary.get("pad_token_fallback"),
            }
            result = _guarded_update(
                db,
                job_id,
                worker_id,
                {"dataset_summary": summary, "reproducibility": repro},
                fence=fence,
            )
            if result == "cancelled":
                raise TrainingCancelled("Cancellation requested.")
            if result != "ok":
                raise TrainingLeaseLost("The training worker lease was lost.")

        def on_step(progress: dict[str, Any]) -> None:
            result = _guarded_update(
                db,
                job_id,
                worker_id,
                {
                    "current_step": int(progress["step"]),
                    "current_epoch": int(progress["epoch"]),
                    "tokens_processed": int(progress["tokens_processed"]),
                    "train_loss": progress.get("train_loss"),
                    "validation_loss": progress.get("validation_loss"),
                    "throughput_tokens_per_second": progress.get(
                        "throughput_tokens_per_second"
                    ),
                },
                fence=fence,
            )
            if result == "cancelled":
                raise TrainingCancelled("Cancellation requested.")
            if result != "ok":
                raise TrainingLeaseLost("The training worker lease was lost.")

        def on_metric(record: dict[str, Any]) -> None:
            db.rollback()
            now = utcnow()
            lease_until = now + timedelta(seconds=get_settings().training_lease_seconds)
            kind = str(record.get("kind"))
            values: dict[str, Any] = {
                "lease_expires_at": lease_until,
                "heartbeat_at": now,
                "updated_at": now,
            }
            if kind == "train":
                values["train_loss"] = float(record["loss"])
                values["tokens_processed"] = int(record.get("tokens_processed") or 0)
                values["throughput_tokens_per_second"] = record.get("tokens_per_second")
            else:
                values["validation_loss"] = float(record["loss"])
            updated = db.execute(
                update(TrainingJob)
                .where(
                    TrainingJob.id == job_id,
                    TrainingJob.lease_owner == worker_id,
                    TrainingJob.lease_fence == fence,
                    TrainingJob.status.in_(ACTIVE_STATUSES),
                    TrainingJob.cancel_requested.is_(False),
                )
                .values(**values)
            )
            if updated.rowcount != 1:
                reason = _lost_reason(db, job_id, worker_id)
                if reason == "cancelled":
                    raise TrainingCancelled("Cancellation requested.")
                raise TrainingLeaseLost("The training worker lease was lost.")
            db.add(
                TrainingMetric(
                    training_job_id=job_id,
                    owner_id=owner_id,
                    kind=kind,
                    step=int(record["step"]),
                    epoch=int(record["epoch"]),
                    loss=float(record["loss"]),
                    learning_rate=record.get("learning_rate"),
                    grad_norm=record.get("grad_norm"),
                    tokens_processed=int(record.get("tokens_processed") or 0),
                    tokens_per_second=record.get("tokens_per_second"),
                    created_at=now,
                )
            )
            event_details = {
                "kind": kind,
                "step": int(record["step"]),
                "epoch": int(record["epoch"]),
                "loss": float(record["loss"]),
                "tokens_processed": int(record.get("tokens_processed") or 0),
            }
            if kind == "train":
                event_service.record(
                    db,
                    owner_id=owner_id,
                    project_id=job_project_id,
                    training_job_id=job_id,
                    job_id=job.job_id,
                    worker_id=worker_id,
                    event_type="training.progress",
                    summary=f"Training step {record['step']} loss {float(record['loss']):.4f}.",
                    details=event_details,
                )
            else:
                event_service.record(
                    db,
                    owner_id=owner_id,
                    project_id=job_project_id,
                    training_job_id=job_id,
                    job_id=job.job_id,
                    worker_id=worker_id,
                    event_type="validation.completed",
                    summary=f"Validation at step {record['step']} loss {float(record['loss']):.4f}.",
                    details=event_details,
                )
            db.commit()

        def get_checkpoint_request() -> str | None:
            outcome = _guarded_update(db, job_id, worker_id, fence=fence)
            if outcome == "cancelled":
                raise TrainingCancelled("Cancellation requested.")
            if outcome != "ok":
                raise TrainingLeaseLost("The training worker lease was lost.")
            row = db.execute(
                select(
                    TrainingJob.checkpoint_requested,
                    TrainingJob.checkpoint_request_type,
                ).where(
                    TrainingJob.id == job_id,
                    TrainingJob.owner_id == owner_id,
                )
            ).first()
            db.rollback()
            if row is not None and row[0] and row[1] in ("full", "weights_only"):
                return str(row[1])
            return None

        def clear_checkpoint_request(kind: str) -> None:
            db.rollback()
            db.execute(
                update(TrainingJob)
                .where(
                    TrainingJob.id == job_id,
                    TrainingJob.owner_id == owner_id,
                    TrainingJob.lease_owner == worker_id,
                    TrainingJob.lease_fence == fence,
                    TrainingJob.checkpoint_requested.is_(True),
                    TrainingJob.checkpoint_request_type == kind,
                )
                .values(
                    checkpoint_requested=False,
                    checkpoint_request_type=None,
                    updated_at=utcnow(),
                )
            )
            db.commit()

        from app.engine.training.context import TrainingContext
        from app.engine.training.engine import TrainingEngine

        context = TrainingContext(
            job_id=job_id,
            owner_id=owner_id,
            config_hash=job.config_hash,
            strategy=job.strategy,
            config=config,
            model_config=model_config,
            model_series=model.series,
            architecture_key=model_config.architecture,
            model_version_id=version.id,
            dataset_version_id=dataset_version.id,
            dataset_path=Path(dataset_path),
            dataset_expected_sha256=artifact.sha256,
            tokenizer_sha256=tokenizer.artifact_sha256 or "",
            sequence_length=config.sequence_length,
            pad_token_id=int(pad_id),
            pad_token_fallback=pad_fallback,
            device=selection.assigned_device,
            precision=selection.precision,
            seed=config.seed,
            on_heartbeat=on_heartbeat,
            on_step=on_step,
            on_status=on_status,
            on_prepared=on_prepared,
            on_metric=on_metric,
            checkpoint_handler=checkpoint_handler,
            resume_state=resume_full_state,
            resume_weights_state=resume_weights_state,
            resume_mode=resume_mode,
            get_checkpoint_request=get_checkpoint_request,
            clear_checkpoint_request=clear_checkpoint_request,
            runtime_limit_seconds=float(runtime_limit_minutes) * 60.0,
        )
        result = TrainingEngine().run(context)
        return _finalize_completed(db, job_id, worker_id, result, fence=fence)
    except TrainingCancelled:
        return _finalize_cancelled(db, job_id, worker_id, fence=fence)
    except TrainingLeaseLost:
        return "lease_lost"
    except Exception as exc:
        code, message, details = _failure_info(exc)
        logger.warning(
            "training_job_failed",
            extra={
                "training_job_id": job_id,
                "worker_id": worker_id,
                "error_code": code,
            },
        )
        return _fail_job(db, job_id, worker_id, code, message, details, fence=fence)


def execute_training_job(
    job_id: str,
    bind=None,
    worker_id: str | None = None,
    checkpoint_handler: Any = None,
) -> None:
    """Inline/background entry point: claim one dispatched job and run it."""

    factory = _factory_for_bind(bind)
    db = factory()
    try:
        wid = worker_id or f"inline-{uuid4().hex[:12]}"
        claimed = claim_job(db, job_id, worker_id=wid)
        if claimed is None:
            return
        process_claimed_job(
            db,
            claimed,
            worker_id=claimed.lease_owner or wid,
            checkpoint_handler=checkpoint_handler,
        )
    finally:
        db.close()


def run_worker_once(
    *,
    session_factory=None,
    worker_id: str | None = None,
    job_id: str | None = None,
    checkpoint_handler: Any = None,
) -> str | None:
    """Claim and process one queued+dispatched job. Returns its ID, or None."""

    factory = session_factory or _factory_for_bind(None)
    db = factory()
    try:
        wid = worker_id or f"training-worker-{uuid4().hex[:12]}"
        claimed = claim_job(db, job_id, worker_id=wid)
        if claimed is None:
            return None
        process_claimed_job(
            db,
            claimed,
            worker_id=claimed.lease_owner or wid,
            checkpoint_handler=checkpoint_handler,
        )
        return claimed.id
    finally:
        db.close()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="GCG Genesis M4 training worker (real PyTorch execution)."
    )
    parser.add_argument("--once", action="store_true", help="Process at most one job and exit.")
    parser.add_argument("--worker-id", default=None, help="Stable worker identifier for logs/leases.")
    args = parser.parse_args()
    logging.basicConfig(
        level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = get_settings()
    worker_id = args.worker_id or f"training-worker-{uuid4().hex[:12]}"
    logger.info(
        "training_worker_started",
        extra={"worker_id": worker_id, "poll_seconds": settings.training_worker_poll_seconds},
    )
    while True:
        processed: str | None = None
        try:
            processed = run_worker_once(worker_id=worker_id)
            if processed is not None:
                logger.info(
                    "training_worker_finished_job",
                    extra={"worker_id": worker_id, "training_job_id": processed},
                )
        except Exception:
            if args.once:
                raise
            logger.exception("training_worker_poll_failed", extra={"worker_id": worker_id})
        if args.once:
            break
        if processed is None:
            time.sleep(settings.training_worker_poll_seconds)


if __name__ == "__main__":
    main()

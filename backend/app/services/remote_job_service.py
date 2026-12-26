"""M5.1 isolated remote compute jobs executed by Genesis Compute Agents.

The backend generates allowlisted payloads from owner input, assigns them to
an authenticated online worker, validates reported results, and keeps a full
owner-scoped history. Agents never receive shell commands or server secrets.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import new_id, utcnow
from app.models.worker import RemoteComputeJob, Worker
from app.schemas.worker import (
    HardwareTestResult,
    RemoteJobAssignment,
    RemoteJobCreate,
    RemoteJobListResponse,
    RemoteJobProgressRequest,
    RemoteJobResponse,
    RemoteJobResultRequest,
    TrainingSmokeResult,
    WorkerCompatibilityItem,
    WorkerCompatibilityResponse,
)
from app.services import audit_service
from app.worker.events import WorkerEventManager
from app.worker.manager import WorkerManager
from app.worker.scheduler import worker_available_resources

RESULT_MODELS = {
    "hardware_test": HardwareTestResult,
    "training_smoke": TrainingSmokeResult,
}
ACTIVE_STATUSES = ("queued", "running")
TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _job_response(job: RemoteComputeJob) -> RemoteJobResponse:
    return RemoteJobResponse(
        id=job.id,
        worker_id=job.worker_id,
        kind=job.kind,  # type: ignore[arg-type]
        status=job.status,  # type: ignore[arg-type]
        progress=int(job.progress or 0),
        progress_message=job.progress_message or "",
        result=dict(job.result) if isinstance(job.result, dict) else None,
        error_code=job.error_code,
        error_message=job.error_message,
        cancel_requested=bool(job.cancel_requested),
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def _require_worker(db: Session, owner_id: str, worker_id: str) -> Worker:
    worker = db.scalar(
        select(Worker).where(Worker.id == worker_id, Worker.owner_id == owner_id)
    )
    if worker is None:
        raise AppError(status_code=404, code="worker_not_found", message="Worker not found.")
    return worker


def _require_job(
    db: Session, owner_id: str, worker_id: str, job_id: str
) -> RemoteComputeJob:
    job = db.scalar(
        select(RemoteComputeJob).where(
            RemoteComputeJob.id == job_id,
            RemoteComputeJob.worker_id == worker_id,
            RemoteComputeJob.owner_id == owner_id,
        )
    )
    if job is None:
        raise AppError(status_code=404, code="remote_job_not_found", message="Remote job not found.")
    return job


def _online(worker: Worker, now) -> bool:
    return bool(
        worker.enabled
        and not worker.maintenance_mode
        and worker.status == "online"
        and worker.heartbeat_expires_at is not None
        and worker.heartbeat_expires_at > now
    )


def create_remote_job(
    db: Session, owner_id: str, actor_id: str, worker_id: str, payload: RemoteJobCreate
) -> RemoteJobResponse:
    settings = get_settings()
    WorkerManager().recover_stale_workers(db, owner_id=owner_id)
    worker = _require_worker(db, owner_id, worker_id)
    now = utcnow()
    if not _online(worker, now):
        raise AppError(
            status_code=409,
            code="worker_not_online",
            message="The agent must be online with a fresh heartbeat before it can receive a job.",
        )
    active = db.scalar(
        select(RemoteComputeJob.id).where(
            RemoteComputeJob.worker_id == worker.id,
            RemoteComputeJob.status.in_(ACTIVE_STATUSES),
        )
    )
    if active is not None:
        raise AppError(
            status_code=409,
            code="worker_busy",
            message="This worker already has a queued or running remote job.",
        )
    if payload.kind == "training_smoke" and not worker.torch_installed:
        raise AppError(
            status_code=422,
            code="worker_torch_missing",
            message="The agent did not report a PyTorch runtime. Configure a Python runtime with PyTorch before sending a training probe.",
        )
    if payload.device == "cuda":
        if not (worker.torch_installed and worker.cuda_available):
            raise AppError(
                status_code=422,
                code="worker_gpu_unavailable",
                message="CUDA with PyTorch is not available on this agent.",
            )
        gpus = [gpu for gpu in (worker.gpu_info or []) if isinstance(gpu, dict) and gpu.get("available")]
        if not gpus:
            raise AppError(
                status_code=422,
                code="worker_gpu_unavailable",
                message="No verified available GPU is reported by this agent.",
            )
    cpu_threads = max(1, min(2, int(worker.cpu_count or 1)))
    timeout_seconds = (
        min(120, payload.duration_seconds + 30)
        if payload.kind == "hardware_test"
        else min(300, max(30, payload.duration_seconds * 3))
    )
    job = RemoteComputeJob(
        id=new_id(),
        owner_id=owner_id,
        worker_id=worker.id,
        kind=payload.kind,
        status="queued",
        payload={
            "operation": payload.kind,
            "limits": {
                "timeout_seconds": timeout_seconds,
                "duration_seconds": payload.duration_seconds,
                "steps": payload.steps,
                "device": payload.device,
                "cpu_threads": cpu_threads,
                "memory_limit_mb": 1024,
                "disk_limit_mb": 256,
            },
        },
        progress=0,
        progress_message="Queued for the agent",
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="remote_job.queued",
        resource_type="remote_job",
        resource_id=job.id,
        summary=f"Queued isolated {job.kind} job on worker '{worker.name}'.",
        details={"worker_id": worker.id, "kind": job.kind, "limits": job.payload["limits"]},
    )
    WorkerEventManager.record_worker_event(
        db,
        owner_id=owner_id,
        worker_id=worker.id,
        event_type="remote_job.queued",
        summary=f"Isolated {job.kind} job queued by the owner.",
        details={"remote_job_id": job.id, "limits": job.payload["limits"]},
    )
    db.commit()
    db.refresh(job)
    return _job_response(job)


def list_remote_jobs(
    db: Session, owner_id: str, worker_id: str, *, limit: int = 50
) -> RemoteJobListResponse:
    _require_worker(db, owner_id, worker_id)
    total = int(
        db.scalar(
            select(func.count(RemoteComputeJob.id)).where(
                RemoteComputeJob.owner_id == owner_id,
                RemoteComputeJob.worker_id == worker_id,
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(RemoteComputeJob)
            .where(
                RemoteComputeJob.owner_id == owner_id,
                RemoteComputeJob.worker_id == worker_id,
            )
            .order_by(RemoteComputeJob.created_at.desc())
            .limit(max(1, min(limit, 100)))
        )
    )
    return RemoteJobListResponse(items=[_job_response(row) for row in rows], total=total)


def get_remote_job(
    db: Session, owner_id: str, worker_id: str, job_id: str
) -> RemoteJobResponse:
    _require_worker(db, owner_id, worker_id)
    return _job_response(_require_job(db, owner_id, worker_id, job_id))


def cancel_remote_job(
    db: Session, owner_id: str, actor_id: str, worker_id: str, job_id: str
) -> RemoteJobResponse:
    worker = _require_worker(db, owner_id, worker_id)
    job = _require_job(db, owner_id, worker_id, job_id)
    now = utcnow()
    if job.status in TERMINAL_STATUSES:
        raise AppError(
            status_code=409,
            code="remote_job_finished",
            message="This remote job has already finished.",
        )
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = now
        job.error_code = "cancelled_by_owner"
        job.error_message = "Cancelled by the owner before the agent started it."
    else:
        job.cancel_requested = True
        job.progress_message = "Cancellation requested by the owner"
    job.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="remote_job.cancel_requested",
        resource_type="remote_job",
        resource_id=job.id,
        summary=f"Cancellation requested for remote job {job.id[:8]} on worker '{worker.name}'.",
        details={"worker_id": worker.id, "status": job.status},
    )
    WorkerEventManager.record_worker_event(
        db,
        owner_id=owner_id,
        worker_id=worker.id,
        event_type="remote_job.cancel_requested",
        summary=f"Cancellation requested for isolated {job.kind} job.",
        details={"remote_job_id": job.id},
    )
    db.commit()
    db.refresh(job)
    return _job_response(job)


# ----------------------------------------------------------------------
# Worker-authenticated protocol
# ----------------------------------------------------------------------
def claim_next_remote_job(db: Session, worker: Worker) -> RemoteJobAssignment | None:
    settings = get_settings()
    now = utcnow()
    if not worker.enabled or worker.status in ("revoked", "disabled", "draining"):
        return None
    lease_seconds = max(60, int(settings.worker_heartbeat_timeout_seconds) * 3)
    stale = list(
        db.scalars(
            select(RemoteComputeJob).where(
                RemoteComputeJob.worker_id == worker.id,
                RemoteComputeJob.status == "running",
                RemoteComputeJob.lease_expires_at.is_not(None),
                RemoteComputeJob.lease_expires_at <= now,
            )
        )
    )
    for expired in stale:
        expired.status = "failed"
        expired.error_code = "agent_lease_expired"
        expired.error_message = "The agent did not renew the job lease in time."
        expired.finished_at = now
        expired.updated_at = now
    if stale:
        db.commit()
    job = db.scalar(
        select(RemoteComputeJob)
        .where(
            RemoteComputeJob.worker_id == worker.id,
            RemoteComputeJob.owner_id == worker.owner_id,
            RemoteComputeJob.status == "queued",
        )
        .order_by(RemoteComputeJob.created_at.asc())
        .limit(1)
    )
    if job is None:
        return None
    job.status = "running"
    job.started_at = now
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.progress = 1
    job.progress_message = "Job accepted by the agent"
    job.updated_at = now
    WorkerEventManager.record_worker_event(
        db,
        owner_id=worker.owner_id,
        worker_id=worker.id,
        event_type="remote_job.started",
        summary=f"Agent started isolated {job.kind} job.",
        details={"remote_job_id": job.id},
    )
    db.commit()
    db.refresh(job)
    return RemoteJobAssignment(
        id=job.id,
        kind=job.kind,  # type: ignore[arg-type]
        payload=dict(job.payload or {}),
        lease_expires_at=job.lease_expires_at,
    )


def _worker_job(db: Session, worker: Worker, job_id: str) -> RemoteComputeJob:
    job = db.scalar(
        select(RemoteComputeJob).where(
            RemoteComputeJob.id == job_id,
            RemoteComputeJob.worker_id == worker.id,
            RemoteComputeJob.owner_id == worker.owner_id,
        )
    )
    if job is None:
        raise AppError(status_code=404, code="remote_job_not_found", message="Remote job not found.")
    return job


def report_progress(
    db: Session, worker: Worker, job_id: str, payload: RemoteJobProgressRequest
) -> RemoteJobResponse:
    job = _worker_job(db, worker, job_id)
    if job.status != "running":
        raise AppError(
            status_code=409,
            code="remote_job_not_running",
            message="Progress can only be reported for a running job.",
        )
    job.progress = max(int(job.progress or 0), max(0, min(99, payload.progress)))
    job.progress_message = payload.message.strip()[:200]
    job.lease_expires_at = utcnow() + timedelta(
        seconds=max(60, int(get_settings().worker_heartbeat_timeout_seconds) * 3)
    )
    job.updated_at = utcnow()
    db.commit()
    db.refresh(job)
    return _job_response(job)


def report_result(
    db: Session, worker: Worker, job_id: str, payload: RemoteJobResultRequest
) -> RemoteJobResponse:
    job = _worker_job(db, worker, job_id)
    if job.status != "running":
        raise AppError(
            status_code=409,
            code="remote_job_not_running",
            message="A result can only be reported for a running job.",
        )
    now = utcnow()
    status = payload.status
    if job.cancel_requested and status == "completed":
        status = "cancelled"
    if status == "completed":
        model = RESULT_MODELS[job.kind]
        try:
            validated = model.model_validate(payload.result or {})
        except ValidationError:
            raise AppError(
                status_code=422,
                code="remote_job_result_invalid",
                message="The agent reported a result that does not match the job schema.",
            ) from None
        job.result = validated.model_dump(mode="json")
        job.progress = 100
        job.progress_message = "Completed and verified by Genesis"
        job.error_code = None
        job.error_message = None
    elif status == "cancelled":
        job.result = None
        job.error_code = "cancelled"
        job.error_message = (
            payload.error_message or "The job was cancelled."
        )[:300]
        job.progress_message = "Cancelled"
    else:
        job.result = None
        job.error_code = (payload.error_code or "agent_error")[:64]
        job.error_message = (payload.error_message or "The agent reported a failure.")[:300]
        job.progress_message = "Failed"
    job.status = status
    job.finished_at = now
    job.lease_expires_at = None
    job.updated_at = now
    audit_service.record(
        db,
        owner_id=job.owner_id,
        actor_id=worker.owner_id,
        action=f"remote_job.{status}",
        resource_type="remote_job",
        resource_id=job.id,
        summary=f"Remote {job.kind} job {status} on worker '{worker.name}'.",
        details={"worker_id": worker.id, "error_code": job.error_code},
    )
    WorkerEventManager.record_worker_event(
        db,
        owner_id=worker.owner_id,
        worker_id=worker.id,
        event_type=f"remote_job.{status}",
        summary=f"Isolated {job.kind} job ended with status '{status}'.",
        details={"remote_job_id": job.id, "error_code": job.error_code},
    )
    db.commit()
    db.refresh(job)
    return _job_response(job)


# ----------------------------------------------------------------------
# Compatibility for Training Center / Workers UI
# ----------------------------------------------------------------------
def worker_compatibility(
    db: Session,
    owner_id: str,
    *,
    min_ram_mb: int = 0,
    min_vram_mb: int = 0,
    require_torch: bool = True,
    require_cuda: bool = False,
) -> WorkerCompatibilityResponse:
    WorkerManager().recover_stale_workers(db, owner_id=owner_id)
    now = utcnow()
    rows = list(
        db.scalars(
            select(Worker)
            .where(Worker.owner_id == owner_id)
            .order_by(Worker.created_at.desc())
        )
    )
    items: list[WorkerCompatibilityItem] = []
    for worker in rows:
        if worker.status == "revoked":
            continue
        available = worker_available_resources(db, worker, now=now)
        online = _online(worker, now)
        reasons: list[str] = []
        if worker.status == "disabled":
            reasons.append("Worker is disabled.")
        if worker.maintenance_mode or worker.status == "draining":
            reasons.append("Worker is in maintenance/drain mode.")
        if not online:
            reasons.append("Worker is offline or has no fresh heartbeat.")
        if require_torch and not worker.torch_installed:
            reasons.append("PyTorch runtime is not reported by the agent.")
        if require_cuda:
            if not worker.cuda_available:
                reasons.append("CUDA is not available on this worker.")
            elif not any(gpu.get("runtime_available") for gpu in available["gpus"]):
                reasons.append("No verified available GPU is reported.")
        ram_free = available.get("ram_mb")
        if min_ram_mb > 0 and (ram_free is None or int(ram_free) < min_ram_mb):
            reasons.append(f"Free RAM is below the required {min_ram_mb} MB.")
        gpus = list(available.get("gpus") or [])
        vram_total = sum(int(gpu.get("memory_total_mb") or 0) for gpu in gpus) or None
        vram_free = sum(int(gpu.get("free_vram_mb") or 0) for gpu in gpus) or None
        if min_vram_mb > 0 and (vram_free is None or vram_free < min_vram_mb):
            reasons.append(f"Free verified VRAM is below the required {min_vram_mb} MB.")
        items.append(
            WorkerCompatibilityItem(
                worker_id=worker.id,
                name=worker.name,
                display_name=worker.display_name,
                status=worker.status,  # type: ignore[arg-type]
                environment=worker.environment,  # type: ignore[arg-type]
                online=online,
                compatible=not reasons,
                reasons=reasons,
                cpu_count=worker.cpu_count,
                ram_total_mb=worker.ram_total_mb,
                ram_free_mb=int(ram_free) if ram_free is not None else None,
                gpu_count=len(gpus),
                vram_total_mb=vram_total,
                vram_free_mb=vram_free,
                cuda_available=bool(worker.cuda_available),
                torch_installed=bool(worker.torch_installed),
                torch_version=worker.torch_version,
                worker_version=worker.worker_version,
                last_heartbeat_at=worker.last_heartbeat_at,
            )
        )
    return WorkerCompatibilityResponse(items=items, total=len(items))

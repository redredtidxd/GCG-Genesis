"""Owner-scoped Worker System API service."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.training import TrainingJob
from app.models.worker import ResourceReservation, Worker
from app.schemas.worker import (
    PairingCodeResponse,
    ReservationResponse,
    WorkerActionRequest,
    WorkerAvailableResources,
    WorkerCapabilitiesResponse,
    WorkerCreate,
    WorkerEnrollRequest,
    WorkerEnrollResult,
    WorkerEnrollmentResponse,
    WorkerEventListResponse,
    WorkerGpuResponse,
    WorkerHardwareResponse,
    WorkerHeartbeatRequest,
    WorkerHeartbeatResponse,
    WorkerListResponse,
    WorkerResponse,
)
from app.worker.events import WorkerEventManager
from app.worker.manager import WorkerManager
from app.worker.resource_monitor import WorkerResourceMonitor
from app.worker.scheduler import WorkerScheduler, worker_available_resources


def _gpu_responses(worker: Worker) -> list[WorkerGpuResponse]:
    items: list[WorkerGpuResponse] = []
    for gpu in worker.gpu_info or []:
        if not isinstance(gpu, dict):
            continue
        items.append(
            WorkerGpuResponse(
                index=int(gpu.get("index") or 0),
                name=str(gpu.get("name") or "GPU"),
                memory_total_mb=int(gpu.get("memory_total_mb") or 0),
                memory_used_mb=gpu.get("memory_used_mb"),
                utilization_percent=gpu.get("utilization_percent"),
                temperature_c=gpu.get("temperature_c"),
                cuda_capability=gpu.get("cuda_capability"),
                driver_version=gpu.get("driver_version"),
                available=bool(gpu.get("available", False)),
            )
        )
    return sorted(items, key=lambda item: item.index)


def worker_response(db: Session, worker: Worker) -> WorkerResponse:
    from app.core.utils import utcnow

    now = utcnow()
    fresh = bool(
        worker.heartbeat_expires_at is not None and worker.heartbeat_expires_at > now
    )
    if worker.status == "online" and fresh:
        connection = "online"
    elif worker.status == "online":
        connection = "stale"
    else:
        connection = worker.status
    available = worker_available_resources(db, worker, now=now)
    reservations = [
        ReservationResponse(
            id=item.id,
            worker_id=item.worker_id,
            training_job_id=item.training_job_id,
            evaluation_run_id=item.evaluation_run_id,
            task_kind=item.task_kind,
            resource_type=item.resource_type,
            units=item.units,
            device_index=item.device_index,
            fencing_token=item.fencing_token,
            status=item.status,
            created_at=item.created_at,
            released_at=item.released_at,
            release_reason=item.release_reason,
        )
        for item in available["reservations"]
    ]
    return WorkerResponse(
        id=worker.id,
        name=worker.name,
        display_name=worker.display_name,
        environment=worker.environment,  # type: ignore[arg-type]
        status=worker.status,  # type: ignore[arg-type]
        description=worker.description or "",
        tags=list(worker.tags or []),
        enabled=bool(worker.enabled),
        enrollment_expires_at=(
            worker.enrollment_expires_at if worker.status == "pending" else None
        ),
        maintenance_mode=bool(worker.maintenance_mode),
        heartbeat_fresh=fresh,
        connection_status=connection,
        hardware=WorkerHardwareResponse(
            os_name=worker.os_name,
            os_version=worker.os_version,
            architecture=worker.architecture,
            cpu_model=worker.cpu_model,
            cpu_count=worker.cpu_count,
            ram_total_mb=worker.ram_total_mb,
            gpus=_gpu_responses(worker),
            cuda_available=bool(worker.cuda_available),
            cuda_version=worker.cuda_version,
            cuda_capability=worker.cuda_capability,
            torch_installed=bool(worker.torch_installed),
            torch_version=worker.torch_version,
        ),
        capabilities=WorkerCapabilitiesResponse(
            precisions=list(worker.precisions or []),
            supported_architectures=list(worker.supported_architectures or []),
            supported_strategies=list(worker.supported_strategies or []),
            worker_version=worker.worker_version,
        ),
        resource_utilization=(
            dict(worker.resource_utilization) if worker.resource_utilization else None
        ),
        current_job_id=worker.current_job_id,
        current_task_kind=worker.current_task_kind,
        last_heartbeat_at=worker.last_heartbeat_at,
        heartbeat_expires_at=worker.heartbeat_expires_at,
        connected_at=worker.connected_at,
        created_at=worker.created_at,
        updated_at=worker.updated_at,
        active_reservations=reservations,
        available_resources=WorkerAvailableResources(
            cpu_cores=available["cpu_cores"],
            ram_mb=available["ram_mb"],
            gpus=available["gpus"],
            note=available["note"],
        ),
    )


def _require_worker(db: Session, owner_id: str, worker_id: str) -> Worker:
    worker = db.scalar(
        select(Worker).where(Worker.id == worker_id, Worker.owner_id == owner_id)
    )
    if worker is None:
        raise AppError(status_code=404, code="worker_not_found", message="Worker not found.")
    return worker


def create_worker(
    db: Session, owner_id: str, actor_id: str, payload: WorkerCreate
) -> WorkerEnrollmentResponse:
    worker, raw_token, expires_at = WorkerManager().create_worker(
        db, owner_id, actor_id, payload
    )
    return WorkerEnrollmentResponse(
        worker_id=worker.id,
        name=worker.name,
        status=worker.status,  # type: ignore[arg-type]
        enrollment_token=raw_token,
        enrollment_expires_at=expires_at,
        message=(
            "Worker registered. Give this one-time enrollment token to the worker process; "
            "it is shown only once and expires automatically."
        ),
    )


def enroll_worker(
    db: Session, payload: WorkerEnrollRequest, *, client_key: str = "global"
) -> WorkerEnrollResult:
    worker, raw_token, expires_at = WorkerManager().enroll(
        db, payload, client_key=client_key
    )
    return WorkerEnrollResult(
        worker_id=worker.id,
        name=worker.name,
        worker_token=raw_token,
        token_expires_at=expires_at,
        heartbeat_interval_seconds=WorkerManager().heartbeat_interval_seconds(),
        message=(
            "Enrollment succeeded. Store the worker credential securely and send heartbeats "
            "with 'Authorization: Bearer <worker_token>'."
        ),
    )


def list_workers(
    db: Session, owner_id: str, *, limit: int = 50, offset: int = 0
) -> WorkerListResponse:
    WorkerManager().recover_stale_workers(db, owner_id=owner_id)
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    total = int(
        db.scalar(select(func.count(Worker.id)).where(Worker.owner_id == owner_id)) or 0
    )
    rows = list(
        db.scalars(
            select(Worker)
            .where(Worker.owner_id == owner_id)
            .order_by(Worker.created_at.desc(), Worker.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return WorkerListResponse(
        items=[worker_response(db, worker) for worker in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_worker(db: Session, owner_id: str, worker_id: str) -> WorkerResponse:
    WorkerManager().recover_stale_workers(db, owner_id=owner_id)
    worker = _require_worker(db, owner_id, worker_id)
    return worker_response(db, worker)


def worker_events(
    db: Session, owner_id: str, worker_id: str, *, limit: int = 50, offset: int = 0
) -> WorkerEventListResponse:
    _require_worker(db, owner_id, worker_id)
    return WorkerEventManager.list_worker_events(
        db, owner_id, worker_id, limit=limit, offset=offset
    )


def worker_jobs(
    db: Session, owner_id: str, worker_id: str, *, limit: int = 50, offset: int = 0
) -> list[dict]:
    _require_worker(db, owner_id, worker_id)
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    rows = list(
        db.scalars(
            select(TrainingJob)
            .where(
                TrainingJob.owner_id == owner_id,
                TrainingJob.assigned_worker_id == worker_id,
            )
            .order_by(TrainingJob.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return [
        {
            "id": job.id,
            "job_id": job.job_id,
            "status": job.status,
            "strategy": job.strategy,
            "priority": job.priority,
            "current_step": job.current_step,
            "max_steps": job.max_steps,
            "lease_owner": job.lease_owner,
            "lease_fence": int(job.lease_fence or 0),
            "created_at": job.created_at.isoformat(),
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        }
        for job in rows
    ]


def issue_pairing_code(
    db: Session, owner_id: str, actor_id: str, worker_id: str
) -> PairingCodeResponse:
    worker, raw_token, expires_at = WorkerManager().issue_pairing_code(
        db, owner_id, actor_id, worker_id
    )
    return PairingCodeResponse(
        worker_id=worker.id,
        name=worker.name,
        status=worker.status,  # type: ignore[arg-type]
        enrollment_token=raw_token,
        enrollment_expires_at=expires_at,
        message=(
            "New one-time pairing code issued. It is shown only once, expires "
            "automatically, and replaces any previous code."
        ),
    )


def rotate_credentials(
    db: Session, owner_id: str, actor_id: str, worker_id: str
) -> dict:
    worker, raw_token, expires_at = WorkerManager().rotate_credentials(
        db, owner_id, actor_id, worker_id
    )
    return {
        "worker_id": worker.id,
        "worker_token": raw_token,
        "token_expires_at": expires_at,
        "message": "Previous credentials were revoked. Update the worker with the new token.",
    }


def enable_worker(
    db: Session, owner_id: str, actor_id: str, worker_id: str
) -> WorkerResponse:
    worker = WorkerManager().enable(db, owner_id, actor_id, worker_id)
    return worker_response(db, worker)


def disable_worker(
    db: Session, owner_id: str, actor_id: str, worker_id: str
) -> WorkerResponse:
    worker = WorkerManager().disable(db, owner_id, actor_id, worker_id)
    return worker_response(db, worker)


def drain_worker(
    db: Session, owner_id: str, actor_id: str, worker_id: str
) -> WorkerResponse:
    worker = WorkerManager().drain(db, owner_id, actor_id, worker_id)
    return worker_response(db, worker)


def revoke_worker(
    db: Session,
    owner_id: str,
    actor_id: str,
    worker_id: str,
    payload: WorkerActionRequest | None = None,
) -> WorkerResponse:
    worker = WorkerManager().revoke(
        db,
        owner_id,
        actor_id,
        worker_id,
        reason=payload.reason if payload else None,
    )
    return worker_response(db, worker)


def remove_worker(db: Session, owner_id: str, actor_id: str, worker_id: str) -> None:
    WorkerManager().remove(db, owner_id, actor_id, worker_id)


# ----------------------------------------------------------------------
# Worker-authenticated operations (bearer token, not session)
# ----------------------------------------------------------------------
def heartbeat(
    db: Session, raw_token: str | None, payload: WorkerHeartbeatRequest
) -> WorkerHeartbeatResponse:
    manager = WorkerManager()
    worker, _token = manager.authenticate(db, raw_token)
    result = manager.heartbeat(db, worker, payload)
    return WorkerHeartbeatResponse(**result)


def rotate_self(db: Session, raw_token: str | None) -> dict:
    manager = WorkerManager()
    worker, _token = manager.authenticate(db, raw_token)
    raw, expires_at = manager.rotate_self_credentials(db, worker)
    return {
        "worker_id": worker.id,
        "worker_token": raw,
        "token_expires_at": expires_at,
        "message": "Credential rotated. The previous token is revoked.",
    }


def scheduler_queue(db: Session, owner_id: str, *, limit: int = 50) -> dict:
    from app.worker.recovery import WorkerRecoveryManager

    # Reconcile stale leases/workers before showing queue decisions.
    WorkerManager().recover_stale_workers(db, owner_id=owner_id)
    WorkerScheduler().reconcile_reservations(db, owner_id=owner_id)
    WorkerRecoveryManager().recover_after_lease_loss(
        db, owner_id=owner_id, auto_recover=False
    )
    return WorkerScheduler().queue_snapshot(db, owner_id, limit=limit)


def run_scheduler(
    db: Session, owner_id: str
) -> dict:
    from app.worker.recovery import WorkerRecoveryManager

    recovery = WorkerRecoveryManager().recover_after_lease_loss(
        db, owner_id=owner_id, auto_recover=True
    )
    assigned = WorkerScheduler().assign_queued_jobs(db, owner_id=owner_id)
    return {
        "assigned_jobs": assigned,
        "recovery": recovery,
        "queue": WorkerScheduler().queue_snapshot(db, owner_id),
    }

"""WorkerManager: registration, enrollment, credentials, heartbeat, and lifecycle."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.experiment import EvaluationRun
from app.models.training import TrainingJob
from app.models.worker import RemoteComputeJob, ResourceReservation, Worker, WorkerToken
from app.schemas.worker import (
    WorkerCapabilitiesPayload,
    WorkerCreate,
    WorkerEnrollRequest,
    WorkerHeartbeatRequest,
)
from app.services import audit_service
from app.services.compute_service import SlidingWindowLimiter
from app.worker.events import WorkerEventManager

worker_auth_limiter = SlidingWindowLimiter("worker_auth")
worker_enroll_limiter = SlidingWindowLimiter("worker_enroll")
worker_heartbeat_limiter = SlidingWindowLimiter("worker_heartbeat")


def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _new_secret(prefix: str) -> str:
    return f"gcg_{prefix}_{secrets.token_urlsafe(24)}"


class WorkerManager:
    def heartbeat_interval_seconds(self) -> int:
        return get_settings().worker_heartbeat_seconds

    def _owned_worker(self, db: Session, owner_id: str, worker_id: str) -> Worker:
        worker = db.scalar(
            select(Worker).where(Worker.id == worker_id, Worker.owner_id == owner_id)
        )
        if worker is None:
            raise AppError(status_code=404, code="worker_not_found", message="Worker not found.")
        return worker

    def _active_jobs_for_worker(self, db: Session, worker_id: str) -> int:
        training = int(
            db.scalar(
                select(TrainingJob.id)
                .where(
                    TrainingJob.assigned_worker_id == worker_id,
                    TrainingJob.status.in_(("preparing", "running", "validating", "cancelling")),
                )
                .limit(1)
            )
            is not None
        )
        evaluation = int(
            db.scalar(
                select(EvaluationRun.id)
                .where(
                    EvaluationRun.lease_owner == worker_id,
                    EvaluationRun.status == "running",
                )
                .limit(1)
            )
            is not None
        )
        remote = int(
            db.scalar(
                select(RemoteComputeJob.id)
                .where(
                    RemoteComputeJob.worker_id == worker_id,
                    RemoteComputeJob.status.in_(("queued", "running")),
                )
                .limit(1)
            )
            is not None
        )
        return training + evaluation + remote

    # ------------------------------------------------------------------
    # Registration and enrollment
    # ------------------------------------------------------------------
    def create_worker(
        self, db: Session, owner_id: str, actor_id: str, payload: WorkerCreate
    ) -> tuple[Worker, str, Any]:
        settings = get_settings()
        now = utcnow()
        expires_at = now + timedelta(minutes=settings.worker_enrollment_ttl_minutes)
        raw_token = _new_secret("wkr_enroll")
        worker = Worker(
            id=new_id(),
            owner_id=owner_id,
            name=payload.name,
            display_name=payload.display_name,
            description=payload.description,
            tags=list(payload.tags),
            environment=payload.environment,
            status="pending",
            enabled=True,
            maintenance_mode=False,
            enrollment_token_hash=_hash_secret(raw_token),
            enrollment_expires_at=expires_at,
            gpu_info=[],
            precisions=[],
            supported_architectures=[],
            supported_strategies=[],
            capabilities={},
            created_at=now,
            updated_at=now,
        )
        db.add(worker)
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.registered",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Registered worker '{worker.name}' ({worker.environment}) with a one-time enrollment token.",
            details={
                "worker_id": worker.id,
                "name": worker.name,
                "environment": worker.environment,
                "enrollment_expires_at": expires_at.isoformat(),
            },
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.registered",
            summary=f"Worker '{worker.name}' registered; waiting for enrollment.",
            details={"environment": worker.environment},
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AppError(
                status_code=409,
                code="worker_name_exists",
                message="A worker with this name already exists in the workspace.",
                fields=[field_error("name", "Choose a different worker name.")],
            ) from None
        db.refresh(worker)
        return worker, raw_token, expires_at

    def enroll(
        self, db: Session, payload: WorkerEnrollRequest, *, client_key: str = "global"
    ) -> tuple[Worker, str, Any]:
        settings = get_settings()
        allowed, retry_after = worker_enroll_limiter.check(
            f"enroll:{client_key}",
            limit=settings.worker_enroll_rate_limit_per_minute,
            window_seconds=60.0,
        )
        if not allowed:
            raise AppError(
                status_code=429,
                code="worker_enroll_rate_limited",
                message="Too many worker enrollment attempts. Wait and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        now = utcnow()
        token_hash = _hash_secret(payload.enrollment_token.strip())
        worker = db.scalar(
            select(Worker).where(Worker.enrollment_token_hash == token_hash)
        )
        if (
            worker is None
            or worker.enrollment_expires_at is None
            or worker.enrollment_expires_at <= now
            or worker.status == "revoked"
            or not worker.enabled
        ):
            raise AppError(
                status_code=401,
                code="worker_enrollment_invalid",
                message="The enrollment token is invalid, expired, or already used. Issue a new token in Genesis.",
            )
        capabilities = payload.capabilities.model_validate(
            payload.capabilities.model_dump(mode="json")
        )
        flat = capabilities.flattened()
        # One-time use: clear the enrollment code before issuing a credential.
        worker.enrollment_token_hash = None
        worker.enrollment_expires_at = None
        for key, value in flat.items():
            setattr(worker, key, value)
        worker.capabilities = capabilities.model_dump(mode="json")
        worker.status = "online"
        worker.connected_at = now
        worker.last_heartbeat_at = now
        worker.heartbeat_expires_at = now + timedelta(seconds=settings.worker_heartbeat_timeout_seconds)
        worker.resource_utilization = None
        worker.updated_at = now
        db.execute(
            update(WorkerToken)
            .where(WorkerToken.worker_id == worker.id, WorkerToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        raw_token = _new_secret("wkr")
        expires_at = now + timedelta(days=settings.worker_token_ttl_days)
        db.add(
            WorkerToken(
                id=new_id(),
                worker_id=worker.id,
                owner_id=worker.owner_id,
                token_hash=_hash_secret(raw_token),
                created_at=now,
                expires_at=expires_at,
            )
        )
        audit_service.record(
            db,
            owner_id=worker.owner_id,
            actor_id=worker.owner_id,
            action="worker.enrolled",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Worker '{worker.name}' enrolled and reported validated capabilities.",
            details={
                "worker_id": worker.id,
                "worker_version": worker.worker_version,
                "os": worker.os_name,
                "architecture": worker.architecture,
                "cpu_count": worker.cpu_count,
                "ram_total_mb": worker.ram_total_mb,
                "cuda_available": bool(worker.cuda_available),
                "torch_version": worker.torch_version,
                "precisions": list(worker.precisions or []),
                "gpu_count": len(worker.gpu_info or []),
            },
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=worker.owner_id,
            worker_id=worker.id,
            event_type="worker.enrolled",
            summary=f"Worker '{worker.name}' enrolled with validated capabilities.",
            details={"worker_version": worker.worker_version},
        )
        db.commit()
        db.refresh(worker)
        return worker, raw_token, expires_at

    def authenticate(self, db: Session, raw_token: str | None) -> tuple[Worker, WorkerToken]:
        settings = get_settings()
        if not raw_token:
            raise AppError(status_code=401, code="worker_token_invalid", message="A worker token is required.")
        allowed, retry_after = worker_auth_limiter.check(
            f"auth:{_hash_secret(raw_token)[:16]}",
            limit=settings.worker_rate_limit_per_minute * 4,
            window_seconds=60.0,
        )
        if not allowed:
            raise AppError(
                status_code=429,
                code="worker_rate_limited",
                message="Too many worker requests. Slow down and retry.",
                headers={"Retry-After": str(retry_after)},
            )
        now = utcnow()
        token = db.scalar(
            select(WorkerToken).where(WorkerToken.token_hash == _hash_secret(raw_token))
        )
        if token is None or token.revoked_at is not None or token.expires_at <= now:
            raise AppError(
                status_code=401,
                code="worker_token_invalid",
                message="The worker credential is invalid, expired, or revoked.",
            )
        worker = db.scalar(
            select(Worker).where(Worker.id == token.worker_id, Worker.owner_id == token.owner_id)
        )
        if worker is None or worker.status == "revoked":
            raise AppError(
                status_code=401,
                code="worker_token_invalid",
                message="The worker credential is invalid, expired, or revoked.",
            )
        token.last_used_at = now
        return worker, token

    def heartbeat(
        self, db: Session, worker: Worker, payload: WorkerHeartbeatRequest
    ) -> dict[str, Any]:
        settings = get_settings()
        allowed, retry_after = worker_heartbeat_limiter.check(
            f"heartbeat:{worker.id}",
            limit=settings.worker_rate_limit_per_minute,
            window_seconds=60.0,
        )
        if not allowed:
            raise AppError(
                status_code=429,
                code="worker_rate_limited",
                message="Too many worker heartbeats. Slow down and retry.",
                details={"retry_after_seconds": retry_after},
            )
        now = utcnow()
        job_id = payload.current_job_id
        if job_id:
            if payload.current_task_kind == "training":
                owned = db.scalar(
                    select(TrainingJob.id).where(
                        TrainingJob.id == job_id,
                        TrainingJob.owner_id == worker.owner_id,
                        TrainingJob.assigned_worker_id == worker.id,
                    )
                )
            elif payload.current_task_kind == "remote_job":
                owned = db.scalar(
                    select(RemoteComputeJob.id).where(
                        RemoteComputeJob.id == job_id,
                        RemoteComputeJob.owner_id == worker.owner_id,
                        RemoteComputeJob.worker_id == worker.id,
                        RemoteComputeJob.status == "running",
                    )
                )
            else:
                owned = db.scalar(
                    select(EvaluationRun.id).where(
                        EvaluationRun.id == job_id,
                        EvaluationRun.owner_id == worker.owner_id,
                        EvaluationRun.lease_owner == worker.id,
                    )
                )
            if owned is None:
                raise AppError(
                    status_code=422,
                    code="worker_current_job_invalid",
                    message="The reported current job is not assigned to this worker.",
                    fields=[field_error("current_job_id", "Report a job assigned to this worker.")],
                )
        was_offline = worker.status in ("offline", "pending")
        if worker.status not in ("revoked", "disabled", "draining"):
            worker.status = "online"
        worker.last_heartbeat_at = now
        worker.heartbeat_expires_at = now + timedelta(
            seconds=settings.worker_heartbeat_timeout_seconds
        )
        if worker.connected_at is None:
            worker.connected_at = now
        worker.resource_utilization = payload.utilization.model_dump(mode="json")
        worker.current_job_id = payload.current_job_id
        worker.current_task_kind = payload.current_task_kind
        worker.updated_at = now
        if was_offline:
            WorkerEventManager.record_worker_event(
                db,
                owner_id=worker.owner_id,
                worker_id=worker.id,
                event_type="worker.connected",
                summary=f"Worker '{worker.name}' came online.",
                details={"worker_version": worker.worker_version},
            )
        cancel_requested = False
        if job_id:
            if payload.current_task_kind == "training":
                cancel_requested = bool(
                    db.scalar(
                        select(TrainingJob.cancel_requested).where(TrainingJob.id == job_id)
                    )
                )
            elif payload.current_task_kind == "remote_job":
                cancel_requested = bool(
                    db.scalar(
                        select(RemoteComputeJob.cancel_requested).where(
                            RemoteComputeJob.id == job_id
                        )
                    )
                )
            else:
                cancel_requested = bool(
                    db.scalar(
                        select(EvaluationRun.cancel_requested).where(EvaluationRun.id == job_id)
                    )
                )
        db.commit()
        return {
            "worker_id": worker.id,
            "status": worker.status,
            "maintenance_mode": bool(worker.maintenance_mode),
            "heartbeat_interval_seconds": settings.worker_heartbeat_seconds,
            "heartbeat_expires_at": worker.heartbeat_expires_at,
            "server_time": now,
            "cancel_requested_for_current_job": cancel_requested,
        }

    def rotate_credentials(
        self, db: Session, owner_id: str, actor_id: str, worker_id: str
    ) -> tuple[Worker, str, Any]:
        settings = get_settings()
        worker = self._owned_worker(db, owner_id, worker_id)
        if worker.status == "revoked":
            raise AppError(
                status_code=409,
                code="worker_revoked",
                message="A revoked worker cannot receive new credentials.",
            )
        now = utcnow()
        db.execute(
            update(WorkerToken)
            .where(WorkerToken.worker_id == worker.id, WorkerToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        worker.enrollment_token_hash = None
        worker.enrollment_expires_at = None
        worker.credential_rotated_at = now
        worker.updated_at = now
        raw_token = _new_secret("wkr")
        expires_at = now + timedelta(days=settings.worker_token_ttl_days)
        db.add(
            WorkerToken(
                id=new_id(),
                worker_id=worker.id,
                owner_id=worker.owner_id,
                token_hash=_hash_secret(raw_token),
                created_at=now,
                expires_at=expires_at,
            )
        )
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.credential_rotated",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Rotated credentials for worker '{worker.name}'; previous tokens were revoked.",
            details={"worker_id": worker.id},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.credential_rotated",
            summary=f"Credentials rotated for worker '{worker.name}'.",
        )
        db.commit()
        db.refresh(worker)
        return worker, raw_token, expires_at

    def rotate_self_credentials(
        self, db: Session, worker: Worker
    ) -> tuple[str, Any]:
        settings = get_settings()
        now = utcnow()
        db.execute(
            update(WorkerToken)
            .where(WorkerToken.worker_id == worker.id, WorkerToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        worker.credential_rotated_at = now
        worker.updated_at = now
        raw_token = _new_secret("wkr")
        expires_at = now + timedelta(days=settings.worker_token_ttl_days)
        db.add(
            WorkerToken(
                id=new_id(),
                worker_id=worker.id,
                owner_id=worker.owner_id,
                token_hash=_hash_secret(raw_token),
                created_at=now,
                expires_at=expires_at,
            )
        )
        audit_service.record(
            db,
            owner_id=worker.owner_id,
            actor_id=worker.owner_id,
            action="worker.credential_rotated",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Worker '{worker.name}' rotated its own credential.",
            details={"worker_id": worker.id, "self_service": True},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=worker.owner_id,
            worker_id=worker.id,
            event_type="worker.credential_rotated",
            summary=f"Worker '{worker.name}' rotated its own credential.",
        )
        db.commit()
        return raw_token, expires_at

    # ------------------------------------------------------------------
    # Maintenance and lifecycle actions
    # ------------------------------------------------------------------
    def issue_pairing_code(
        self, db: Session, owner_id: str, actor_id: str, worker_id: str
    ) -> tuple[Worker, str, Any]:
        """Issue a fresh single-use pairing code for a pending/offline worker."""

        settings = get_settings()
        worker = self._owned_worker(db, owner_id, worker_id)
        now = utcnow()
        if worker.status == "revoked":
            raise AppError(
                status_code=409,
                code="worker_revoked",
                message="A revoked worker cannot be paired again. Register a new worker.",
            )
        if worker.status == "online" and worker.heartbeat_expires_at and worker.heartbeat_expires_at > now:
            raise AppError(
                status_code=409,
                code="worker_already_online",
                message="This worker is already connected. Revoke or disconnect it before pairing again.",
            )
        if not worker.enabled:
            raise AppError(
                status_code=409,
                code="worker_disabled",
                message="Enable the worker before issuing a new pairing code.",
            )
        raw_token = _new_secret("wkr_enroll")
        expires_at = now + timedelta(minutes=settings.worker_enrollment_ttl_minutes)
        worker.enrollment_token_hash = _hash_secret(raw_token)
        worker.enrollment_expires_at = expires_at
        worker.status = "pending"
        worker.current_job_id = None
        worker.current_task_kind = None
        worker.updated_at = now
        db.execute(
            update(WorkerToken)
            .where(WorkerToken.worker_id == worker.id, WorkerToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.pairing_code_issued",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Issued a new one-time pairing code for worker '{worker.name}'.",
            details={"worker_id": worker.id, "enrollment_expires_at": expires_at.isoformat()},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.pairing_code_issued",
            summary=f"New one-time pairing code issued for '{worker.name}'.",
            details={"enrollment_expires_at": expires_at.isoformat()},
        )
        db.commit()
        db.refresh(worker)
        return worker, raw_token, expires_at

    def enable(self, db: Session, owner_id: str, actor_id: str, worker_id: str) -> Worker:
        worker = self._owned_worker(db, owner_id, worker_id)
        if worker.status == "revoked":
            raise AppError(
                status_code=409,
                code="worker_revoked",
                message="A revoked worker cannot be enabled. Register a new worker.",
            )
        now = utcnow()
        worker.enabled = True
        worker.maintenance_mode = False
        worker.status = (
            "online"
            if worker.last_heartbeat_at is not None
            and worker.heartbeat_expires_at is not None
            and worker.heartbeat_expires_at > now
            else "offline"
            if worker.last_heartbeat_at is not None
            else "pending"
        )
        if worker.status == "pending":
            worker.name = worker.name
        worker.updated_at = now
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.enabled",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Enabled worker '{worker.name}'.",
            details={"worker_id": worker.id, "status": worker.status},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.enabled",
            summary=f"Worker '{worker.name}' enabled.",
        )
        db.commit()
        db.refresh(worker)
        return worker

    def disable(
        self, db: Session, owner_id: str, actor_id: str, worker_id: str
    ) -> Worker:
        worker = self._owned_worker(db, owner_id, worker_id)
        if worker.status == "revoked":
            raise AppError(
                status_code=409,
                code="worker_revoked",
                message="A revoked worker cannot be disabled.",
            )
        now = utcnow()
        worker.enabled = False
        worker.status = "disabled"
        worker.updated_at = now
        self._release_unstarted_assignments(db, worker, "worker_disabled")
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.disabled",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Disabled worker '{worker.name}'. It will not receive new jobs.",
            details={"worker_id": worker.id},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.disabled",
            summary=f"Worker '{worker.name}' disabled.",
        )
        db.commit()
        db.refresh(worker)
        return worker

    def drain(self, db: Session, owner_id: str, actor_id: str, worker_id: str) -> Worker:
        worker = self._owned_worker(db, owner_id, worker_id)
        if worker.status == "revoked":
            raise AppError(
                status_code=409,
                code="worker_revoked",
                message="A revoked worker cannot be drained.",
            )
        now = utcnow()
        worker.maintenance_mode = True
        if worker.status not in ("disabled", "pending"):
            worker.status = "draining"
        worker.updated_at = now
        self._release_unstarted_assignments(db, worker, "worker_draining")
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.draining",
            resource_type="worker",
            resource_id=worker.id,
            summary=(
                f"Put worker '{worker.name}' in drain/maintenance mode. New jobs are blocked; "
                "active jobs are not terminated automatically."
            ),
            details={"worker_id": worker.id},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.draining",
            summary=f"Worker '{worker.name}' entered maintenance/drain mode.",
        )
        db.commit()
        db.refresh(worker)
        return worker

    def revoke(
        self,
        db: Session,
        owner_id: str,
        actor_id: str,
        worker_id: str,
        *,
        reason: str | None = None,
    ) -> Worker:
        worker = self._owned_worker(db, owner_id, worker_id)
        now = utcnow()
        worker.status = "revoked"
        worker.enabled = False
        worker.revoked_at = now
        worker.enrollment_token_hash = None
        worker.enrollment_expires_at = None
        worker.updated_at = now
        db.execute(
            update(WorkerToken)
            .where(WorkerToken.worker_id == worker.id, WorkerToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        self._release_unstarted_assignments(db, worker, "worker_revoked")
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.revoked",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Revoked worker '{worker.name}' and all of its credentials.",
            details={"worker_id": worker.id, "reason": (reason or "")[:200]},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=worker.id,
            event_type="worker.revoked",
            summary=f"Worker '{worker.name}' revoked.",
            details={"reason": (reason or "")[:200]},
        )
        db.commit()
        db.refresh(worker)
        return worker

    def remove(
        self, db: Session, owner_id: str, actor_id: str, worker_id: str
    ) -> None:
        worker = self._owned_worker(db, owner_id, worker_id)
        active = self._active_jobs_for_worker(db, worker.id)
        if active:
            raise AppError(
                status_code=409,
                code="worker_busy",
                message=(
                    "This worker has an active job. Wait for the job to finish, or cancel it, "
                    "before removing the worker."
                ),
            )
        now = utcnow()
        name = worker.name
        db.execute(
            update(ResourceReservation)
            .where(
                ResourceReservation.worker_id == worker.id,
                ResourceReservation.status == "active",
            )
            .values(status="released", released_at=now, release_reason="worker_removed")
        )
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="worker.removed",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Removed worker '{name}' from the workspace registry.",
            details={"worker_id": worker.id, "name": name},
        )
        WorkerEventManager.record_worker_event(
            db,
            owner_id=owner_id,
            worker_id=None,
            event_type="worker.removed",
            summary=f"Worker '{name}' removed.",
            details={"worker_id": worker.id, "name": name},
        )
        db.delete(worker)
        db.commit()

    def _release_unstarted_assignments(
        self, db: Session, worker: Worker, reason: str
    ) -> None:
        """Return queued assigned jobs to the queue without touching running jobs."""

        from app.worker.events import WorkerEventManager as Events

        queued = list(
            db.scalars(
                select(TrainingJob).where(
                    TrainingJob.assigned_worker_id == worker.id,
                    TrainingJob.status == "queued",
                )
            )
        )
        now = utcnow()
        for job in queued:
            job.assigned_worker_id = None
            job.schedule_reason = f"Assignment released ({reason}); job returned to the queue."
            job.updated_at = now
            Events.job_event(
                db,
                owner_id=job.owner_id,
                project_id=job.project_id,
                training_job_id=job.id,
                job_id=job.job_id,
                event_type="job.requeued",
                summary=f"Training job {job.id} returned to the queue ({reason}).",
                details={"worker_id": worker.id, "reason": reason},
            )
        db.execute(
            update(ResourceReservation)
            .where(
                ResourceReservation.worker_id == worker.id,
                ResourceReservation.status == "active",
                ResourceReservation.training_job_id.in_([job.id for job in queued])
                if queued
                else False,
            )
            .values(status="released", released_at=now, release_reason=reason[:120])
        )
        queued_remote = list(
            db.scalars(
                select(RemoteComputeJob).where(
                    RemoteComputeJob.worker_id == worker.id,
                    RemoteComputeJob.status == "queued",
                )
            )
        )
        for remote_job in queued_remote:
            remote_job.status = "cancelled"
            remote_job.finished_at = now
            remote_job.error_code = reason[:64]
            remote_job.error_message = f"Job cancelled before start ({reason})."[:300]
            remote_job.updated_at = now
        db.execute(
            update(RemoteComputeJob)
            .where(
                RemoteComputeJob.worker_id == worker.id,
                RemoteComputeJob.status == "running",
            )
            .values(cancel_requested=True, updated_at=now)
        )

    def mark_offline(self, db: Session, worker: Worker, *, reason: str = "graceful_shutdown") -> Worker:
        """Graceful worker shutdown: go offline and return unstarted assignments to the queue."""

        now = utcnow()
        if worker.status not in ("revoked", "disabled", "draining"):
            worker.status = "offline"
        worker.current_job_id = None
        worker.current_task_kind = None
        worker.heartbeat_expires_at = now
        worker.updated_at = now
        self._release_unstarted_assignments(db, worker, reason)
        WorkerEventManager.record_worker_event(
            db,
            owner_id=worker.owner_id,
            worker_id=worker.id,
            event_type="worker.disconnected",
            summary=f"Worker '{worker.name}' disconnected gracefully ({reason}).",
            details={"reason": reason},
        )
        audit_service.record(
            db,
            owner_id=worker.owner_id,
            actor_id=worker.owner_id,
            action="worker.disconnected",
            resource_type="worker",
            resource_id=worker.id,
            summary=f"Worker '{worker.name}' disconnected gracefully.",
            details={"worker_id": worker.id, "reason": reason},
        )
        db.commit()
        db.refresh(worker)
        return worker

    def recover_stale_workers(
        self, db: Session, *, owner_id: str | None = None
    ) -> int:
        """Mark workers with expired heartbeats offline and release stale reservations."""

        from app.worker.scheduler import WorkerScheduler

        now = utcnow()
        conditions = [
            Worker.status.in_(("online", "draining")),
            Worker.heartbeat_expires_at.is_not(None),
            Worker.heartbeat_expires_at <= now,
        ]
        if owner_id:
            conditions.append(Worker.owner_id == owner_id)
        workers = list(db.scalars(select(Worker).where(*conditions)))
        for worker in workers:
            worker.status = "offline"
            worker.current_job_id = None
            worker.current_task_kind = None
            worker.updated_at = now
            db.execute(
                update(RemoteComputeJob)
                .where(
                    RemoteComputeJob.worker_id == worker.id,
                    RemoteComputeJob.status == "running",
                )
                .values(
                    status="failed",
                    error_code="agent_offline",
                    error_message="The compute agent stopped sending heartbeats during the job.",
                    finished_at=now,
                    updated_at=now,
                )
            )
            WorkerScheduler().release_worker_reservations(
                db, worker.id, "heartbeat_timeout", status="expired", commit=False
            )
            WorkerEventManager.record_worker_event(
                db,
                owner_id=worker.owner_id,
                worker_id=worker.id,
                event_type="worker.disconnected",
                summary=f"Worker '{worker.name}' heartbeat expired; marked offline.",
                details={"last_heartbeat_at": worker.last_heartbeat_at.isoformat() if worker.last_heartbeat_at else None},
            )
            WorkerEventManager.job_event(
                db,
                owner_id=worker.owner_id,
                event_type="worker.disconnected",
                worker_id=worker.id,
                summary=f"Worker '{worker.name}' heartbeat expired; marked offline.",
                details={"worker_id": worker.id},
            )
        if workers:
            db.commit()
        return len(workers)

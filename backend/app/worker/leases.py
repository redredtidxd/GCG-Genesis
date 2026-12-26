"""WorkerLeaseManager: atomic claims, lease fencing, heartbeats, ownership guards."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.utils import utcnow
from app.models.experiment import EvaluationRun
from app.models.job import Job
from app.models.training import TrainingJob
from app.models.worker import ResourceReservation

TRAINING_ACTIVE = ("preparing", "running", "validating")
TRAINING_LEASE = ("preparing", "running", "validating", "cancelling")
TRAINING_TERMINAL = ("completed", "failed", "cancelled")
EVALUATION_LEASE = ("running",)
PRIORITY_ORDER = ("high", "normal", "low")


def priority_rank_case():
    """SQL ordering expression: high first, then normal, then low."""

    from sqlalchemy import case

    return case(
        (TrainingJob.priority == "high", 0),
        (TrainingJob.priority == "normal", 1),
        (TrainingJob.priority == "low", 2),
        else_=1,
    )


class WorkerLeaseManager:
    def __init__(self, *, lease_seconds: int | None = None) -> None:
        self.lease_seconds = lease_seconds or get_settings().training_lease_seconds

    # ------------------------------------------------------------------
    # Training job claims and guarded updates
    # ------------------------------------------------------------------
    def claim_training_job(
        self,
        db: Session,
        job_id: str | None,
        *,
        worker_id: str,
        require_assignment: bool = False,
    ) -> TrainingJob | None:
        """Atomically claim one queued, dispatched training job.

        The lease fence increments on every claim. Stale workers holding an old
        fence cannot update state, metrics, or checkpoints.
        """

        from app.services.training_service import reconcile_stale_jobs

        reconcile_stale_jobs(db)
        now = utcnow()
        lease_until = now + timedelta(seconds=self.lease_seconds)
        statement = select(
            TrainingJob.id, TrainingJob.job_id, TrainingJob.status
        ).where(
            TrainingJob.status == "queued",
            TrainingJob.dispatch_requested.is_(True),
            TrainingJob.cancel_requested.is_(False),
        )
        if job_id is not None:
            statement = statement.where(TrainingJob.id == job_id)
        else:
            statement = (
                statement.order_by(
                    priority_rank_case(), TrainingJob.created_at.asc(), TrainingJob.id.asc()
                ).limit(50)
            )
        candidates = db.execute(statement).all()
        for candidate_id, mirror_job_id, _previous in candidates:
            row = db.execute(
                select(TrainingJob.assigned_worker_id).where(TrainingJob.id == candidate_id)
            ).first()
            assigned_worker_id = row[0] if row else None
            if require_assignment and assigned_worker_id != worker_id:
                continue
            if assigned_worker_id is not None and assigned_worker_id != worker_id:
                # Assigned jobs belong only to the selected worker.
                continue
            result = db.execute(
                update(TrainingJob)
                .where(
                    TrainingJob.id == candidate_id,
                    TrainingJob.status == "queued",
                    TrainingJob.dispatch_requested.is_(True),
                    TrainingJob.cancel_requested.is_(False),
                    TrainingJob.lease_fence == TrainingJob.lease_fence,
                )
                .values(
                    status="preparing",
                    lease_owner=worker_id,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    lease_fence=TrainingJob.lease_fence + 1,
                    attempt_count=TrainingJob.attempt_count + 1,
                    started_at=func.coalesce(TrainingJob.started_at, now),
                    error_code=None,
                    error_message=None,
                    error_details=None,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                db.rollback()
                continue
            mirror = db.get(Job, mirror_job_id)
            if mirror is not None:
                mirror.state = "preparing"
                if mirror.started_at is None:
                    mirror.started_at = now
                mirror.error_code = None
                mirror.error_message = None
                mirror.finished_at = None
            db.commit()
            db.expire_all()
            claimed = db.get(TrainingJob, candidate_id)
            if claimed is not None:
                db.execute(
                    update(ResourceReservation)
                    .where(
                        ResourceReservation.training_job_id == candidate_id,
                        ResourceReservation.status == "active",
                    )
                    .values(fencing_token=int(claimed.lease_fence))
                )
                db.commit()
            return claimed
        return None

    def guarded_update(
        self,
        db: Session,
        *,
        job_id: str,
        worker_id: str,
        fence: int,
        values: dict[str, Any] | None = None,
    ) -> str:
        """Renew lease and apply values only while the exact fence owns the job."""

        db.rollback()
        now = utcnow()
        lease_until = now + timedelta(seconds=self.lease_seconds)
        payload: dict[str, Any] = {
            "lease_expires_at": lease_until,
            "heartbeat_at": now,
            "updated_at": now,
        }
        if values:
            payload.update(values)
        result = db.execute(
            update(TrainingJob)
            .where(
                TrainingJob.id == job_id,
                TrainingJob.lease_owner == worker_id,
                TrainingJob.lease_fence == int(fence),
                TrainingJob.status.in_(TRAINING_ACTIVE),
                TrainingJob.cancel_requested.is_(False),
            )
            .values(**payload)
        )
        if result.rowcount == 1:
            db.commit()
            return "ok"
        return self.lost_reason(db, job_id=job_id, worker_id=worker_id, fence=fence)

    def lost_reason(self, db: Session, *, job_id: str, worker_id: str, fence: int) -> str:
        db.rollback()
        db.expire_all()
        row = db.execute(
            select(
                TrainingJob.status,
                TrainingJob.cancel_requested,
                TrainingJob.lease_owner,
                TrainingJob.lease_fence,
            ).where(TrainingJob.id == job_id)
        ).first()
        if row is None:
            return "lease_lost"
        status, cancel_requested, lease_owner, current_fence = row
        if cancel_requested or status in ("cancelling", "cancelled"):
            return "cancelled"
        if lease_owner != worker_id or int(current_fence or 0) != int(fence):
            return "lease_lost"
        if status in TRAINING_TERMINAL:
            return "lease_lost"
        return "lease_lost"

    # ------------------------------------------------------------------
    # Evaluation job claims and ownership guards
    # ------------------------------------------------------------------
    def claim_evaluation_job(
        self,
        db: Session,
        run_id: str | None,
        *,
        worker_id: str,
        owner_id: str | None = None,
    ) -> EvaluationRun | None:
        from app.services.evaluation_service import reconcile_stale_evaluations

        reconcile_stale_evaluations(db)
        now = utcnow()
        lease_until = now + timedelta(seconds=self.lease_seconds)
        statement = select(EvaluationRun.id).where(
            EvaluationRun.status == "queued",
            EvaluationRun.dispatch_requested.is_(True),
            EvaluationRun.cancel_requested.is_(False),
            EvaluationRun.lease_owner.is_(None),
        )
        if owner_id:
            statement = statement.where(EvaluationRun.owner_id == owner_id)
        if run_id is not None:
            statement = statement.where(EvaluationRun.id == run_id)
        else:
            statement = statement.order_by(EvaluationRun.created_at.asc()).limit(25)
        for candidate_id in db.scalars(statement).all():
            result = db.execute(
                update(EvaluationRun)
                .where(
                    EvaluationRun.id == candidate_id,
                    EvaluationRun.status == "queued",
                    EvaluationRun.cancel_requested.is_(False),
                    EvaluationRun.lease_owner.is_(None),
                )
                .values(
                    status="running",
                    lease_owner=worker_id,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    lease_fence=EvaluationRun.lease_fence + 1,
                    attempt_count=EvaluationRun.attempt_count + 1,
                    started_at=func.coalesce(EvaluationRun.started_at, now),
                    error_code=None,
                    error_message=None,
                    error_details=None,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                db.rollback()
                continue
            mirror_id = db.execute(
                select(EvaluationRun.job_id).where(EvaluationRun.id == candidate_id)
            ).scalar_one_or_none()
            mirror = db.get(Job, mirror_id) if mirror_id else None
            if mirror is not None:
                mirror.state = "running"
                if mirror.started_at is None:
                    mirror.started_at = now
            db.commit()
            db.expire_all()
            return db.get(EvaluationRun, candidate_id)
        return None

    def guarded_evaluation_update(
        self,
        db: Session,
        *,
        run_id: str,
        worker_id: str,
        fence: int,
        values: dict[str, Any],
    ) -> str:
        db.rollback()
        now = utcnow()
        lease_until = now + timedelta(seconds=self.lease_seconds)
        payload = {
            "lease_expires_at": lease_until,
            "heartbeat_at": now,
            "updated_at": now,
            **values,
        }
        result = db.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.id == run_id,
                EvaluationRun.lease_owner == worker_id,
                EvaluationRun.lease_fence == int(fence),
                EvaluationRun.status == "running",
                EvaluationRun.cancel_requested.is_(False),
            )
            .values(**payload)
        )
        if result.rowcount == 1:
            db.commit()
            return "ok"
        db.rollback()
        db.expire_all()
        row = db.execute(
            select(
                EvaluationRun.status,
                EvaluationRun.cancel_requested,
                EvaluationRun.lease_owner,
                EvaluationRun.lease_fence,
            ).where(EvaluationRun.id == run_id)
        ).first()
        if row is None:
            return "lease_lost"
        status, cancel_requested, lease_owner, current_fence = row
        if cancel_requested or status == "cancelled":
            return "cancelled"
        if lease_owner != worker_id or int(current_fence or 0) != int(fence):
            return "lease_lost"
        return "lease_lost"

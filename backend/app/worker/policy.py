"""WorkerPolicyManager: configurable scheduling and fairness policies."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.training import TRAINING_ACTIVE_STATUSES, TrainingJob
from app.models.worker import Worker


@dataclass(frozen=True)
class SchedulingPolicy:
    max_active_jobs_per_worker: int
    max_active_jobs_per_owner: int
    heartbeat_timeout_seconds: int
    max_job_duration_minutes: int
    allow_disabled_workers: bool = False
    require_fresh_heartbeat: bool = True

    def as_dict(self) -> dict:
        return {
            "max_active_jobs_per_worker": self.max_active_jobs_per_worker,
            "max_active_jobs_per_owner": self.max_active_jobs_per_owner,
            "heartbeat_timeout_seconds": self.heartbeat_timeout_seconds,
            "max_job_duration_minutes": self.max_job_duration_minutes,
            "require_fresh_heartbeat": self.require_fresh_heartbeat,
            "priority_order": ["high", "normal", "low"],
            "note": (
                "Policy limits protect workers from overload and keep one owner from "
                "monopolizing the queue. Reservations are enforced per worker."
            ),
        }


class WorkerPolicyManager:
    def policy(self) -> SchedulingPolicy:
        settings = get_settings()
        return SchedulingPolicy(
            max_active_jobs_per_worker=1,
            max_active_jobs_per_owner=settings.worker_max_jobs_per_owner,
            heartbeat_timeout_seconds=settings.worker_heartbeat_timeout_seconds,
            max_job_duration_minutes=settings.worker_max_job_duration_minutes,
        )

    def owner_active_jobs(self, db: Session, owner_id: str) -> int:
        return int(
            db.scalar(
                select(func.count(TrainingJob.id)).where(
                    TrainingJob.owner_id == owner_id,
                    TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
                )
            )
            or 0
        )

    def worker_active_jobs(self, db: Session, worker_id: str) -> int:
        return int(
            db.scalar(
                select(func.count(TrainingJob.id)).where(
                    TrainingJob.assigned_worker_id == worker_id,
                    TrainingJob.status.in_(("preparing", "running", "validating", "cancelling")),
                )
            )
            or 0
        )

    def effective_runtime_limit_minutes(self, requested_minutes: int) -> int:
        """Apply the configurable operator ceiling without mutating config hashes."""

        ceiling = get_settings().worker_max_job_duration_minutes
        return max(1, min(int(requested_minutes), int(ceiling)))

    def owner_can_use_worker(self, db: Session, owner_id: str) -> tuple[bool, str | None]:
        policy = self.policy()
        active = self.owner_active_jobs(db, owner_id)
        if active >= policy.max_active_jobs_per_owner:
            return (
                False,
                f"Owner already has {active} active job(s); policy limit is "
                f"{policy.max_active_jobs_per_owner}.",
            )
        return True, None

    def worker_is_eligible_status(self, worker: Worker) -> tuple[bool, str]:
        if worker.status == "revoked":
            return False, "Worker is revoked."
        if not worker.enabled or worker.status == "disabled":
            return False, "Worker is disabled."
        if worker.maintenance_mode or worker.status == "draining":
            return False, "Worker is in maintenance/drain mode."
        if worker.status == "pending":
            return False, "Worker has not completed enrollment."
        return True, "Worker is enabled and available for scheduling."

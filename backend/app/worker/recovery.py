"""WorkerRecoveryManager: heartbeat expiry, lease loss, and checkpoint-based recovery."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.utils import utcnow
from app.models.checkpoint import Checkpoint
from app.models.experiment import EvaluationRun
from app.models.training import TrainingJob
from app.models.worker import Worker
from app.schemas.checkpoint import CheckpointResumeRequest
from app.worker.events import WorkerEventManager


class WorkerRecoveryManager:
    """Distinguishes temporary disconnection, worker failure, and job interruption.

    Recovery uses only verified full M5 checkpoints. If no verified resumable
    checkpoint exists (or the checkpoint is weights-only/corrupt), the job stays
    interrupted and is not restarted automatically.
    """

    def find_recovery_checkpoint(
        self, db: Session, owner_id: str, job: TrainingJob
    ) -> Checkpoint | None:
        """Return the newest verified full resumable checkpoint with remaining steps."""

        rows = list(
            db.scalars(
                select(Checkpoint)
                .where(
                    Checkpoint.owner_id == owner_id,
                    Checkpoint.training_job_id == job.id,
                    Checkpoint.checkpoint_type == "full",
                    Checkpoint.resumable.is_(True),
                    Checkpoint.verification_status == "verified",
                )
                .order_by(Checkpoint.step.desc(), Checkpoint.created_at.desc())
            )
        )
        for checkpoint in rows:
            if checkpoint.step >= job.max_steps:
                continue
            return checkpoint
        return None

    def recover_job(
        self,
        db: Session,
        job: TrainingJob,
        *,
        actor_id: str | None = None,
        auto_dispatch: bool = True,
    ) -> dict[str, Any]:
        """Attempt checkpoint-based recovery for an interrupted/failed job.

        The source job must be terminal. A new queued job is created through the
        M5 ResumeManager only when checkpoint integrity and compatibility pass.
        """

        if job.status not in ("interrupted", "failed", "cancelled"):
            return {
                "recovered": False,
                "reason": "Source job is still active or queued; wait for it to stop.",
                "training_job_id": None,
                "checkpoint_id": None,
            }
        checkpoint = self.find_recovery_checkpoint(db, job.owner_id, job)
        if checkpoint is None:
            WorkerEventManager.job_event(
                db,
                owner_id=job.owner_id,
                project_id=job.project_id,
                training_job_id=job.id,
                job_id=job.job_id,
                event_type="job.recovery_unavailable",
                summary=(
                    f"Training job {job.id} cannot be recovered automatically: no verified "
                    "full resumable checkpoint with remaining steps exists."
                ),
                details={"reason": "no_verified_full_checkpoint"},
            )
            db.commit()
            return {
                "recovered": False,
                "reason": (
                    "No verified full resumable checkpoint with remaining steps exists. "
                    "Weights-only or unverified checkpoints are never auto-resumed."
                ),
                "training_job_id": None,
                "checkpoint_id": None,
            }
        try:
            from app.engine.checkpointing.resume import ResumeManager

            new_job = ResumeManager().create_resumed_job(
                db,
                job.owner_id,
                actor_id or job.owner_id,
                checkpoint,
                CheckpointResumeRequest(mode="full"),
            )
        except Exception as exc:
            db.rollback()
            message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
            WorkerEventManager.job_event(
                db,
                owner_id=job.owner_id,
                project_id=job.project_id,
                training_job_id=job.id,
                job_id=job.job_id,
                event_type="job.recovery_failed",
                summary=f"Automatic recovery of training job {job.id} was refused: {message[:180]}",
                details={"checkpoint_id": checkpoint.id, "reason": message[:300]},
            )
            db.commit()
            return {
                "recovered": False,
                "reason": f"Checkpoint compatibility or integrity check failed: {message[:200]}",
                "training_job_id": None,
                "checkpoint_id": checkpoint.id,
            }
        if auto_dispatch:
            new_job.dispatch_requested = True
            now = utcnow()
            new_job.updated_at = now
            mirror = None
            from app.models.job import Job

            mirror = db.get(Job, new_job.job_id)
            if mirror is not None:
                mirror.state = "queued"
                mirror.finished_at = None
        WorkerEventManager.job_event(
            db,
            owner_id=job.owner_id,
            project_id=job.project_id,
            training_job_id=new_job.id,
            job_id=new_job.job_id,
            event_type="job.resumed",
            summary=(
                f"Recovered training job {job.id} from verified checkpoint {checkpoint.id} "
                f"at step {checkpoint.step} into job {new_job.id}."
            ),
            details={
                "source_training_job_id": job.id,
                "checkpoint_id": checkpoint.id,
                "checkpoint_step": checkpoint.step,
                "resumed_training_job_id": new_job.id,
                "auto_dispatched": bool(auto_dispatch),
            },
        )
        db.commit()
        return {
            "recovered": True,
            "reason": f"Created resumed job from verified checkpoint at step {checkpoint.step}.",
            "training_job_id": new_job.id,
            "checkpoint_id": checkpoint.id,
        }

    def recover_after_lease_loss(
        self,
        db: Session,
        *,
        owner_id: str | None = None,
        auto_recover: bool = True,
    ) -> dict[str, Any]:
        """Reconcile stale workers, expired leases, reservations, and evaluation runs."""

        from app.services.training_service import reconcile_stale_jobs
        from app.services.evaluation_service import reconcile_stale_evaluations
        from app.worker.manager import WorkerManager
        from app.worker.scheduler import WorkerScheduler

        workers_offline = WorkerManager().recover_stale_workers(db, owner_id=owner_id)
        interrupted = reconcile_stale_jobs(db)
        evaluations = reconcile_stale_evaluations(db)
        reservations = WorkerScheduler().reconcile_reservations(db, owner_id=owner_id)
        recovered: list[dict[str, Any]] = []
        if auto_recover:
            conditions = [TrainingJob.status == "interrupted"]
            if owner_id:
                conditions.append(TrainingJob.owner_id == owner_id)
            jobs = list(
                db.scalars(
                    select(TrainingJob)
                    .where(*conditions)
                    .order_by(TrainingJob.updated_at.asc())
                    .limit(25)
                )
            )
            for job in jobs:
                details = dict(job.error_details or {})
                if details.get("auto_recovery_attempted_at"):
                    continue
                result = self.recover_job(db, job)
                if result.get("recovered"):
                    recovered.append(result)
                # Mark the attempt so scheduler passes do not repeat events; the
                # explicit /training/jobs/{id}/recover endpoint remains available.
                refreshed = db.get(TrainingJob, job.id)
                if refreshed is not None and refreshed.status == "interrupted":
                    marked = dict(refreshed.error_details or {})
                    marked["auto_recovery_attempted_at"] = utcnow().isoformat()
                    if result.get("recovered") and result.get("training_job_id"):
                        marked["recovery_resumed_job_id"] = result["training_job_id"]
                    refreshed.error_details = marked
                    refreshed.updated_at = utcnow()
                    db.commit()
        return {
            "workers_offline": workers_offline,
            "jobs_interrupted": interrupted,
            "evaluations_interrupted": evaluations,
            "reservations_reconciled": reservations,
            "jobs_recovered": recovered,
        }

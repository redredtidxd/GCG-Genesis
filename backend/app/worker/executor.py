"""WorkerExecutor: claim assigned jobs, supervise execution, enforce runtime limits.

The daemon uses a supervised child process so a job that ignores cancellation
past the configured grace period can be terminated safely without leaving job
state ambiguous. Tests can run in-process with ``supervised=False``.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.utils import utcnow
from app.models.experiment import EvaluationRun
from app.models.training import TrainingJob
from app.models.worker import Worker
from app.services import event_service
from app.worker.evaluation_worker import (
    claim_evaluation,
    process_claimed_evaluation,
)
from app.worker.events import WorkerEventManager
from app.worker.policy import WorkerPolicyManager
from app.worker.scheduler import WorkerScheduler
from app.worker.training_worker import (
    _fail_job,
    _finalize_cancelled,
    claim_job,
    process_claimed_job,
)

logger = logging.getLogger("genesis.worker.executor")


def _factory_for_bind(bind=None):
    if bind is None:
        from app.db.session import SessionLocal

        return SessionLocal
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


def _child_training_entry(
    database_url: str,
    artifact_root: str,
    job_id: str,
    worker_id: str,
    fence: int,
) -> None:  # pragma: no cover - exercised only in supervised daemon runs
    os.environ["GENESIS_DATABASE_URL"] = database_url
    os.environ["GENESIS_ARTIFACT_ROOT"] = artifact_root
    try:
        from app.core.config import get_settings as child_settings

        child_settings.cache_clear()
    except Exception:
        pass
    from app.db.session import SessionLocal
    from app.worker.training_worker import process_claimed_job

    db = SessionLocal()
    try:
        job = db.get(TrainingJob, job_id)
        if job is not None:
            process_claimed_job(db, job, worker_id=worker_id, fence=fence)
    finally:
        db.close()


class WorkerExecutor:
    def __init__(
        self,
        *,
        worker_id: str,
        owner_id: str | None = None,
        session_factory=None,
        supervised: bool = False,
        poll_seconds: float | None = None,
    ) -> None:
        self.worker_id = worker_id
        self.owner_id = owner_id
        self.session_factory = session_factory or _factory_for_bind(None)
        self.supervised = supervised
        self.poll_seconds = poll_seconds or get_settings().worker_poll_seconds
        self.stop_requested = False
        self.schedule_enabled = True

    def _worker_row(self, db: Session) -> Worker | None:
        return db.scalar(
            select(Worker).where(Worker.id == self.worker_id)
        )

    def can_accept_new_jobs(self, db: Session) -> tuple[bool, str]:
        worker = self._worker_row(db)
        if worker is None:
            # Legacy unregistered local executors keep working for compatibility.
            return True, "unregistered"
        if worker.status == "revoked":
            return False, "revoked"
        if not worker.enabled or worker.status == "disabled":
            return False, "disabled"
        if worker.maintenance_mode or worker.status == "draining":
            return False, "draining"
        return True, "ready"

    def run_once(self, *, job_id: str | None = None) -> str | None:
        """Process one assigned training or evaluation job for this worker."""

        db = self.session_factory()
        try:
            allowed, _reason = self.can_accept_new_jobs(db)
            if not allowed:
                return None
            worker = self._worker_row(db)
            owner_id = self.owner_id or (worker.owner_id if worker is not None else None)
            if owner_id and self.schedule_enabled:
                scheduler = WorkerScheduler()
                try:
                    scheduler.assign_queued_jobs(db, owner_id=owner_id)
                except Exception:
                    db.rollback()
                    logger.exception("scheduler_pass_failed")
            # Training jobs assigned to this worker first.
            claimed = claim_job(
                db, job_id, worker_id=self.worker_id, require_assignment=worker is not None
            )
            if claimed is not None:
                return self._execute_training(db, claimed)
            if job_id is None:
                # Then independent evaluation runs (owner-scoped when registered).
                eval_run = claim_evaluation(
                    db,
                    None,
                    worker_id=self.worker_id,
                    owner_id=owner_id if worker is not None else None,
                )
                if eval_run is not None:
                    self._execute_evaluation(db, eval_run)
                    return eval_run.id
            return None
        finally:
            db.close()

    # ------------------------------------------------------------------
    def _execute_training(self, db: Session, claimed: TrainingJob) -> str:
        job_id = claimed.id
        fence = int(claimed.lease_fence or 0)
        job = db.get(TrainingJob, job_id)
        if job is None:
            return "missing"
        if not self.supervised:
            outcome = process_claimed_job(
                db, job, worker_id=self.worker_id, fence=fence
            )
            self._clear_worker_current_job(db)
            return outcome
        return self._supervise_training(db, job, fence)

    def _supervise_training(self, db: Session, job: TrainingJob, fence: int) -> str:
        settings = get_settings()
        job_id = job.id
        started_at = utcnow()
        try:
            config = dict(job.training_config or {})
            requested = int(config.get("max_runtime_minutes") or settings.worker_max_job_duration_minutes)
        except Exception:
            requested = settings.worker_max_job_duration_minutes
        limit_minutes = WorkerPolicyManager().effective_runtime_limit_minutes(requested)
        hard_deadline = started_at.timestamp() + limit_minutes * 60.0
        grace_deadline: float | None = None
        bind = db.get_bind()
        database_url = str(getattr(getattr(bind, "engine", None), "url", "") or get_settings().database_url)
        context = multiprocessing.get_context("spawn")
        process = context.Process(
            target=_child_training_entry,
            args=(
                database_url,
                get_settings().artifact_root,
                job_id,
                self.worker_id,
                fence,
            ),
            daemon=False,
        )
        process.start()
        try:
            while process.is_alive():
                process.join(timeout=0.5)
                db.rollback()
                db.expire_all()
                fresh = db.get(TrainingJob, job_id)
                if fresh is None:
                    break
                now_ts = time.time()
                if fresh.status in ("cancelling", "cancelled") or fresh.cancel_requested:
                    if grace_deadline is None:
                        grace_deadline = now_ts + settings.worker_grace_seconds
                    if now_ts >= grace_deadline:
                        process.terminate()
                        process.join(timeout=5)
                        if process.is_alive():
                            process.kill()
                            process.join(timeout=5)
                        outcome = _finalize_cancelled(
                            db, job_id, self.worker_id, fence=fence
                        )
                        db.rollback()
                        terminated = db.get(TrainingJob, job_id)
                        if terminated is not None:
                            terminated.error_details = {
                                "termination": "worker_process_terminated_after_grace",
                                "grace_seconds": settings.worker_grace_seconds,
                            }
                            event_service.record(
                                db,
                                owner_id=terminated.owner_id,
                                project_id=terminated.project_id,
                                training_job_id=terminated.id,
                                job_id=terminated.job_id,
                                worker_id=self.worker_id,
                                event_type="job.grace_terminated",
                                summary=(
                                    f"Worker process for training job {terminated.id} was terminated "
                                    "after the cancellation grace period expired."
                                ),
                                details={
                                    "grace_seconds": settings.worker_grace_seconds,
                                    "reason": "grace_period_expired",
                                },
                            )
                            db.commit()
                        return outcome
                if now_ts >= hard_deadline + settings.worker_grace_seconds:
                    process.terminate()
                    process.join(timeout=5)
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=5)
                    outcome = _fail_job(
                        db,
                        job_id,
                        self.worker_id,
                        "worker_runtime_limit_enforced",
                        (
                            f"Training exceeded the {limit_minutes}-minute runtime limit and "
                            "the worker process was terminated after the grace period."
                        ),
                        {"limit_minutes": limit_minutes, "grace_seconds": settings.worker_grace_seconds},
                        fence=fence,
                    )
                    return outcome
            process.join()
            db.rollback()
            db.expire_all()
            fresh = db.get(TrainingJob, job_id)
            if fresh is not None and fresh.status in ("preparing", "running", "validating"):
                # Child exited without finalizing: record failure instead of
                # silently leaving the job active.
                outcome = _fail_job(
                    db,
                    job_id,
                    self.worker_id,
                    "worker_process_exited",
                    "The training worker process exited before finalizing the job.",
                    {"exit_code": process.exitcode},
                    fence=fence,
                )
                return outcome
            if fresh is not None:
                if fresh.status in ("preparing", "running", "validating"):
                    return "lease_lost"
                return fresh.status
            return "missing"
        finally:
            self._clear_worker_current_job(db)

    def _execute_evaluation(self, db: Session, run: EvaluationRun) -> str:
        outcome = process_claimed_evaluation(
            db, run, worker_id=self.worker_id, fence=int(run.lease_fence or 0)
        )
        self._clear_worker_current_job(db)
        return outcome

    def _clear_worker_current_job(self, db: Session) -> None:
        try:
            db.rollback()
            worker = self._worker_row(db)
            if worker is not None and worker.current_job_id is not None:
                worker.current_job_id = None
                worker.current_task_kind = None
                db.commit()
        except Exception:
            db.rollback()

    def run_forever(self, heartbeat: Any = None) -> None:
        while not self.stop_requested:
            processed: str | None = None
            try:
                processed = self.run_once()
                if processed is None and heartbeat is not None and heartbeat.last_error:
                    logger.warning("worker_heartbeat_error error=%s", heartbeat.last_error)
            except Exception:
                logger.exception("worker_iteration_failed worker_id=%s", self.worker_id)
                if heartbeat is None:
                    raise
            if processed is None:
                time.sleep(max(0.1, self.poll_seconds))

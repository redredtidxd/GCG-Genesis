"""Durable M5 checkpoint handler bound to a training worker session factory."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.checkpointing.manager import CheckpointJobContext, CheckpointManager
from app.engine.training.checkpoint import TrainingState
from app.engine.training.errors import (
    TrainingCancelled,
    TrainingEngineError,
    TrainingLeaseLost,
)
from app.models.training import TrainingJob


class TrainingCheckpointHandler:
    """M5 durable handler implementing the M4 CheckpointHandler protocol."""

    durable = True

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        owner_id: str,
        training_job_id: str,
        worker_id: str,
        job_context: CheckpointJobContext,
        fence: int | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.owner_id = owner_id
        self.training_job_id = training_job_id
        self.worker_id = worker_id
        self.job_context = job_context
        self.fence = fence
        self.saved_count = 0
        self.last_checkpoint_id: str | None = None
        self.last_saved_step: int | None = None
        self.last_saved_type: str | None = None

    def save(
        self,
        state: TrainingState,
        *,
        step: int,
        epoch: int,
        reason: str,
    ) -> None:
        if not isinstance(state, TrainingState):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Durable checkpoint handler needs a TrainingState."
            )
        metadata = state.metadata if isinstance(state.metadata, dict) else {}
        trigger = str(metadata.get("trigger") or reason)
        checkpoint_type = str(metadata.get("checkpoint_type") or "full")
        if int(state.step) != int(step) or int(state.epoch) != int(epoch):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint step or epoch does not match its state."
            )
        db = self.session_factory()
        try:
            row = db.execute(
                select(
                    TrainingJob.owner_id,
                    TrainingJob.lease_owner,
                    TrainingJob.status,
                    TrainingJob.cancel_requested,
                    TrainingJob.lease_fence,
                    TrainingJob.project_id,
                    TrainingJob.job_id,
                ).where(
                    TrainingJob.id == self.training_job_id,
                    TrainingJob.owner_id == self.owner_id,
                )
            ).first()
            if row is None:
                raise TrainingEngineError(
                    "checkpoint_job_missing", "The training job for this checkpoint no longer exists."
                )
            owner_id, lease_owner, status, cancel_requested, lease_fence, project_id, mirror_job_id = row
            if lease_owner != self.worker_id or status not in (
                "preparing",
                "running",
                "validating",
            ):
                raise TrainingLeaseLost("The training worker lease was lost before checkpoint save.")
            if self.fence is not None and int(lease_fence or 0) != int(self.fence):
                raise TrainingLeaseLost("The training worker lease fence is stale before checkpoint save.")
            if cancel_requested or status == "cancelling":
                raise TrainingCancelled("Cancellation requested before checkpoint save.")
            db.rollback()
            manager = CheckpointManager()
            saved = manager.save_checkpoint(
                db,
                context=self.job_context,
                state=state,
                trigger=trigger,
                checkpoint_type=checkpoint_type,
            )
            self.saved_count += 1
            self.last_checkpoint_id = saved.id
            self.last_saved_step = saved.step
            self.last_saved_type = saved.checkpoint_type
            # M6 event history: checkpoint saved at a safe optimizer boundary.
            from app.services import event_service

            event_service.record(
                db,
                owner_id=owner_id,
                project_id=project_id,
                training_job_id=self.training_job_id,
                job_id=mirror_job_id,
                worker_id=self.worker_id,
                event_type="checkpoint.saved",
                summary=(
                    f"Saved {saved.checkpoint_type} checkpoint {saved.id} at step {saved.step} "
                    f"({trigger})."
                ),
                details={
                    "checkpoint_id": saved.id,
                    "checkpoint_type": saved.checkpoint_type,
                    "trigger": saved.trigger,
                    "step": saved.step,
                    "epoch": saved.epoch,
                    "trigger_reason": reason,
                },
            )
            db.commit()
        finally:
            db.close()

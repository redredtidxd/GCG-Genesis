"""Configurable checkpoint retention that protects resumable state."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.utils import utcnow
from app.models.checkpoint import Checkpoint
from app.models.training import TRAINING_ACTIVE_STATUSES, TrainingJob
from app.services import artifact_service, audit_service


def active_resume_checkpoint_ids(db: Session, owner_id: str) -> set[str]:
    """Checkpoint IDs referenced by owner-scoped training jobs still in use."""

    rows = db.execute(
        select(TrainingJob.resumed_from_checkpoint_id).where(
            TrainingJob.owner_id == owner_id,
            TrainingJob.resumed_from_checkpoint_id.is_not(None),
            TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
        )
    ).all()
    return {row[0] for row in rows if row[0]}


class RetentionManager:
    """Apply keep-latest, keep-best, pin, in-use, and resumable protections."""

    def __init__(
        self,
        *,
        keep_latest: int | None = None,
        keep_best: int | None = None,
        keep_manual: bool | None = None,
    ) -> None:
        settings = get_settings()
        self.keep_latest = settings.checkpoint_keep_latest if keep_latest is None else keep_latest
        self.keep_best = settings.checkpoint_keep_best if keep_best is None else keep_best
        self.keep_manual = settings.checkpoint_keep_manual if keep_manual is None else keep_manual

    def protected_ids(
        self,
        checkpoints: list[Checkpoint],
        *,
        in_use_ids: set[str],
    ) -> set[str]:
        protected: set[str] = set()
        for cp in checkpoints:
            if cp.pinned or cp.id in in_use_ids:
                protected.add(cp.id)
            if self.keep_manual and cp.trigger == "manual":
                protected.add(cp.id)

        ordered = sorted(
            checkpoints,
            key=lambda item: (item.step, item.created_at),
            reverse=True,
        )
        for checkpoint_type in ("full", "weights_only"):
            same_type = [item for item in ordered if item.checkpoint_type == checkpoint_type]
            protected.update(item.id for item in same_type[: max(0, self.keep_latest)])

        if self.keep_best > 0:
            best = sorted(
                (
                    item
                    for item in checkpoints
                    if item.checkpoint_type == "full" and item.validation_loss is not None
                ),
                key=lambda item: (item.validation_loss, -item.step),
            )
            protected.update(item.id for item in best[: self.keep_best])

        # Never auto-delete the only valid resumable checkpoint. Prefer a
        # verified full checkpoint; otherwise protect the newest non-failed one.
        full_resumable = [
            item
            for item in ordered
            if item.checkpoint_type == "full" and item.resumable
        ]
        verified = [item for item in full_resumable if item.verification_status == "verified"]
        if not any(item.id in protected for item in verified):
            if verified:
                protected.add(verified[0].id)
            else:
                viable = [item for item in full_resumable if item.verification_status != "failed"]
                if viable:
                    protected.add(viable[0].id)
                elif full_resumable:
                    protected.add(full_resumable[0].id)
        return protected

    def enforce(
        self,
        db: Session,
        owner_id: str,
        training_job_id: str,
    ) -> list[str]:
        checkpoints = list(
            db.scalars(
                select(Checkpoint)
                .where(
                    Checkpoint.owner_id == owner_id,
                    Checkpoint.training_job_id == training_job_id,
                )
                .order_by(Checkpoint.step.asc(), Checkpoint.created_at.asc())
            )
        )
        if not checkpoints:
            return []
        in_use = active_resume_checkpoint_ids(db, owner_id)
        protected = self.protected_ids(checkpoints, in_use_ids=in_use)
        deleted: list[Checkpoint] = []
        artifact_ids: list[str] = []
        for cp in checkpoints:
            if cp.id in protected:
                continue
            deleted.append(cp)
            artifact_ids.append(cp.artifact_id)
        if not deleted:
            return []
        for cp in deleted:
            db.delete(cp)
        deleted_ids = [cp.id for cp in deleted]
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=owner_id,
            action="checkpoint.retention_deleted",
            resource_type="training_job",
            resource_id=training_job_id,
            summary=(
                f"Retention removed {len(deleted)} checkpoint(s) from training job "
                f"{training_job_id} while preserving pinned, in-use, latest, best, and "
                "resumable checkpoints."
            ),
            details={
                "training_job_id": training_job_id,
                "deleted_checkpoint_ids": deleted_ids,
                "keep_latest": self.keep_latest,
                "keep_best": self.keep_best,
                "keep_manual": self.keep_manual,
                "in_use_protected": sorted(in_use),
            },
        )
        db.commit()
        artifact_service.cleanup_unreferenced(db, owner_id, artifact_ids)
        return deleted_ids

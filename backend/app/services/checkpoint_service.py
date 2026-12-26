"""Owner-scoped Checkpoint Manager API service (no torch imports)."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, field_error
from app.core.utils import utcnow
from app.engine.checkpointing.retention import active_resume_checkpoint_ids
from app.engine.checkpointing.resume import ResumeManager
from app.engine.training.errors import TrainingEngineError
from app.models.checkpoint import Checkpoint
from app.models.model import RegisteredModel
from app.models.training import TRAINING_ACTIVE_STATUSES, TrainingJob
from app.schemas.checkpoint import (
    CheckpointDetailResponse,
    CheckpointListResponse,
    CheckpointPinRequest,
    CheckpointResumeRequest,
    CheckpointResponse,
    CheckpointStorageResponse,
    ManualCheckpointRequest,
    ManualCheckpointRequestResponse,
)
from app.schemas.training import TrainingJobResponse
from app.services import audit_service, training_service

MAX_PAGE_SIZE = 100
CHECKPOINT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,63}$")


def _not_found() -> AppError:
    return AppError(status_code=404, code="checkpoint_not_found", message="Checkpoint not found.")


def _translate(exc: TrainingEngineError) -> AppError:
    status = 409
    if exc.code.endswith("_not_found") or exc.code in (
        "checkpoint_source_missing",
        "checkpoint_target_model_missing",
        "checkpoint_artifact_missing",
    ):
        status = 404
    elif exc.code in ("checkpoint_resume_incompatible", "checkpoint_integrity_failed"):
        status = 409
    return AppError(status_code=status, code=exc.code, message=exc.message)


def _require_checkpoint(
    db: Session, owner_id: str, checkpoint_id: str
) -> tuple[Checkpoint, TrainingJob]:
    if not isinstance(checkpoint_id, str) or not CHECKPOINT_ID_PATTERN.fullmatch(checkpoint_id):
        raise _not_found()
    row = db.execute(
        select(Checkpoint, TrainingJob)
        .join(TrainingJob, TrainingJob.id == Checkpoint.training_job_id)
        .join(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
        .where(
            Checkpoint.id == checkpoint_id,
            Checkpoint.owner_id == owner_id,
            TrainingJob.owner_id == owner_id,
            TrainingJob.project_id == Checkpoint.project_id,
            TrainingJob.model_id == Checkpoint.model_id,
            TrainingJob.model_version_id == Checkpoint.model_version_id,
            RegisteredModel.owner_id == owner_id,
        )
    ).first()
    if row is None:
        raise _not_found()
    return row[0], row[1]


def _response(
    db: Session,
    owner_id: str,
    checkpoint: Checkpoint,
    *,
    include_manifest: bool = False,
) -> CheckpointResponse | CheckpointDetailResponse:
    resume_manager = ResumeManager()
    try:
        full_assessment = resume_manager.assess(
            db, owner_id, checkpoint, mode="full", include_verification=True
        )
        weights_assessment = resume_manager.assess(
            db, owner_id, checkpoint, mode="weights_only", include_verification=True
        )
    except TrainingEngineError as exc:
        raise _translate(exc) from None
    blockers = list(full_assessment["blockers"])
    can_resume = not blockers
    can_load_weights = not weights_assessment["blockers"]
    warnings = list(full_assessment["warnings"])
    if not can_resume or checkpoint.checkpoint_type == "weights_only":
        for item in weights_assessment["warnings"]:
            if item not in warnings:
                warnings.append(item)
    if not can_load_weights:
        for item in weights_assessment["blockers"]:
            text = f"Weights-only alternative unavailable: {item}"
            if text not in warnings:
                warnings.append(text)
    in_use = checkpoint.id in active_resume_checkpoint_ids(db, owner_id)
    payload: dict[str, Any] = {
        "id": checkpoint.id,
        "project_id": checkpoint.project_id,
        "training_job_id": checkpoint.training_job_id,
        "model_id": checkpoint.model_id,
        "model_version_id": checkpoint.model_version_id,
        "checkpoint_type": checkpoint.checkpoint_type,
        "trigger": checkpoint.trigger,
        "is_latest": bool(checkpoint.is_latest),
        "is_best": bool(checkpoint.is_best),
        "pinned": bool(checkpoint.pinned),
        "pinned_at": checkpoint.pinned_at,
        "step": checkpoint.step,
        "epoch": checkpoint.epoch,
        "tokens_processed": checkpoint.tokens_processed,
        "train_loss": checkpoint.train_loss,
        "validation_loss": checkpoint.validation_loss,
        "best_validation_loss": checkpoint.best_validation_loss,
        "config_hash": checkpoint.config_hash,
        "strategy": checkpoint.strategy,
        "precision": checkpoint.precision,
        "device": checkpoint.device,
        "resumable": bool(checkpoint.resumable),
        "format_version": checkpoint.format_version,
        "contract_version": checkpoint.contract_version,
        "manifest_hash": checkpoint.manifest_hash,
        "artifact_sha256": checkpoint.artifact_sha256,
        "size_bytes": checkpoint.artifact_size_bytes,
        "weights_sha256": checkpoint.weights_sha256,
        "weights_size_bytes": checkpoint.weights_size_bytes,
        "state_sha256": checkpoint.state_sha256,
        "state_size_bytes": checkpoint.state_size_bytes,
        "verification_status": checkpoint.verification_status,
        "last_verified_at": checkpoint.last_verified_at,
        "verification_error": checkpoint.verification_error,
        "in_use": in_use,
        "can_resume": can_resume,
        "can_load_weights": can_load_weights,
        "resume_blockers": blockers,
        "compatibility_warnings": warnings,
        "created_at": checkpoint.created_at,
        "updated_at": checkpoint.updated_at,
    }
    if include_manifest:
        payload["manifest"] = dict(checkpoint.manifest or {})
        return CheckpointDetailResponse(**payload)
    return CheckpointResponse(**payload)


def list_checkpoints(
    db: Session,
    owner_id: str,
    *,
    training_job_id: str | None = None,
    project_id: str | None = None,
    model_id: str | None = None,
    checkpoint_type: str | None = None,
    pinned: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> CheckpointListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    base_conditions = [Checkpoint.owner_id == owner_id]
    if training_job_id:
        base_conditions.append(Checkpoint.training_job_id == training_job_id)
    if project_id:
        base_conditions.append(Checkpoint.project_id == project_id)
    if model_id:
        base_conditions.append(Checkpoint.model_id == model_id)
    if checkpoint_type:
        base_conditions.append(Checkpoint.checkpoint_type == checkpoint_type)
    if pinned is not None:
        base_conditions.append(Checkpoint.pinned.is_(pinned))
    total = int(
        db.scalar(
            select(func.count(Checkpoint.id)).where(*base_conditions)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(Checkpoint)
            .where(*base_conditions)
            .order_by(Checkpoint.created_at.desc(), Checkpoint.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return CheckpointListResponse(
        items=[_response(db, owner_id, cp) for cp in rows],  # type: ignore[arg-type]
        total=total,
        limit=limit,
        offset=offset,
    )


def get_checkpoint(
    db: Session, owner_id: str, checkpoint_id: str
) -> CheckpointDetailResponse:
    checkpoint, _job = _require_checkpoint(db, owner_id, checkpoint_id)
    return _response(db, owner_id, checkpoint, include_manifest=True)  # type: ignore[return-value]


def storage_usage(db: Session, owner_id: str) -> CheckpointStorageResponse:
    checkpoints = list(
        db.scalars(select(Checkpoint).where(Checkpoint.owner_id == owner_id))
    )
    by_type: dict[str, dict[str, int]] = {
        "full": {"count": 0, "bytes": 0},
        "weights_only": {"count": 0, "bytes": 0},
    }
    for cp in checkpoints:
        bucket = by_type.setdefault(cp.checkpoint_type, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        bucket["bytes"] += int(cp.artifact_size_bytes)
    active_references = int(
        db.scalar(
            select(func.count(func.distinct(TrainingJob.resumed_from_checkpoint_id))).where(
                TrainingJob.owner_id == owner_id,
                TrainingJob.resumed_from_checkpoint_id.is_not(None),
                TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
            )
        )
        or 0
    )
    used = sum(int(cp.artifact_size_bytes) for cp in checkpoints)
    limit_bytes = get_settings().checkpoint_storage_limit_bytes
    return CheckpointStorageResponse(
        used_bytes=used,
        checkpoint_count=len(checkpoints),
        pinned_count=sum(1 for cp in checkpoints if cp.pinned),
        resumable_count=sum(1 for cp in checkpoints if cp.resumable),
        latest_count=sum(1 for cp in checkpoints if cp.is_latest),
        failed_verification_count=sum(
            1 for cp in checkpoints if cp.verification_status == "failed"
        ),
        by_type=by_type,
        limit_bytes=limit_bytes,
        remaining_bytes=max(0, limit_bytes - used),
        over_limit=used > limit_bytes,
        active_resume_references=active_references,
    )


def request_manual_checkpoint(
    db: Session,
    owner_id: str,
    actor_id: str,
    job_id: str,
    payload: ManualCheckpointRequest,
) -> ManualCheckpointRequestResponse:
    job = db.scalar(
        select(TrainingJob)
        .join(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
        .where(
            TrainingJob.id == job_id,
            TrainingJob.owner_id == owner_id,
            RegisteredModel.owner_id == owner_id,
        )
    )
    if job is None:
        raise AppError(status_code=404, code="training_job_not_found", message="Training job not found.")
    if (
        job.status not in ("preparing", "running", "validating")
        or job.cancel_requested
        or job.status == "cancelling"
    ):
        raise AppError(
            status_code=409,
            code="training_not_running",
            message=(
                "Manual checkpoints can only be requested while a training job is preparing, "
                "running, or validating at a safe optimizer-step boundary."
            ),
        )
    now = utcnow()
    job.checkpoint_requested = True
    job.checkpoint_request_type = payload.checkpoint_type
    job.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="checkpoint.requested",
        resource_type="training_job",
        resource_id=job.id,
        summary=(
            f"Requested a manual {payload.checkpoint_type} checkpoint for training job {job.id} "
            f"at the next safe optimizer-step boundary (current step {job.current_step})."
        ),
        details={
            "training_job_id": job.id,
            "checkpoint_type": payload.checkpoint_type,
            "step": job.current_step,
            "epoch": job.current_epoch,
        },
    )
    db.commit()
    return ManualCheckpointRequestResponse(
        training_job_id=job.id,
        requested=True,
        checkpoint_type=payload.checkpoint_type,
        message=(
            "The worker will save the requested checkpoint at the next safe optimizer-step boundary "
            "and clear this request after the checkpoint is durable."
        ),
    )


def verify_checkpoint(db: Session, owner_id: str, checkpoint_id: str) -> CheckpointResponse:
    checkpoint, _job = _require_checkpoint(db, owner_id, checkpoint_id)
    try:
        ResumeManager().verify_integrity(db, owner_id, checkpoint)
    except TrainingEngineError as exc:
        raise _translate(exc) from None
    db.refresh(checkpoint)
    return _response(db, owner_id, checkpoint)  # type: ignore[return-value]


def pin_checkpoint(
    db: Session,
    owner_id: str,
    actor_id: str,
    checkpoint_id: str,
    payload: CheckpointPinRequest,
) -> CheckpointResponse:
    checkpoint, _job = _require_checkpoint(db, owner_id, checkpoint_id)
    try:
        from app.engine.checkpointing.manager import CheckpointManager

        saved = CheckpointManager().set_pinned(
            db, checkpoint, pinned=payload.pinned, actor_id=actor_id
        )
    except TrainingEngineError as exc:
        raise _translate(exc) from None
    return _response(db, owner_id, saved)  # type: ignore[return-value]


def delete_checkpoint(
    db: Session,
    owner_id: str,
    actor_id: str,
    checkpoint_id: str,
    *,
    confirm: bool,
) -> None:
    if not confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Deleting a checkpoint requires explicit confirmation.",
            fields=[field_error("confirm", "Set confirm=true to delete this checkpoint.")],
        )
    checkpoint, _job = _require_checkpoint(db, owner_id, checkpoint_id)
    try:
        from app.engine.checkpointing.manager import CheckpointManager

        CheckpointManager().delete_checkpoint(db, checkpoint, actor_id=actor_id)
    except TrainingEngineError as exc:
        raise _translate(exc) from None


def resume_checkpoint(
    db: Session,
    owner_id: str,
    actor_id: str,
    checkpoint_id: str,
    payload: CheckpointResumeRequest,
) -> TrainingJobResponse:
    checkpoint, _job = _require_checkpoint(db, owner_id, checkpoint_id)
    if checkpoint.verification_status != "verified":
        verify_checkpoint(db, owner_id, checkpoint_id)
        db.refresh(checkpoint)
        if checkpoint.verification_status != "verified":
            raise AppError(
                status_code=409,
                code="checkpoint_integrity_failed",
                message=(
                    "Checkpoint integrity verification failed: "
                    + (checkpoint.verification_error or "checksum or manifest validation failed")
                ),
            )
    try:
        new_job = ResumeManager().create_resumed_job(
            db, owner_id, actor_id, checkpoint, payload
        )
    except TrainingEngineError as exc:
        raise _translate(exc) from None
    return training_service.get_job(db, owner_id, new_job.id)

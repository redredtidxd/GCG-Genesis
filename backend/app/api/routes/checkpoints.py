from fastapi import APIRouter, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.checkpoint import (
    CheckpointDetailResponse,
    CheckpointListResponse,
    CheckpointPinRequest,
    CheckpointResumeRequest,
    CheckpointResponse,
    CheckpointStorageResponse,
    CheckpointType,
    ManualCheckpointRequest,
    ManualCheckpointRequestResponse,
)
from app.schemas.training import TrainingJobResponse
from app.services import checkpoint_service

router = APIRouter(prefix="/training", tags=["Checkpoint Manager"])


@router.get(
    "/checkpoints/storage",
    response_model=CheckpointStorageResponse,
    summary="Inspect owner-scoped checkpoint storage usage",
)
def get_checkpoint_storage(auth: CurrentAuth, db: DbSession) -> CheckpointStorageResponse:
    return checkpoint_service.storage_usage(db, auth.user.id)


@router.get(
    "/checkpoints",
    response_model=CheckpointListResponse,
    summary="List owner-scoped durable checkpoints",
)
def list_checkpoints(
    auth: CurrentAuth,
    db: DbSession,
    training_job_id: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=64),
    model_id: str | None = Query(default=None, max_length=64),
    checkpoint_type: CheckpointType | None = Query(default=None),
    pinned: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> CheckpointListResponse:
    return checkpoint_service.list_checkpoints(
        db,
        auth.user.id,
        training_job_id=training_job_id,
        project_id=project_id,
        model_id=model_id,
        checkpoint_type=checkpoint_type,
        pinned=pinned,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/checkpoints/{checkpoint_id}",
    response_model=CheckpointDetailResponse,
    summary="Read checkpoint details, integrity status, and compatibility",
)
def get_checkpoint(
    checkpoint_id: str, auth: CurrentAuth, db: DbSession
) -> CheckpointDetailResponse:
    return checkpoint_service.get_checkpoint(db, auth.user.id, checkpoint_id)


@router.post(
    "/checkpoints/{checkpoint_id}/verify",
    response_model=CheckpointResponse,
    summary="Verify checkpoint checksums, manifest, and required files",
)
def verify_checkpoint(
    checkpoint_id: str, auth: CsrfAuth, db: DbSession
) -> CheckpointResponse:
    return checkpoint_service.verify_checkpoint(db, auth.user.id, checkpoint_id)


@router.post(
    "/checkpoints/{checkpoint_id}/pin",
    response_model=CheckpointResponse,
    summary="Pin or unpin a checkpoint so retention never removes it",
)
def pin_checkpoint(
    checkpoint_id: str,
    payload: CheckpointPinRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> CheckpointResponse:
    return checkpoint_service.pin_checkpoint(
        db, auth.user.id, auth.user.id, checkpoint_id, payload
    )


@router.delete(
    "/checkpoints/{checkpoint_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a checkpoint with explicit confirmation",
)
def delete_checkpoint(
    checkpoint_id: str,
    auth: CsrfAuth,
    db: DbSession,
    confirm: bool = Query(default=False),
) -> None:
    checkpoint_service.delete_checkpoint(
        db, auth.user.id, auth.user.id, checkpoint_id, confirm=confirm
    )


@router.post(
    "/checkpoints/{checkpoint_id}/resume",
    response_model=TrainingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create a queued training job from a verified checkpoint",
)
def resume_checkpoint(
    checkpoint_id: str,
    payload: CheckpointResumeRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> TrainingJobResponse:
    return checkpoint_service.resume_checkpoint(
        db, auth.user.id, auth.user.id, checkpoint_id, payload
    )


@router.post(
    "/jobs/{job_id}/checkpoints",
    response_model=ManualCheckpointRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a manual checkpoint at the next safe training boundary",
)
def request_manual_checkpoint(
    job_id: str,
    payload: ManualCheckpointRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> ManualCheckpointRequestResponse:
    return checkpoint_service.request_manual_checkpoint(
        db, auth.user.id, auth.user.id, job_id, payload
    )

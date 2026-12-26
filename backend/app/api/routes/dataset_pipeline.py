from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.schemas.dataset_pipeline import (
    DatasetPipelineCreate,
    DatasetPipelineRunListResponse,
    DatasetPipelineRunResponse,
    PipelineSequenceListResponse,
)
from app.services import dataset_pipeline_service
from app.worker.pipeline_worker import execute_pipeline_run

router = APIRouter(prefix="/datasets", tags=["Dataset Manager"])


@router.get(
    "/{dataset_id}/versions/{version_id}/pipeline-runs",
    response_model=DatasetPipelineRunListResponse,
    summary="List dataset pipeline runs for a dataset version",
)
def list_pipeline_runs(
    dataset_id: str,
    version_id: str,
    auth: CurrentAuth,
    db: DbSession,
) -> DatasetPipelineRunListResponse:
    return dataset_pipeline_service.list_runs(db, auth.user.id, dataset_id, version_id)


@router.post(
    "/{dataset_id}/versions/{version_id}/pipeline-runs",
    response_model=DatasetPipelineRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a reproducible dataset pipeline run",
)
def create_pipeline_run(
    dataset_id: str,
    version_id: str,
    payload: DatasetPipelineCreate,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> DatasetPipelineRunResponse:
    response, run_id = dataset_pipeline_service.create_run(
        db, auth.user.id, auth.user.id, dataset_id, version_id, payload
    )
    if get_settings().pipeline_inline_execution:
        background.add_task(execute_pipeline_run, run_id, db.get_bind())
    return response


@router.get(
    "/{dataset_id}/versions/{version_id}/pipeline-runs/{run_id}",
    response_model=DatasetPipelineRunResponse,
    summary="Read a dataset pipeline run and its progress",
)
def get_pipeline_run(
    dataset_id: str,
    version_id: str,
    run_id: str,
    auth: CurrentAuth,
    db: DbSession,
) -> DatasetPipelineRunResponse:
    return dataset_pipeline_service.get_run(
        db, auth.user.id, dataset_id, version_id, run_id
    )


@router.post(
    "/{dataset_id}/versions/{version_id}/pipeline-runs/{run_id}/cancel",
    response_model=DatasetPipelineRunResponse,
    summary="Cancel a queued or running dataset pipeline run",
)
def cancel_pipeline_run(
    dataset_id: str,
    version_id: str,
    run_id: str,
    auth: CsrfAuth,
    db: DbSession,
) -> DatasetPipelineRunResponse:
    return dataset_pipeline_service.cancel_run(
        db, auth.user.id, auth.user.id, dataset_id, version_id, run_id
    )


@router.post(
    "/{dataset_id}/versions/{version_id}/pipeline-runs/{run_id}/resume",
    response_model=DatasetPipelineRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resume an interrupted or cancelled dataset pipeline run from its saved cursor",
)
def resume_pipeline_run(
    dataset_id: str,
    version_id: str,
    run_id: str,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> DatasetPipelineRunResponse:
    response, queued_run_id = dataset_pipeline_service.resume_run(
        db, auth.user.id, auth.user.id, dataset_id, version_id, run_id
    )
    if get_settings().pipeline_inline_execution:
        background.add_task(execute_pipeline_run, queued_run_id, db.get_bind())
    return response


@router.get(
    "/{dataset_id}/versions/{version_id}/pipeline-runs/{run_id}/sequences",
    response_model=PipelineSequenceListResponse,
    summary="Inspect prepared sequences from a completed pipeline artifact",
)
def inspect_pipeline_sequences(
    dataset_id: str,
    version_id: str,
    run_id: str,
    auth: CurrentAuth,
    db: DbSession,
    split: Literal["train", "validation", "test"] | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> PipelineSequenceListResponse:
    return dataset_pipeline_service.inspect_sequences(
        db,
        auth.user.id,
        dataset_id,
        version_id,
        run_id,
        split=split,
        limit=limit,
        offset=offset,
    )

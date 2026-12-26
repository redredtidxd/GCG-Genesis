from fastapi import APIRouter, Query

from app.api.deps import CurrentAuth, DbSession
from app.core.errors import AppError
from app.models.experiment import EvaluationRun
from app.models.training import TrainingJob
from app.schemas.event import JobEventListResponse
from app.services import event_service
from sqlalchemy import select

router = APIRouter(tags=["Events"])


def _require_training_job(db, owner_id: str, job_id: str) -> TrainingJob:
    job = db.scalar(
        select(TrainingJob).where(
            TrainingJob.id == job_id, TrainingJob.owner_id == owner_id
        )
    )
    if job is None:
        raise AppError(status_code=404, code="training_job_not_found", message="Training job not found.")
    return job


def _require_evaluation(db, owner_id: str, run_id: str) -> EvaluationRun:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id, EvaluationRun.owner_id == owner_id
        )
    )
    if run is None:
        raise AppError(
            status_code=404, code="evaluation_run_not_found", message="Evaluation run not found."
        )
    return run


@router.get(
    "/events",
    response_model=JobEventListResponse,
    summary="List owner-scoped job/worker events after a cursor",
)
def list_events(
    auth: CurrentAuth,
    db: DbSession,
    training_job_id: str | None = Query(default=None, max_length=64),
    evaluation_run_id: str | None = Query(default=None, max_length=64),
    worker_id: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=64),
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> JobEventListResponse:
    return event_service.list_events(
        db,
        auth.user.id,
        training_job_id=training_job_id,
        evaluation_run_id=evaluation_run_id,
        worker_id=worker_id,
        project_id=project_id,
        after_id=after_id,
        limit=limit,
    )


@router.get(
    "/training/jobs/{job_id}/events",
    response_model=JobEventListResponse,
    summary="List persistent events for one training job with cursor pagination",
)
def list_training_job_events(
    job_id: str,
    auth: CurrentAuth,
    db: DbSession,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> JobEventListResponse:
    job = _require_training_job(db, auth.user.id, job_id)
    return event_service.list_events(
        db,
        auth.user.id,
        training_job_id=job.id,
        after_id=after_id,
        limit=limit,
    )


@router.get(
    "/evaluations/{run_id}/events",
    response_model=JobEventListResponse,
    summary="List persistent events for one evaluation run with cursor pagination",
)
def list_evaluation_events(
    run_id: str,
    auth: CurrentAuth,
    db: DbSession,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> JobEventListResponse:
    run = _require_evaluation(db, auth.user.id, run_id)
    return event_service.list_events(
        db,
        auth.user.id,
        evaluation_run_id=run.id,
        after_id=after_id,
        limit=limit,
    )

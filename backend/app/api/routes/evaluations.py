from fastapi import APIRouter, BackgroundTasks, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.schemas.experiment import (
    EvaluationCompareResponse,
    EvaluationCreate,
    EvaluationListResponse,
    EvaluationResponse,
)
from app.services import evaluation_service

router = APIRouter(prefix="/evaluations", tags=["Evaluations"])


@router.get(
    "",
    response_model=EvaluationListResponse,
    summary="List owner-scoped evaluation runs",
)
def list_evaluations(
    auth: CurrentAuth,
    db: DbSession,
    experiment_id: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=64),
    checkpoint_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> EvaluationListResponse:
    return evaluation_service.list_evaluations(
        db,
        auth.user.id,
        experiment_id=experiment_id,
        project_id=project_id,
        checkpoint_id=checkpoint_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/compare",
    response_model=EvaluationCompareResponse,
    summary="Compare evaluation runs and metrics",
)
def compare_evaluations(
    auth: CurrentAuth,
    db: DbSession,
    experiment_id: str | None = Query(default=None, max_length=64),
) -> EvaluationCompareResponse:
    return evaluation_service.compare_evaluations(
        db, auth.user.id, experiment_id=experiment_id
    )


@router.post(
    "",
    response_model=EvaluationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue an independent evaluation job over real stored weights and data",
)
def create_evaluation(
    payload: EvaluationCreate,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> EvaluationResponse:
    response, run_id = evaluation_service.create_evaluation(
        db, auth.user.id, auth.user.id, payload
    )
    if get_settings().evaluation_inline_execution:
        from app.worker.evaluation_worker import execute_evaluation_job

        background.add_task(execute_evaluation_job, run_id, db.get_bind())
    return response


@router.get(
    "/{run_id}",
    response_model=EvaluationResponse,
    summary="Read evaluation status, metrics, and result metadata",
)
def get_evaluation(run_id: str, auth: CurrentAuth, db: DbSession) -> EvaluationResponse:
    return evaluation_service.get_evaluation(db, auth.user.id, run_id)


@router.post(
    "/{run_id}/cancel",
    response_model=EvaluationResponse,
    summary="Cancel a queued evaluation or request safe cancellation while running",
)
def cancel_evaluation(
    run_id: str, auth: CsrfAuth, db: DbSession
) -> EvaluationResponse:
    return evaluation_service.cancel_evaluation(
        db, auth.user.id, auth.user.id, run_id
    )

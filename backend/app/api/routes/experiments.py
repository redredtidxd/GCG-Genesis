from fastapi import APIRouter, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.experiment import (
    ExperimentAttachRun,
    ExperimentCompareResponse,
    ExperimentCreate,
    ExperimentDetailResponse,
    ExperimentListResponse,
    ExperimentResponse,
    ExperimentUpdate,
)
from app.services import experiment_service

router = APIRouter(prefix="/experiments", tags=["Experiments"])


@router.get(
    "",
    response_model=ExperimentListResponse,
    summary="List owner-scoped experiments",
)
def list_experiments(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ExperimentListResponse:
    return experiment_service.list_experiments(
        db, auth.user.id, limit=limit, offset=offset, project_id=project_id
    )


@router.post(
    "",
    response_model=ExperimentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an experiment that groups related training and evaluation runs",
)
def create_experiment(
    payload: ExperimentCreate, auth: CsrfAuth, db: DbSession
) -> ExperimentResponse:
    return experiment_service.create_experiment(db, auth.user.id, auth.user.id, payload)


@router.get(
    "/{experiment_id}",
    response_model=ExperimentDetailResponse,
    summary="Read experiment runs, configurations, metrics, checkpoints, and comparisons",
)
def get_experiment(
    experiment_id: str, auth: CurrentAuth, db: DbSession
) -> ExperimentDetailResponse:
    return experiment_service.get_experiment(db, auth.user.id, experiment_id)


@router.patch(
    "/{experiment_id}",
    response_model=ExperimentResponse,
    summary="Update or archive an experiment",
)
def update_experiment(
    experiment_id: str,
    payload: ExperimentUpdate,
    auth: CsrfAuth,
    db: DbSession,
) -> ExperimentResponse:
    return experiment_service.update_experiment(
        db, auth.user.id, auth.user.id, experiment_id, payload
    )


@router.post(
    "/{experiment_id}/runs",
    response_model=ExperimentDetailResponse,
    summary="Attach an existing training job to the experiment",
)
def attach_run(
    experiment_id: str,
    payload: ExperimentAttachRun,
    auth: CsrfAuth,
    db: DbSession,
) -> ExperimentDetailResponse:
    return experiment_service.attach_training_job(
        db, auth.user.id, auth.user.id, experiment_id, payload.training_job_id
    )


@router.get(
    "/{experiment_id}/compare",
    response_model=ExperimentCompareResponse,
    summary="Compare training runs and evaluations in an experiment",
)
def compare_experiment(
    experiment_id: str, auth: CurrentAuth, db: DbSession
) -> ExperimentCompareResponse:
    return experiment_service.compare_experiment(db, auth.user.id, experiment_id)


@router.delete(
    "/{experiment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an experiment with explicit confirmation; runs are kept",
)
def delete_experiment(
    experiment_id: str,
    auth: CsrfAuth,
    db: DbSession,
    confirm: bool = Query(default=False),
) -> None:
    experiment_service.delete_experiment(
        db, auth.user.id, auth.user.id, experiment_id, confirm=confirm
    )

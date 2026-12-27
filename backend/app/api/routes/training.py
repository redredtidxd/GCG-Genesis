from fastapi import APIRouter, BackgroundTasks, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.core.permissions import Permission, role_has_permission
from app.schemas.training import (
    TrainingCapabilitiesResponse,
    TrainingJobConfigResponse,
    TrainingJobCreate,
    TrainingJobErrorsResponse,
    TrainingJobListResponse,
    TrainingJobResponse,
    TrainingMetricsResponse,
    TrainingStatus,
)
from app.services import training_service

router = APIRouter(prefix="/training", tags=["Training Center"])


@router.get(
    "/capabilities",
    response_model=TrainingCapabilitiesResponse,
    summary="Describe training strategies, precision options, and detected hardware",
)
def training_capabilities(auth: CurrentAuth) -> TrainingCapabilitiesResponse:
    # Host hardware and runtime details are operator-only. Regular users get the
    # static strategy/precision catalog and see hardware from their own workers.
    return training_service.capabilities(
        include_hardware=role_has_permission(auth.user.role, Permission.SYSTEM_DIAGNOSTICS)
    )


@router.get(
    "/jobs",
    response_model=TrainingJobListResponse,
    summary="List owner-scoped training jobs",
)
def list_training_jobs(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    model_id: str | None = Query(default=None, max_length=64),
    status_filter: TrainingStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TrainingJobListResponse:
    return training_service.list_jobs(
        db,
        auth.user.id,
        project_id=project_id,
        model_id=model_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/jobs",
    response_model=TrainingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Validate references and queue a durable training job",
)
def create_training_job(
    payload: TrainingJobCreate, auth: CsrfAuth, db: DbSession
) -> TrainingJobResponse:
    response, _job_id = training_service.create_job(
        db, auth.user.id, auth.user.id, payload
    )
    return response


@router.get(
    "/jobs/{job_id}",
    response_model=TrainingJobResponse,
    summary="Read training job details, progress, and device assignment",
)
def get_training_job(job_id: str, auth: CurrentAuth, db: DbSession) -> TrainingJobResponse:
    return training_service.get_job(db, auth.user.id, job_id)


@router.get(
    "/jobs/{job_id}/config",
    response_model=TrainingJobConfigResponse,
    summary="Inspect the immutable training, model, dataset, and strategy snapshots",
)
def get_training_job_config(
    job_id: str, auth: CurrentAuth, db: DbSession
) -> TrainingJobConfigResponse:
    return training_service.get_config(db, auth.user.id, job_id)


@router.get(
    "/jobs/{job_id}/metrics",
    response_model=TrainingMetricsResponse,
    summary="Read real training and validation metric history",
)
def get_training_job_metrics(
    job_id: str,
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=1000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> TrainingMetricsResponse:
    return training_service.get_metrics(
        db, auth.user.id, job_id, limit=limit, offset=offset
    )


@router.get(
    "/jobs/{job_id}/errors",
    response_model=TrainingJobErrorsResponse,
    summary="Read training execution errors and diagnostics",
)
def get_training_job_errors(
    job_id: str, auth: CurrentAuth, db: DbSession
) -> TrainingJobErrorsResponse:
    return training_service.get_errors(db, auth.user.id, job_id)


@router.post(
    "/jobs/{job_id}/start",
    response_model=TrainingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start or dispatch a queued training job to a worker",
)
def start_training_job(
    job_id: str,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> TrainingJobResponse:
    response, queued_job_id = training_service.start_job(
        db, auth.user.id, auth.user.id, job_id
    )
    # Legacy M4 inline execution remains for workspaces with no registered
    # workers. Once at least one worker is registered, unassigned jobs stay
    # queued with an explicit scheduling reason instead of running in the API.
    from sqlalchemy import func, select

    from app.models.worker import Worker

    has_workers = bool(
        db.scalar(
            select(func.count(Worker.id)).where(Worker.owner_id == auth.user.id)
        )
        or 0
    )
    if (
        get_settings().training_inline_execution
        and response.assigned_worker_id is None
        and not has_workers
    ):
        # Lazy import keeps PyTorch and the engine out of ordinary API startup.
        from app.worker.training_worker import execute_training_job

        background.add_task(execute_training_job, queued_job_id, db.get_bind())
    return response


@router.post(
    "/jobs/{job_id}/recover",
    summary="Recover a stopped job from a verified full checkpoint into a new queued job",
)
def recover_training_job(
    job_id: str, auth: CsrfAuth, db: DbSession
) -> dict:
    from sqlalchemy import select

    from app.models.training import TrainingJob
    from app.worker.recovery import WorkerRecoveryManager

    job = db.scalar(
        select(TrainingJob).where(
            TrainingJob.id == job_id, TrainingJob.owner_id == auth.user.id
        )
    )
    if job is None:
        from app.core.errors import AppError

        raise AppError(
            status_code=404,
            code="training_job_not_found",
            message="Training job not found.",
        )
    result = WorkerRecoveryManager().recover_job(db, job, actor_id=auth.user.id)
    if result.get("recovered") and result.get("training_job_id"):
        from app.worker.scheduler import WorkerScheduler

        new_job = db.get(TrainingJob, result["training_job_id"])
        if new_job is not None:
            WorkerScheduler().try_assign_job(db, new_job, commit=True)
    return result


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=TrainingJobResponse,
    summary="Cancel a queued job or request safe cancellation of a running job",
)
def cancel_training_job(
    job_id: str, auth: CsrfAuth, db: DbSession
) -> TrainingJobResponse:
    return training_service.cancel_job(db, auth.user.id, auth.user.id, job_id)

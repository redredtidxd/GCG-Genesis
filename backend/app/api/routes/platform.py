from typing import Literal

from fastapi import APIRouter, Query

from app.api.deps import CurrentAuth, DbSession
from app.schemas.platform import (
    AuditListResponse,
    JobListResponse,
    JobResponse,
    ResourceSummaryResponse,
)
from app.services import audit_service, job_service, resource_service

router = APIRouter(tags=["Platform services"])


@router.get("/audit", response_model=AuditListResponse, summary="List audit events")
def list_audit_events(
    auth: CurrentAuth,
    db: DbSession,
    resource_type: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AuditListResponse:
    return audit_service.list_events(
        db,
        auth.user.id,
        limit=limit,
        offset=offset,
        resource_type=resource_type,
    )


@router.get(
    "/resources",
    response_model=ResourceSummaryResponse,
    summary="Read storage usage, limits, and resource counts",
)
def read_resources(auth: CurrentAuth, db: DbSession) -> ResourceSummaryResponse:
    return resource_service.resource_summary(db, auth.user.id)


@router.get("/jobs", response_model=JobListResponse, summary="List background job records")
def list_jobs(
    auth: CurrentAuth,
    db: DbSession,
    kind: str | None = Query(default=None, max_length=40),
    state: Literal[
        "queued",
        "preparing",
        "running",
        "validating",
        "cancelling",
        "interrupted",
        "completed",
        "failed",
        "cancelled",
    ]
    | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> JobListResponse:
    return job_service.list_jobs(
        db, auth.user.id, state=state, kind=kind, limit=limit, offset=offset
    )


@router.get("/jobs/{job_id}", response_model=JobResponse, summary="Read one job record")
def get_job(job_id: str, auth: CurrentAuth, db: DbSession) -> JobResponse:
    job, project_name = job_service.get_job(db, auth.user.id, job_id)
    return JobResponse(
        id=job.id,
        project_id=job.project_id,
        project_name=project_name,
        kind=job.kind,
        title=job.title,
        state=job.state,
        params=job.params,
        result=job.result,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.utils import utcnow
from app.models.job import Job
from app.models.project import Project
from app.schemas.platform import JobListResponse, JobResponse

MAX_PAGE_SIZE = 100


def start_inline_job(
    db: Session,
    *,
    owner_id: str,
    project_id: str,
    kind: str,
    title: str,
    params: dict | None = None,
) -> Job:
    """Record a job that runs inside the current request (Phase 2 dataset imports)."""

    now = utcnow()
    job = Job(
        owner_id=owner_id,
        project_id=project_id,
        kind=kind,
        title=title[:160],
        state="running",
        params=params,
        created_at=now,
        started_at=now,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def complete_job(db: Session, job_id: str, result: dict) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    job.state = "completed"
    job.result = result
    job.finished_at = utcnow()
    db.commit()


def fail_job(db: Session, job_id: str, code: str, message: str) -> None:
    """Roll back the failed work, then persist the real failure state."""

    db.rollback()
    job = db.get(Job, job_id)
    if job is None:
        return
    job.state = "failed"
    job.error_code = code[:64]
    job.error_message = message[:300]
    job.finished_at = utcnow()
    db.commit()


def get_job(db: Session, owner_id: str, job_id: str) -> tuple[Job, str]:
    row = db.execute(
        select(Job, Project.name)
        .join(Project, Project.id == Job.project_id)
        .where(Job.id == job_id, Job.owner_id == owner_id, Project.owner_id == owner_id)
    ).first()
    if row is None:
        raise AppError(status_code=404, code="job_not_found", message="Job not found.")
    return row[0], row[1]


def list_jobs(
    db: Session,
    owner_id: str,
    *,
    state: str | None = None,
    kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> JobListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [Job.owner_id == owner_id]
    if state:
        conditions.append(Job.state == state)
    if kind:
        conditions.append(Job.kind == kind)

    total = db.scalar(select(func.count(Job.id)).where(*conditions)) or 0
    rows = db.execute(
        select(Job, Project.name)
        .join(Project, Project.id == Job.project_id)
        .where(*conditions)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        JobResponse(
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
        for job, project_name in rows
    ]
    return JobListResponse(items=items, total=total, limit=limit, offset=offset)

"""Persistent, owner-scoped job event log with a monotonic cursor."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import utcnow
from app.models.job_event import JobEvent
from app.schemas.event import JobEventListResponse, JobEventResponse

MAX_PAGE_SIZE = 200


def record(
    db: Session,
    *,
    owner_id: str,
    event_type: str,
    summary: str,
    project_id: str | None = None,
    training_job_id: str | None = None,
    evaluation_run_id: str | None = None,
    job_id: str | None = None,
    worker_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> JobEvent:
    """Stage an event in the current transaction. The caller commits."""

    event = JobEvent(
        owner_id=owner_id,
        project_id=project_id,
        training_job_id=training_job_id,
        evaluation_run_id=evaluation_run_id,
        job_id=job_id,
        worker_id=worker_id,
        event_type=event_type[:48],
        summary=summary[:300],
        details=details,
        created_at=utcnow(),
    )
    db.add(event)
    return event


def _response(event: JobEvent) -> JobEventResponse:
    return JobEventResponse(
        id=event.id,
        project_id=event.project_id,
        training_job_id=event.training_job_id,
        evaluation_run_id=event.evaluation_run_id,
        job_id=event.job_id,
        worker_id=event.worker_id,
        event_type=event.event_type,
        summary=event.summary,
        details=dict(event.details) if event.details else None,
        created_at=event.created_at,
    )


def list_events(
    db: Session,
    owner_id: str,
    *,
    training_job_id: str | None = None,
    evaluation_run_id: str | None = None,
    worker_id: str | None = None,
    project_id: str | None = None,
    after_id: int = 0,
    limit: int = 100,
) -> JobEventListResponse:
    limit = max(1, min(int(limit), MAX_PAGE_SIZE))
    after_id = max(0, int(after_id))
    conditions = [JobEvent.owner_id == owner_id, JobEvent.id > after_id]
    if training_job_id:
        conditions.append(JobEvent.training_job_id == training_job_id)
    if evaluation_run_id:
        conditions.append(JobEvent.evaluation_run_id == evaluation_run_id)
    if worker_id:
        conditions.append(JobEvent.worker_id == worker_id)
    if project_id:
        conditions.append(JobEvent.project_id == project_id)
    rows = list(
        db.scalars(
            select(JobEvent)
            .where(*conditions)
            .order_by(JobEvent.id.asc())
            .limit(limit + 1)
        )
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = rows[-1].id if rows else after_id
    return JobEventListResponse(
        items=[_response(row) for row in rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )

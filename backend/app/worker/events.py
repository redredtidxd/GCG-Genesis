"""WorkerEventManager: persistent job events and worker event history."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.utils import new_id, utcnow
from app.models.worker import WorkerEvent
from app.schemas.worker import WorkerEventListResponse, WorkerEventResponse
from app.services import event_service


class WorkerEventManager:
    """Central emitter for worker/job events. All writes are owner-scoped."""

    @staticmethod
    def job_event(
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
    ) -> Any:
        return event_service.record(
            db,
            owner_id=owner_id,
            event_type=event_type,
            summary=summary,
            project_id=project_id,
            training_job_id=training_job_id,
            evaluation_run_id=evaluation_run_id,
            job_id=job_id,
            worker_id=worker_id,
            details=details,
        )

    @staticmethod
    def record_worker_event(
        db: Session,
        *,
        owner_id: str,
        worker_id: str | None,
        event_type: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> WorkerEvent:
        event = WorkerEvent(
            id=new_id(),
            owner_id=owner_id,
            worker_id=worker_id,
            event_type=event_type[:48],
            summary=summary[:300],
            details=details,
            created_at=utcnow(),
        )
        db.add(event)
        return event

    @staticmethod
    def list_worker_events(
        db: Session,
        owner_id: str,
        worker_id: str | None = None,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> WorkerEventListResponse:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        conditions = [WorkerEvent.owner_id == owner_id]
        if worker_id:
            conditions.append(WorkerEvent.worker_id == worker_id)
        total = int(db.scalar(select(func.count(WorkerEvent.id)).where(*conditions)) or 0)
        rows = list(
            db.scalars(
                select(WorkerEvent)
                .where(*conditions)
                .order_by(WorkerEvent.created_at.desc(), WorkerEvent.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return WorkerEventListResponse(
            items=[
                WorkerEventResponse(
                    id=row.id,
                    worker_id=row.worker_id,
                    event_type=row.event_type,
                    summary=row.summary,
                    details=dict(row.details) if row.details else None,
                    created_at=row.created_at,
                )
                for row in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

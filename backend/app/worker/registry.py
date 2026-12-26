"""WorkerRegistry: owner-scoped queries over registered workers and credentials."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.worker import Worker, WorkerToken


class WorkerRegistry:
    def get(self, db: Session, worker_id: str) -> Worker | None:
        return db.get(Worker, worker_id)

    def get_owned(self, db: Session, owner_id: str, worker_id: str) -> Worker | None:
        return db.scalar(
            select(Worker).where(Worker.id == worker_id, Worker.owner_id == owner_id)
        )

    def list_for_owner(self, db: Session, owner_id: str) -> list[Worker]:
        return list(
            db.scalars(
                select(Worker)
                .where(Worker.owner_id == owner_id)
                .order_by(Worker.name.asc(), Worker.id.asc())
            )
        )

    def list_tokens(self, db: Session, worker_id: str) -> list[WorkerToken]:
        return list(
            db.scalars(
                select(WorkerToken)
                .where(WorkerToken.worker_id == worker_id)
                .order_by(WorkerToken.created_at.desc())
            )
        )

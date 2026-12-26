from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class JobEvent(Base):
    """Append-only persistent job/worker execution event with a monotonic cursor."""

    __tablename__ = "job_events"
    __table_args__ = (
        Index("ix_job_events_owner_id", "owner_id", "id"),
        Index("ix_job_events_training_job_id", "training_job_id", "id"),
        Index("ix_job_events_evaluation_id", "evaluation_run_id", "id"),
        Index("ix_job_events_worker_id", "worker_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    training_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("training_jobs.id", ondelete="CASCADE"), nullable=True
    )
    evaluation_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

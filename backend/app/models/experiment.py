from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime

EXPERIMENT_STATUSES = ("active", "archived")
EVALUATION_STATUSES = (
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
    "interrupted",
)
EVALUATION_ACTIVE_STATUSES = ("queued", "running")


class Experiment(Base):
    """Group of related training and evaluation runs."""

    __tablename__ = "experiments"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="status_valid"),
        UniqueConstraint("owner_id", "project_id", "name", name="uq_experiments_owner_project_name"),
        Index("ix_experiments_owner_created", "owner_id", "created_at"),
        Index("ix_experiments_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class EvaluationRun(Base):
    """Independent evaluation job over a stored model/checkpoint and pipeline artifact."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled', 'interrupted')",
            name="status_valid",
        ),
        CheckConstraint("split IN ('train', 'validation', 'test', 'all')", name="split_valid"),
        Index("ix_evaluation_runs_owner_created", "owner_id", "created_at"),
        Index("ix_evaluation_runs_project", "project_id"),
        Index("ix_evaluation_runs_status", "status"),
        Index("ix_evaluation_runs_experiment", "experiment_id"),
        Index("ix_evaluation_runs_checkpoint", "checkpoint_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    experiment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("models.id", ondelete="CASCADE"), nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False
    )
    checkpoint_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("checkpoints.id", ondelete="SET NULL"), nullable=True
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    pipeline_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_pipeline_runs.id", ondelete="CASCADE"), nullable=False
    )
    tokenizer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tokenizers.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    split: Mapped[str] = mapped_column(String(16), nullable=False, default="validation")
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    checkpoint_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    error_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    dispatch_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    lease_fence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

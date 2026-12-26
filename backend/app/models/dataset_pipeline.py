from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime

PIPELINE_ACTIVE_STATUSES = ("queued", "running", "cancelling", "interrupted")
PIPELINE_ACTIVE_SQL = "status IN ('queued', 'running', 'cancelling', 'interrupted')"


class DatasetPipelineRun(Base):
    """Durable record for one streaming dataset-processing run.

    A run owns a job record, a short-lived lease while a worker executes it,
    persisted progress/cursor state, and at most one versioned output artifact.
    """

    __tablename__ = "dataset_pipeline_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'cancelling', 'interrupted', 'cancelled', 'completed', 'failed')",
            name="status_valid",
        ),
        UniqueConstraint("dataset_version_id", "run_number", name="uq_pipeline_runs_version_run"),
        Index("ix_pipeline_runs_owner_created", "owner_id", "created_at"),
        Index("ix_pipeline_runs_version_created", "dataset_version_id", "created_at"),
        Index("ix_pipeline_runs_status", "status"),
        Index(
            "uq_pipeline_runs_active_config",
            "dataset_version_id",
            "tokenizer_id",
            "config_hash",
            unique=True,
            sqlite_where=text(PIPELINE_ACTIVE_SQL),
            postgresql_where=text(PIPELINE_ACTIVE_SQL),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    tokenizer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tokenizers.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    run_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")

    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sequence_length: Mapped[int] = mapped_column(Integer, nullable=False)

    # Durable cursor and progress. cursor_position counts selected documents in
    # processing order; cursor_state holds packing state, sequence index, and data offset.
    cursor_position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    index_built: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cursor_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    selected_documents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_documents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_documents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    remaining_documents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_duplicate_documents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_batches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_batches: Mapped[int | None] = mapped_column(Integer, nullable=True)

    sequence_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    total_padded_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    split_stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=True
    )
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    artifact_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    artifact_format: Mapped[str | None] = mapped_column(String(40), nullable=True)
    artifact_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resumed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

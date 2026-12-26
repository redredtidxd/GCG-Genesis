from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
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

TRAINING_STATUSES = (
    "queued",
    "preparing",
    "running",
    "validating",
    "completed",
    "failed",
    "cancelling",
    "cancelled",
    "interrupted",
)
TRAINING_ACTIVE_STATUSES = (
    "queued",
    "preparing",
    "running",
    "validating",
    "cancelling",
)
TRAINING_ACTIVE_SQL = (
    "status IN ('queued', 'preparing', 'running', 'validating', 'cancelling')"
)


class TrainingJob(Base):
    """Durable M4 training job record with lease ownership and real progress."""

    __tablename__ = "training_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'preparing', 'running', 'validating', 'completed', "
            "'failed', 'cancelling', 'cancelled', 'interrupted')",
            name="status_valid",
        ),
        CheckConstraint(
            "precision IN ('fp32', 'bf16', 'fp16')",
            name="precision_valid",
        ),
        UniqueConstraint("job_id", name="uq_training_jobs_job_id"),
        Index("ix_training_jobs_owner_created", "owner_id", "created_at"),
        Index("ix_training_jobs_project_created", "project_id", "created_at"),
        Index("ix_training_jobs_status", "status"),
        Index("ix_training_jobs_resumed_from", "resumed_from_checkpoint_id"),
        Index("ix_training_jobs_assigned_worker", "assigned_worker_id"),
        Index("ix_training_jobs_experiment", "experiment_id"),
        Index("ix_training_jobs_priority_queue", "status", "priority", "created_at"),
        Index(
            "uq_training_jobs_active_config",
            "model_version_id",
            "pipeline_run_id",
            "strategy",
            "config_hash",
            unique=True,
            sqlite_where=text(TRAINING_ACTIVE_SQL),
            postgresql_where=text(TRAINING_ACTIVE_SQL),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("models.id", ondelete="CASCADE"), nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False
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
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    optimizer: Mapped[str] = mapped_column(String(32), nullable=False, default="adamw")
    lr_schedule: Mapped[str] = mapped_column(String(16), nullable=False, default="cosine")

    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    training_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    model_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    model_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    dataset_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    strategy_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    sequence_length: Mapped[int] = mapped_column(Integer, nullable=False)
    micro_batch_size: Mapped[int] = mapped_column(Integer, nullable=False)
    gradient_accumulation_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    max_epochs: Mapped[int | None] = mapped_column(Integer, nullable=True)

    requested_device: Mapped[str] = mapped_column(String(24), nullable=False, default="auto")
    assigned_device: Mapped[str | None] = mapped_column(String(32), nullable=True)
    device_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    precision: Mapped[str] = mapped_column(String(8), nullable=False, default="fp32")
    precision_used: Mapped[str | None] = mapped_column(String(8), nullable=True)
    cpu_fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

    current_epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_processed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    train_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    throughput_tokens_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)

    dataset_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reproducibility: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    error_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    dispatch_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # M5 checkpoint resume and manual checkpoint requests.
    resumed_from_checkpoint_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resume_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    checkpoint_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    checkpoint_request_type: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # M6 worker orchestration, scheduling, and experiments.
    experiment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    priority: Mapped[str] = mapped_column(
        String(8), nullable=False, default="normal", server_default=text("'normal'")
    )
    assigned_worker_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    schedule_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    lease_fence: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    resource_requirements: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class TrainingMetric(Base):
    """Real metric rows reported by the training worker."""

    __tablename__ = "training_metrics"
    __table_args__ = (
        CheckConstraint("kind IN ('train', 'validation')", name="kind_valid"),
        Index("ix_training_metrics_job_step", "training_job_id", "id"),
        Index("ix_training_metrics_owner", "owner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    training_job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("training_jobs.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False)
    loss: Mapped[float] = mapped_column(Float, nullable=False)
    learning_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    grad_norm: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_processed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tokens_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

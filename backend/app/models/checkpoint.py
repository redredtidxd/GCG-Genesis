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

CHECKPOINT_TYPES = ("full", "weights_only")
CHECKPOINT_TRIGGERS = ("interval", "manual", "best", "final")
CHECKPOINT_VERIFICATION_STATUSES = ("pending", "verified", "failed")
LATEST_FULL_SQL = "is_latest = 1 AND checkpoint_type = 'full'"
LATEST_FULL_PG_SQL = "is_latest = true AND checkpoint_type = 'full'"


class Checkpoint(Base):
    """Durable M5 checkpoint metadata. File bytes live in the artifact store."""

    __tablename__ = "checkpoints"
    __table_args__ = (
        CheckConstraint(
            "checkpoint_type IN ('full', 'weights_only')",
            name="checkpoint_type_valid",
        ),
        CheckConstraint(
            "trigger IN ('interval', 'manual', 'best', 'final')",
            name="trigger_valid",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'failed')",
            name="verification_status_valid",
        ),
        UniqueConstraint(
            "training_job_id",
            "step",
            "checkpoint_type",
            "trigger",
            name="uq_checkpoints_job_step_type_trigger",
        ),
        Index(
            "uq_checkpoints_latest_full",
            "training_job_id",
            unique=True,
            sqlite_where=text(LATEST_FULL_SQL),
            postgresql_where=text(LATEST_FULL_PG_SQL),
        ),
        Index("ix_checkpoints_owner_created", "owner_id", "created_at"),
        Index("ix_checkpoints_job_created", "training_job_id", "created_at"),
        Index("ix_checkpoints_project", "project_id"),
        Index("ix_checkpoints_model", "model_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    training_job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("training_jobs.id", ondelete="CASCADE"), nullable=False
    )
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("models.id", ondelete="CASCADE"), nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False
    )
    artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False
    )

    checkpoint_type: Mapped[str] = mapped_column(String(16), nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_best: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pinned_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    step: Mapped[int] = mapped_column(Integer, nullable=False)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens_processed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    train_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_validation_loss: Mapped[float | None] = mapped_column(Float, nullable=True)

    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    precision: Mapped[str] = mapped_column(String(8), nullable=False)
    device: Mapped[str] = mapped_column(String(32), nullable=False)
    resumable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    format_version: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    weights_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    weights_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    state_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    verification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending"
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    verification_error: Mapped[str | None] = mapped_column(String(300), nullable=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )

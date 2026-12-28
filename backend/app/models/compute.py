from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class ComputeEnvironment(Base):
    """Explicitly authorized compute environment monitored by GPU Watcher."""

    __tablename__ = "compute_environments"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('colab', 'kaggle', 'runpod', 'vast_ai', 'lambda_labs', "
            "'paperspace', 'lightning_ai', 'custom', 'local', 'remote_linux')",
            name="provider_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'connected', 'disconnected', 'revoked')",
            name="status_valid",
        ),
        CheckConstraint(
            "runtime_status IN ('unknown', 'active', 'terminated')",
            name="runtime_status_valid",
        ),
        CheckConstraint(
            "workload_kind IN ('unknown', 'idle', 'genesis_job', 'external')",
            name="workload_kind_valid",
        ),
        Index("ix_compute_environments_owner_created", "owner_id", "created_at"),
        Index("ix_compute_environments_pairing_code", "pairing_code_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    runtime_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown"
    )
    workload_kind: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unknown"
    )
    workload_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    pairing_code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pairing_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connected_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class ComputeAgentToken(Base):
    """Temporary agent credential. Only the SHA-256 hash is stored."""

    __tablename__ = "compute_agent_tokens"
    __table_args__ = (
        Index("ix_compute_agent_tokens_environment", "environment_id"),
        Index("ix_compute_agent_tokens_owner", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("compute_environments.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ComputeGpuDevice(Base):
    """Last reported snapshot of one GPU on an environment.

    ``present`` is hardware presence from the last report; ``last_status`` is the
    derived availability when the snapshot was fresh. Both are reported as unknown
    or stale when the environment is disconnected.
    """

    __tablename__ = "compute_gpu_devices"
    __table_args__ = (
        CheckConstraint("device_index >= 0", name="device_index_valid"),
        CheckConstraint("memory_total_mb > 0", name="memory_total_positive"),
        CheckConstraint(
            "memory_used_mb IS NULL OR memory_used_mb >= 0", name="memory_used_valid"
        ),
        CheckConstraint(
            "utilization_percent IS NULL OR (utilization_percent >= 0 AND utilization_percent <= 100)",
            name="utilization_valid",
        ),
        CheckConstraint(
            "last_status IN ('available', 'occupied', 'unknown')",
            name="last_status_valid",
        ),
        UniqueConstraint(
            "environment_id", "device_index", name="uq_gpu_devices_environment_index"
        ),
        Index("ix_gpu_devices_environment", "environment_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("compute_environments.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    device_index: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    memory_total_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    memory_used_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    utilization_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class ComputeEvent(Base):
    """Append-only watcher transition log with duplicate prevention."""

    __tablename__ = "compute_events"
    __table_args__ = (
        UniqueConstraint("owner_id", "dedupe_key", name="uq_compute_events_owner_dedupe"),
        Index("ix_compute_events_owner_created", "owner_id", "created_at"),
        Index("ix_compute_events_environment", "environment_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("compute_environments.id", ondelete="CASCADE"), nullable=False
    )
    device_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )

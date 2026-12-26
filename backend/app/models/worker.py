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

WORKER_ENVIRONMENTS = ("local", "remote", "server", "external")
WORKER_STATUSES = (
    "pending",
    "online",
    "offline",
    "draining",
    "disabled",
    "revoked",
)
RESERVATION_STATUSES = ("active", "released", "expired")
RESERVATION_RESOURCES = ("cpu_core", "ram_mb", "gpu", "vram_mb")
REMOTE_JOB_KINDS = ("hardware_test", "training_smoke")
REMOTE_JOB_STATUSES = ("queued", "running", "completed", "failed", "cancelled")


class Worker(Base):
    """Registered execution worker owned by a workspace owner.

    Hardware and capability fields come from a validated enrollment/heartbeat
    payload and stay marked as worker-reported. Availability is derived from
    fresh heartbeats, PyTorch/CUDA capability, status, and reservations.
    """

    __tablename__ = "workers"
    __table_args__ = (
        CheckConstraint(
            "environment IN ('local', 'remote', 'server', 'external')",
            name="environment_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'online', 'offline', 'draining', 'disabled', 'revoked')",
            name="status_valid",
        ),
        UniqueConstraint("owner_id", "name", name="uq_workers_owner_name"),
        Index("ix_workers_owner_created", "owner_id", "created_at"),
        Index("ix_workers_status", "status"),
        Index("ix_workers_enrollment_hash", "enrollment_token_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False, default="", server_default="")
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    environment: Mapped[str] = mapped_column(String(16), nullable=False, default="local")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    worker_version: Mapped[str | None] = mapped_column(String(40), nullable=True)

    os_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    architecture: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cpu_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cpu_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ram_total_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gpu_info: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    cuda_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cuda_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cuda_capability: Mapped[str | None] = mapped_column(String(32), nullable=True)
    torch_installed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    torch_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    precisions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_architectures: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_strategies: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    capabilities: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    resource_utilization: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    current_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    current_task_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    connected_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    enrollment_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enrollment_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    credential_rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class WorkerToken(Base):
    """Worker credential. Only the SHA-256 hash is stored."""

    __tablename__ = "worker_tokens"
    __table_args__ = (
        Index("ix_worker_tokens_worker", "worker_id"),
        Index("ix_worker_tokens_owner", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    worker_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workers.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class RemoteComputeJob(Base):
    """Owner-authorized isolated job executed by an external compute agent.

    Payloads are generated by the backend from an allowlist; the agent never
    receives shell commands, filesystem paths outside its own work directory,
    or credentials for any other system.
    """

    __tablename__ = "remote_compute_jobs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('hardware_test', 'training_smoke')", name="kind_valid"
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="status_valid",
        ),
        Index("ix_remote_jobs_owner", "owner_id", "created_at"),
        Index("ix_remote_jobs_worker_status", "worker_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    worker_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workers.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_message: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class WorkerEvent(Base):
    """Persistent worker lifecycle and connection event history."""

    __tablename__ = "worker_events"
    __table_args__ = (
        Index("ix_worker_events_owner_created", "owner_id", "created_at"),
        Index("ix_worker_events_worker_created", "worker_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    worker_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("workers.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ResourceReservation(Base):
    """Resource reservation held by an assigned job on one worker."""

    __tablename__ = "resource_reservations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'released', 'expired')", name="status_valid"
        ),
        CheckConstraint(
            "resource_type IN ('cpu_core', 'ram_mb', 'gpu', 'vram_mb')",
            name="resource_type_valid",
        ),
        CheckConstraint("units > 0", name="units_positive"),
        Index("ix_reservations_worker_status", "worker_id", "status"),
        Index("ix_reservations_job", "training_job_id"),
        Index("ix_reservations_evaluation", "evaluation_run_id"),
        Index("ix_reservations_owner", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    worker_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workers.id", ondelete="CASCADE"), nullable=False
    )
    training_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("training_jobs.id", ondelete="CASCADE"), nullable=True
    )
    evaluation_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    task_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="training")
    resource_type: Mapped[str] = mapped_column(String(16), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    device_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    release_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)

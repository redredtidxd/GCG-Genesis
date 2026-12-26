from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class Notification(Base):
    """Internal notification delivered to the in-app notification center."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('info', 'warning', 'critical')", name="severity_valid"
        ),
        UniqueConstraint("owner_id", "dedupe_key", name="uq_notifications_owner_dedupe"),
        Index("ix_notifications_owner_created", "owner_id", "created_at"),
        Index("ix_notifications_owner_read", "owner_id", "read_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    environment_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("compute_environments.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    resource_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )


class NotificationPreference(Base):
    """Per-owner notification category switches. Missing rows use all-enabled defaults."""

    __tablename__ = "notification_preferences"

    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    gpu_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    gpu_unavailable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    session_disconnected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    environment_recovered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    runtime_terminated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    job_interrupted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    job_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    hardware_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class RegisteredModel(Base):
    """Central Model Registry entry for one model family inside a project."""

    __tablename__ = "models"
    __table_args__ = (
        CheckConstraint("series IN ('U', 'D', 'N', 'custom')", name="series_valid"),
        CheckConstraint("status IN ('active', 'archived')", name="status_valid"),
        UniqueConstraint("project_id", "identifier", name="uq_models_project_identifier"),
        Index("ix_models_owner_updated", "owner_id", "updated_at"),
        Index("ix_models_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    identifier: Mapped[str] = mapped_column(String(40), nullable=False)
    series: Mapped[str] = mapped_column(String(16), nullable=False, default="U")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )

    versions: Mapped[list["ModelVersion"]] = relationship(
        back_populates="model", cascade="all, delete-orphan", passive_deletes=True
    )


class ModelVersion(Base):
    """Immutable architecture, context, and tokenizer definition for a model."""

    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("model_id", "version", name="uq_model_versions_model_version"),
        Index("ix_model_versions_model_created", "model_id", "created_at"),
        Index("ix_model_versions_tokenizer", "tokenizer_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("models.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(24), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False)
    param_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    param_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False)
    tokenizer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tokenizers.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )

    model: Mapped[RegisteredModel] = relationship(back_populates="versions")

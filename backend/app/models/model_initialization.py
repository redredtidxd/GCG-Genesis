from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class ModelInitialization(Base):
    """Immutable provenance record for one worker-side model initialization.

    No weights or artifacts are referenced yet: the row records that a real model
    was instantiated in memory with the stored architecture, seed, device and dtype.
    """

    __tablename__ = "model_initializations"
    __table_args__ = (
        CheckConstraint(
            "dtype IN ('float32', 'bfloat16', 'float16')", name="dtype_valid"
        ),
        Index(
            "ix_model_initializations_version_created",
            "model_version_id",
            "created_at",
        ),
        Index("ix_model_initializations_owner", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False
    )
    registry_key: Mapped[str] = mapped_column(String(64), nullable=False)
    architecture_name: Mapped[str] = mapped_column(String(128), nullable=False)
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    device: Mapped[str] = mapped_column(String(32), nullable=False)
    dtype: Mapped[str] = mapped_column(String(16), nullable=False)
    estimated_param_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_param_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    param_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    architecture_metadata: Mapped[dict] = mapped_column(JSON, nullable=False)
    provenance: Mapped[dict] = mapped_column(JSON, nullable=False)
    weights_persisted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )

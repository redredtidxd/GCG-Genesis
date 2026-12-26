from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class Artifact(Base):
    """Metadata for an immutable file in the shared artifact store.

    File bytes live under ``ARTIFACT_ROOT/sha256/<prefix>/<sha256>``. The database keeps
    only metadata, ownership, and content hashes.
    """

    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('dataset_source', 'model_config', 'checkpoint', 'export', 'other', 'tokenizer', 'dataset_pipeline')",
            name="kind_valid",
        ),
        UniqueConstraint("owner_id", "sha256", name="uq_artifacts_owner_sha256"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_type: Mapped[str] = mapped_column(String(128), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="dataset_source")
    storage_key: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )

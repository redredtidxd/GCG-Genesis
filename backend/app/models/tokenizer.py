from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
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


class Tokenizer(Base):
    """Immutable tokenizer version owned by a project.

    Rows are created in ``queued`` state for training, or ``ready`` after a
    validated import. The artifact metadata is attached only after the artifact
    is stored; the physical path is never stored here.
    """

    __tablename__ = "tokenizers"
    __table_args__ = (
        CheckConstraint("algorithm IN ('bpe', 'wordpiece', 'unigram')", name="algorithm_valid"),
        CheckConstraint("source IN ('trained', 'imported')", name="source_valid"),
        CheckConstraint(
            "status IN ('queued', 'training', 'ready', 'failed')", name="status_valid"
        ),
        UniqueConstraint(
            "project_id", "identifier", "version", name="uq_tokenizers_project_identifier_version"
        ),
        Index("ix_tokenizers_owner_updated", "owner_id", "updated_at"),
        Index("ix_tokenizers_project", "project_id"),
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
    version: Mapped[str] = mapped_column(String(24), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(16), nullable=False)
    vocab_size: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_vocab_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    special_tokens: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    normalization: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    pre_tokenization: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    decoder: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    training_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_provenance: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=True
    )
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    artifact_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class DatasetTokenization(Base):
    """Real token count run for one dataset version with one tokenizer version."""

    __tablename__ = "dataset_tokenizations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')", name="status_valid"
        ),
        UniqueConstraint(
            "dataset_version_id",
            "tokenizer_id",
            "run_number",
            name="uq_dataset_tokenizations_version_tokenizer_run",
        ),
        Index("ix_dataset_tokenizations_owner_created", "owner_id", "created_at"),
        Index("ix_dataset_tokenizations_dataset_version", "dataset_version_id"),
        Index("ix_dataset_tokenizations_tokenizer", "tokenizer_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    tokenizer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tokenizers.id", ondelete="RESTRICT"), nullable=False
    )
    run_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    token_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    document_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failed_document_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    processing_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

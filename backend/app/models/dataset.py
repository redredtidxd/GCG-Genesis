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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime


class Dataset(Base):
    """Dataset collection that groups immutable imported versions."""

    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="status_valid"),
        UniqueConstraint("project_id", "identifier", name="uq_datasets_project_identifier"),
        Index("ix_datasets_owner_updated", "owner_id", "updated_at"),
        Index("ix_datasets_project", "project_id"),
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
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )

    versions: Mapped[list["DatasetVersion"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True
    )


class DatasetVersion(Base):
    """Immutable import record with provenance, diagnostics, and optional split manifest."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        CheckConstraint("format IN ('txt', 'jsonl', 'csv', 'json')", name="format_valid"),
        UniqueConstraint("dataset_id", "version", name="uq_dataset_versions_dataset_version"),
        Index("ix_dataset_versions_dataset_created", "dataset_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(24), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    source_artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False
    )
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    text_field: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    encoding: Mapped[str] = mapped_column(String(16), nullable=False, default="utf-8")
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    malformed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    empty_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    char_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    issues: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    split_manifest: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    split_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow
    )

    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    records: Mapped[list["DatasetRecord"]] = relationship(
        back_populates="version", cascade="all, delete-orphan", passive_deletes=True
    )


class DatasetRecord(Base):
    """One parsed text record. Duplicate records are kept for inspection."""

    __tablename__ = "dataset_records"
    __table_args__ = (
        CheckConstraint(
            "split IS NULL OR split IN ('train', 'validation', 'test')", name="split_valid"
        ),
        UniqueConstraint("version_id", "record_index", name="uq_dataset_records_version_index"),
        Index("ix_dataset_records_version_split", "version_id", "split"),
        Index("ix_dataset_records_version_duplicate", "version_id", "is_duplicate"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    record_index: Mapped[int] = mapped_column(Integer, nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    split: Mapped[str | None] = mapped_column(String(12), nullable=True)

    version: Mapped[DatasetVersion] = relationship(back_populates="records")

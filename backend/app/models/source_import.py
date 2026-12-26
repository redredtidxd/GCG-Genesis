from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.db.types import UTCDateTime

SOURCE_IMPORT_STATUSES = ("scanned", "importing", "completed", "partial", "failed")
IMPORTED_RESOURCE_TYPES = (
    "model",
    "model_version",
    "tokenizer",
    "dataset",
    "dataset_version",
    "pipeline_run",
    "training_job",
    "checkpoint",
    "artifact",
)
IMPORT_VERIFICATION_STATUSES = (
    "verified",
    "unverified",
    "checksum_verified",
    "failed",
    "not_applicable",
)


class SourceImport(Base):
    """Owner-scoped scan and staged import record for an external project."""

    __tablename__ = "source_imports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scanned', 'importing', 'completed', 'partial', 'failed')",
            name="status_valid",
        ),
        CheckConstraint("source_kind IN ('directory', 'archive')", name="source_kind_valid"),
        Index("ix_source_imports_owner_created", "owner_id", "created_at"),
        Index("ix_source_imports_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="unexus")
    original_project_identifier: Mapped[str] = mapped_column(String(80), nullable=False)
    source_label: Mapped[str] = mapped_column(String(120), nullable=False)
    source_directory_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_dir: Mapped[str] = mapped_column(String(1024), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="directory")
    importer_version: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="scanned")
    inventory: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    rejected_entries: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    preview: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    selection: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    report: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ImportedResource(Base):
    """Provenance link from one normalized Genesis resource to its source file."""

    __tablename__ = "imported_resources"
    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('model', 'model_version', 'tokenizer', 'dataset', "
            "'dataset_version', 'pipeline_run', 'training_job', 'checkpoint', 'artifact')",
            name="resource_type_valid",
        ),
        CheckConstraint(
            "verification_status IN ('verified', 'unverified', 'checksum_verified', 'failed', 'not_applicable')",
            name="verification_status_valid",
        ),
        UniqueConstraint(
            "import_id", "resource_type", "resource_id", "source_relative_path",
            name="uq_imported_resources_import_resource_path",
        ),
        Index("ix_imported_resources_owner_created", "owner_id", "created_at"),
        Index("ix_imported_resources_import", "import_id"),
        Index("ix_imported_resources_project", "project_id"),
        Index("ix_imported_resources_resource", "resource_type", "resource_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    import_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_imports.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="unexus")
    resource_type: Mapped[str] = mapped_column(String(24), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    original_project_identifier: Mapped[str] = mapped_column(String(80), nullable=False)
    source_directory_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_label: Mapped[str] = mapped_column(String(120), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(String(512), nullable=False)
    source_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    importer_version: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unverified")
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

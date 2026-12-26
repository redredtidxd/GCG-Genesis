from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.schemas.platform import (
    ResourceCounts,
    ResourceLimits,
    ResourceSummaryResponse,
    StorageUsage,
)


def _count(db: Session, model, *conditions) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def resource_summary(db: Session, owner_id: str) -> ResourceSummaryResponse:
    settings = get_settings()

    kind_rows = db.execute(
        select(Artifact.kind, func.coalesce(func.sum(Artifact.size_bytes), 0))
        .where(Artifact.owner_id == owner_id)
        .group_by(Artifact.kind)
    ).all()
    kinds = {kind: int(total) for kind, total in kind_rows}
    used = sum(kinds.values())
    artifact_count = _count(db, Artifact, Artifact.owner_id == owner_id)

    model_count = _count(db, RegisteredModel, RegisteredModel.owner_id == owner_id)
    model_version_count = _count(
        db,
        ModelVersion,
        ModelVersion.model_id.in_(
            select(RegisteredModel.id).where(RegisteredModel.owner_id == owner_id)
        ),
    )
    dataset_count = _count(db, Dataset, Dataset.owner_id == owner_id)
    dataset_ids = select(Dataset.id).where(Dataset.owner_id == owner_id)
    version_ids = select(DatasetVersion.id).where(DatasetVersion.dataset_id.in_(dataset_ids))
    dataset_version_count = _count(db, DatasetVersion, DatasetVersion.dataset_id.in_(dataset_ids))
    record_count = _count(db, DatasetRecord, DatasetRecord.version_id.in_(version_ids))
    jobs_total = _count(db, Job, Job.owner_id == owner_id)
    jobs_active = _count(
        db, Job, Job.owner_id == owner_id, Job.state.in_(("queued", "running"))
    )

    return ResourceSummaryResponse(
        storage=StorageUsage(
            used_bytes=used,
            limit_bytes=settings.max_storage_bytes,
            artifacts=artifact_count,
            kinds=kinds,
        ),
        limits=ResourceLimits(
            max_upload_bytes=settings.max_upload_bytes,
            max_storage_bytes=settings.max_storage_bytes,
            max_dataset_records=settings.max_dataset_records,
            max_record_chars=settings.max_record_chars,
        ),
        counts=ResourceCounts(
            models=model_count,
            model_versions=model_version_count,
            datasets=dataset_count,
            dataset_versions=dataset_version_count,
            dataset_records=record_count,
            jobs_total=jobs_total,
            jobs_active=jobs_active,
        ),
    )

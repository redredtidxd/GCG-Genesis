import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import ArtifactStore
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.tokenizer import Tokenizer


def get_store() -> ArtifactStore:
    return ArtifactStore(get_settings().artifact_root)


def find_existing(db: Session, owner_id: str, sha256: str) -> Artifact | None:
    return db.scalar(
        select(Artifact).where(Artifact.owner_id == owner_id, Artifact.sha256 == sha256)
    )


def storage_used_bytes(db: Session, owner_id: str) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(Artifact.size_bytes), 0)).where(
                Artifact.owner_id == owner_id
            )
        )
        or 0
    )


def assert_capacity(db: Session, owner_id: str, additional_bytes: int) -> None:
    settings = get_settings()
    used = storage_used_bytes(db, owner_id)
    if used + additional_bytes > settings.max_storage_bytes:
        raise AppError(
            status_code=413,
            code="storage_limit_exceeded",
            message=(
                "This file would exceed the workspace storage limit. "
                "Increase GENESIS_MAX_STORAGE_BYTES or remove unused datasets."
            ),
        )


def ensure_capacity_for_bytes(db: Session, owner_id: str, data: bytes) -> None:
    """Check the quota without charging when identical content already exists."""

    digest = hashlib.sha256(data).hexdigest()
    if find_existing(db, owner_id, digest) is not None:
        return
    assert_capacity(db, owner_id, len(data))


def store_bytes(
    db: Session,
    owner_id: str,
    data: bytes,
    *,
    kind: str,
    filename: str,
    media_type: str,
) -> Artifact:
    """Store bytes once per owner and return the Artifact row.

    The physical file is written before the metadata row is flushed. If the
    surrounding transaction rolls back, the file is left unreferenced and can be
    removed safely; it never replaces different content because keys are hashes.
    """

    digest = hashlib.sha256(data).hexdigest()
    existing = find_existing(db, owner_id, digest)
    store = get_store()
    if existing is not None:
        if not store.exists(existing.storage_key):
            store.write(data)
        return existing

    assert_capacity(db, owner_id, len(data))
    sha256, storage_key = store.write(data)
    artifact = Artifact(
        owner_id=owner_id,
        sha256=sha256,
        size_bytes=len(data),
        media_type=media_type,
        filename=filename,
        kind=kind,
        storage_key=storage_key,
    )
    db.add(artifact)
    db.flush()
    return artifact


def store_file(
    db: Session,
    owner_id: str,
    source_path,
    *,
    kind: str,
    filename: str,
    media_type: str,
) -> Artifact:
    """Store a file with streaming hash/copy so large artifacts stay off the heap."""

    import hashlib as _hashlib

    digest = _hashlib.sha256()
    size = 0
    with open(source_path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    sha256 = digest.hexdigest()
    store = get_store()
    existing = find_existing(db, owner_id, sha256)
    if existing is not None:
        if not store.exists(existing.storage_key):
            store.write_file(source_path)
        return existing
    assert_capacity(db, owner_id, size)
    written_sha, storage_key, written_size = store.write_file(source_path)
    if written_sha != sha256 or written_size != size:
        raise AppError(
            status_code=500,
            code="artifact_write_failed",
            message="The generated artifact changed while it was being stored. Try again.",
        )
    artifact = Artifact(
        owner_id=owner_id,
        sha256=sha256,
        size_bytes=size,
        media_type=media_type,
        filename=filename,
        kind=kind,
        storage_key=storage_key,
    )
    db.add(artifact)
    db.flush()
    return artifact


def remove_pipeline_staging(run_ids: list[str]) -> None:
    """Remove staging folders for deleted pipeline runs; invalid IDs are ignored."""

    store = get_store()
    for run_id in set(run_ids):
        try:
            store.remove_staging(run_id)
        except ValueError:
            continue


def cleanup_unreferenced(db: Session, owner_id: str, artifact_ids: list[str]) -> None:
    """Delete artifact rows and files not referenced by a dataset, tokenizer, pipeline run, or checkpoint."""

    store = get_store()
    for artifact_id in set(artifact_ids):
        artifact = db.scalar(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.owner_id == owner_id)
        )
        if artifact is None:
            continue
        references = (
            db.scalar(
                select(func.count(DatasetVersion.id)).where(
                    DatasetVersion.source_artifact_id == artifact_id
                )
            )
            or 0
        ) + (
            db.scalar(
                select(func.count(Tokenizer.id)).where(Tokenizer.artifact_id == artifact_id)
            )
            or 0
        ) + (
            db.scalar(
                select(func.count(DatasetPipelineRun.id)).where(
                    DatasetPipelineRun.artifact_id == artifact_id
                )
            )
            or 0
        ) + (
            db.scalar(
                select(func.count(Checkpoint.id)).where(
                    Checkpoint.artifact_id == artifact_id,
                    Checkpoint.owner_id == owner_id,
                )
            )
            or 0
        )
        if references > 0:
            continue
        storage_key = artifact.storage_key
        db.delete(artifact)
        db.commit()
        # The file store is content-addressed and can be shared by artifact rows of
        # other owners. Remove the file only when no artifact row still uses the key.
        remaining = (
            db.scalar(select(func.count(Artifact.id)).where(Artifact.storage_key == storage_key))
            or 0
        )
        if remaining == 0:
            store.remove(storage_key)

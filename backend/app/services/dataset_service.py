from __future__ import annotations

import csv
import hashlib
import io
import json
import mimetypes
from dataclasses import dataclass, field
from pathlib import PurePath

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.project import Project
from app.schemas.dataset import (
    DatasetCreate,
    DatasetDetailResponse,
    DatasetFormat,
    DatasetIssue,
    DatasetListResponse,
    DatasetRecordListResponse,
    DatasetRecordResponse,
    DatasetSplitRequest,
    DatasetSummary,
    DatasetUpdate,
    DatasetVersionResponse,
    DatasetVersionSummary,
    SplitCounts,
    SplitManifest,
    SplitRatios,
    clean_notes,
    clean_text_field,
)
from app.schemas.model import clean_version
from app.services import artifact_service, audit_service, job_service

MAX_PAGE_SIZE = 100
MAX_ISSUES = 20
SPLIT_ALGORITHM = "sha256-bucket-v1"
EXTENSION_FORMATS = {
    ".txt": "txt",
    ".jsonl": "jsonl",
    ".ndjson": "jsonl",
    ".csv": "csv",
    ".json": "json",
}


@dataclass
class ParsedRecord:
    line_no: int
    text: str
    char_count: int
    content_hash: str
    is_duplicate: bool


@dataclass
class ParsedDataset:
    records: list[ParsedRecord] = field(default_factory=list)
    malformed_count: int = 0
    empty_count: int = 0
    issues: list[dict] = field(default_factory=list)
    resolved_text_field: str | None = None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _identifier_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="dataset_identifier_taken",
        message="A dataset with this identifier already exists in the project.",
        fields=[field_error("identifier", "This identifier is already in use in the project.")],
    )


def _version_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="dataset_version_taken",
        message="This dataset already has a version with this label.",
        fields=[field_error("version", "This version label is already in use.")],
    )


def _archived_error() -> AppError:
    return AppError(
        status_code=409,
        code="dataset_archived",
        message="This dataset is archived. Restore it before importing data or creating splits.",
    )


def _validation_error(field_name: str, message: str) -> AppError:
    return AppError(
        status_code=422,
        code="validation_error",
        message=message,
        fields=[field_error(field_name, message)],
    )


def _owned_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def _get_dataset_row(db: Session, owner_id: str, dataset_id: str) -> tuple[Dataset, str]:
    row = db.execute(
        select(Dataset, Project.name)
        .join(Project, Project.id == Dataset.project_id)
        .where(Dataset.id == dataset_id, Dataset.owner_id == owner_id, Project.owner_id == owner_id)
    ).first()
    if row is None:
        raise AppError(status_code=404, code="dataset_not_found", message="Dataset not found.")
    return row[0], row[1]


def _get_version_row(
    db: Session, owner_id: str, dataset_id: str, version_id: str
) -> tuple[Dataset, DatasetVersion]:
    dataset, _ = _get_dataset_row(db, owner_id, dataset_id)
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.id == version_id, DatasetVersion.dataset_id == dataset.id
        )
    )
    if version is None:
        raise AppError(
            status_code=404, code="dataset_version_not_found", message="Dataset version not found."
        )
    return dataset, version


def _split_counts_map(db: Session, version_ids: list[str]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {
        version_id: {"train": 0, "validation": 0, "test": 0} for version_id in version_ids
    }
    if not version_ids:
        return counts
    rows = db.execute(
        select(DatasetRecord.version_id, DatasetRecord.split, func.count(DatasetRecord.id))
        .where(DatasetRecord.version_id.in_(version_ids), DatasetRecord.split.is_not(None))
        .group_by(DatasetRecord.version_id, DatasetRecord.split)
    ).all()
    for version_id, split, count in rows:
        if split in counts.get(version_id, {}):
            counts[version_id][split] = int(count)
    return counts


def _version_response(version: DatasetVersion, split_counts: dict[str, int]) -> DatasetVersionResponse:
    return DatasetVersionResponse(
        id=version.id,
        dataset_id=version.dataset_id,
        version=version.version,
        format=version.format,
        source_filename=version.source_filename,
        text_field=version.text_field,
        notes=version.notes,
        byte_size=version.byte_size,
        sha256=version.sha256,
        encoding=version.encoding,
        record_count=version.record_count,
        unique_count=version.record_count - version.duplicate_count,
        duplicate_count=version.duplicate_count,
        malformed_count=version.malformed_count,
        empty_count=version.empty_count,
        char_count=version.char_count,
        token_count=None,
        train_count=split_counts.get("train", 0),
        validation_count=split_counts.get("validation", 0),
        test_count=split_counts.get("test", 0),
        issues=[DatasetIssue.model_validate(item) for item in (version.issues or [])],
        split=SplitManifest.model_validate(version.split_manifest) if version.split_manifest else None,
        split_created_at=version.split_created_at,
        created_at=version.created_at,
    )


def _dataset_response(
    db: Session,
    dataset: Dataset,
    project_name: str,
    versions: list[DatasetVersion] | None = None,
) -> tuple[DatasetSummary, list[DatasetVersionResponse]]:
    if versions is None:
        versions = list(
            db.scalars(
                select(DatasetVersion)
                .where(DatasetVersion.dataset_id == dataset.id)
                .order_by(DatasetVersion.created_at.desc(), DatasetVersion.version.desc())
            )
        )
    counts = _split_counts_map(db, [version.id for version in versions])
    responses = [_version_response(version, counts[version.id]) for version in versions]
    latest = versions[0] if versions else None
    summary = DatasetSummary(
        id=dataset.id,
        project_id=dataset.project_id,
        project_name=project_name,
        name=dataset.name,
        identifier=dataset.identifier,
        description=dataset.description,
        status=dataset.status,
        version_count=len(versions),
        latest_version=(
            DatasetVersionSummary(
                id=latest.id,
                version=latest.version,
                format=latest.format,
                record_count=latest.record_count,
                duplicate_count=latest.duplicate_count,
                malformed_count=latest.malformed_count,
                has_split=latest.split_manifest is not None,
                created_at=latest.created_at,
            )
            if latest is not None
            else None
        ),
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
    )
    return summary, responses


def list_datasets(
    db: Session,
    owner_id: str,
    *,
    project_id: str | None = None,
    search: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> DatasetListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [Dataset.owner_id == owner_id, Project.owner_id == owner_id]
    if project_id:
        conditions.append(Dataset.project_id == project_id)
    if status:
        conditions.append(Dataset.status == status)
    if search:
        term = search.strip()
        if term:
            pattern = f"%{_escape_like(term)}%"
            conditions.append(
                Dataset.name.ilike(pattern, escape="\\")
                | Dataset.identifier.ilike(pattern, escape="\\")
                | Dataset.description.ilike(pattern, escape="\\")
            )

    base = select(Dataset, Project.name).join(Project, Project.id == Dataset.project_id)
    total = (
        db.scalar(
            select(func.count(Dataset.id))
            .select_from(Dataset)
            .join(Project, Project.id == Dataset.project_id)
            .where(*conditions)
        )
        or 0
    )
    rows = db.execute(
        base.where(*conditions)
        .order_by(Dataset.updated_at.desc(), Dataset.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    dataset_ids = [dataset.id for dataset, _ in rows]
    versions_by_dataset: dict[str, list[DatasetVersion]] = {dataset_id: [] for dataset_id in dataset_ids}
    if dataset_ids:
        versions = db.scalars(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id.in_(dataset_ids))
            .order_by(DatasetVersion.created_at.desc(), DatasetVersion.version.desc())
        ).all()
        for version in versions:
            versions_by_dataset[version.dataset_id].append(version)

    items: list[DatasetSummary] = []
    for dataset, project_name in rows:
        versions = versions_by_dataset[dataset.id]
        latest = versions[0] if versions else None
        items.append(
            DatasetSummary(
                id=dataset.id,
                project_id=dataset.project_id,
                project_name=project_name,
                name=dataset.name,
                identifier=dataset.identifier,
                description=dataset.description,
                status=dataset.status,
                version_count=len(versions),
                latest_version=(
                    DatasetVersionSummary(
                        id=latest.id,
                        version=latest.version,
                        format=latest.format,
                        record_count=latest.record_count,
                        duplicate_count=latest.duplicate_count,
                        malformed_count=latest.malformed_count,
                        has_split=latest.split_manifest is not None,
                        created_at=latest.created_at,
                    )
                    if latest is not None
                    else None
                ),
                created_at=dataset.created_at,
                updated_at=dataset.updated_at,
            )
        )
    return DatasetListResponse(items=items, total=total, limit=limit, offset=offset)


def _build_detail(db: Session, dataset: Dataset, project_name: str) -> DatasetDetailResponse:
    summary, versions = _dataset_response(db, dataset, project_name)
    return DatasetDetailResponse(**summary.model_dump(), versions=versions)


def get_dataset(db: Session, owner_id: str, dataset_id: str) -> DatasetDetailResponse:
    dataset, project_name = _get_dataset_row(db, owner_id, dataset_id)
    return _build_detail(db, dataset, project_name)


def create_dataset(
    db: Session, owner_id: str, actor_id: str, payload: DatasetCreate
) -> DatasetDetailResponse:
    project = _owned_project(db, owner_id, payload.project_id)
    duplicate = db.scalar(
        select(Dataset.id).where(
            Dataset.project_id == project.id, Dataset.identifier == payload.identifier
        )
    )
    if duplicate is not None:
        raise _identifier_taken_error()

    now = utcnow()
    dataset_id = new_id()
    dataset = Dataset(
        id=dataset_id,
        owner_id=owner_id,
        project_id=project.id,
        name=payload.name,
        identifier=payload.identifier,
        description=payload.description,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(dataset)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.created",
        resource_type="dataset",
        resource_id=dataset_id,
        summary=f"Created dataset {dataset.name} in project {project.name}.",
        details={"project_id": project.id, "identifier": dataset.identifier},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _identifier_taken_error() from None
    db.refresh(dataset)
    return _build_detail(db, dataset, project.name)


def update_dataset(
    db: Session, owner_id: str, actor_id: str, dataset_id: str, payload: DatasetUpdate
) -> DatasetDetailResponse:
    dataset, project_name = _get_dataset_row(db, owner_id, dataset_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    changed = False
    previous_status = dataset.status
    for field_name, value in changes.items():
        if getattr(dataset, field_name) != value:
            setattr(dataset, field_name, value)
            changed = True
    if changed:
        dataset.updated_at = utcnow()
        if dataset.status != previous_status:
            action = "dataset.archived" if dataset.status == "archived" else "dataset.restored"
            summary = (
                f"Archived dataset {dataset.name}."
                if dataset.status == "archived"
                else f"Restored dataset {dataset.name}."
            )
        else:
            action = "dataset.updated"
            summary = f"Updated dataset {dataset.name}."
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action=action,
            resource_type="dataset",
            resource_id=dataset.id,
            summary=summary,
            details={"project_id": dataset.project_id, "changed_fields": sorted(changes)},
        )
        db.commit()
        db.refresh(dataset)
    return _build_detail(db, dataset, project_name)


def delete_dataset(db: Session, owner_id: str, actor_id: str, dataset_id: str) -> None:
    dataset, _ = _get_dataset_row(db, owner_id, dataset_id)
    name = dataset.name
    identifier = dataset.identifier
    project_id = dataset.project_id
    artifact_ids = list(
        db.scalars(
            select(DatasetVersion.source_artifact_id).where(DatasetVersion.dataset_id == dataset.id)
        )
    )
    from app.models.dataset_pipeline import DatasetPipelineRun

    pipeline_run_ids = list(
        db.scalars(
            select(DatasetPipelineRun.id)
            .join(DatasetVersion, DatasetVersion.id == DatasetPipelineRun.dataset_version_id)
            .where(DatasetVersion.dataset_id == dataset.id)
        )
    )
    pipeline_artifact_ids = list(
        db.scalars(
            select(DatasetPipelineRun.artifact_id)
            .join(DatasetVersion, DatasetVersion.id == DatasetPipelineRun.dataset_version_id)
            .where(
                DatasetVersion.dataset_id == dataset.id,
                DatasetPipelineRun.artifact_id.is_not(None),
            )
        )
    )
    artifact_ids.extend(pipeline_artifact_ids)
    version_count = int(
        db.scalar(
            select(func.count(DatasetVersion.id)).where(DatasetVersion.dataset_id == dataset.id)
        )
        or 0
    )
    from app.models.checkpoint import Checkpoint
    from app.models.job import Job
    from app.models.training import TrainingJob

    mirror_job_ids = list(
        db.scalars(
            select(TrainingJob.job_id)
            .join(DatasetVersion, DatasetVersion.id == TrainingJob.dataset_version_id)
            .where(DatasetVersion.dataset_id == dataset.id)
        )
    )
    checkpoint_artifact_ids = list(
        db.scalars(
            select(Checkpoint.artifact_id)
            .join(TrainingJob, TrainingJob.id == Checkpoint.training_job_id)
            .where(
                TrainingJob.dataset_id == dataset.id,
                Checkpoint.owner_id == owner_id,
            )
        )
    )
    artifact_ids.extend(checkpoint_artifact_ids)
    db.delete(dataset)
    db.flush()
    if mirror_job_ids:
        db.query(Job).filter(Job.id.in_(mirror_job_ids)).delete(synchronize_session=False)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.deleted",
        resource_type="dataset",
        resource_id=dataset_id,
        summary=f"Deleted dataset {name} and {version_count} version(s).",
        details={"project_id": project_id, "identifier": identifier, "versions": version_count},
    )
    db.commit()
    artifact_service.cleanup_unreferenced(db, owner_id, artifact_ids)
    artifact_service.remove_pipeline_staging(pipeline_run_ids)


# ---------------------------------------------------------------------------
# Import parsing
# ---------------------------------------------------------------------------


def _add_issue(parsed: ParsedDataset, line_no: int, reason: str) -> None:
    if len(parsed.issues) < MAX_ISSUES:
        parsed.issues.append({"line": line_no, "reason": reason[:240]})


def _normalize_for_hash(text: str) -> str:
    return " ".join(text.split())


def _text_digest(text: str) -> str:
    return hashlib.sha256(_normalize_for_hash(text).encode("utf-8")).hexdigest()


def _add_text(parsed: ParsedDataset, seen: set[str], text: object, line_no: int, max_chars: int) -> None:
    if not isinstance(text, str):
        parsed.malformed_count += 1
        _add_issue(parsed, line_no, "Text value is not a string.")
        return
    cleaned = text.strip()
    if not cleaned:
        parsed.empty_count += 1
        return
    if len(cleaned) > max_chars:
        parsed.malformed_count += 1
        _add_issue(parsed, line_no, f"Record exceeds {max_chars:,} characters.")
        return
    digest = _text_digest(cleaned)
    is_duplicate = digest in seen
    seen.add(digest)
    parsed.records.append(
        ParsedRecord(
            line_no=line_no,
            text=cleaned,
            char_count=len(cleaned),
            content_hash=digest,
            is_duplicate=is_duplicate,
        )
    )


def detect_format(filename: str) -> str:
    suffix = PurePath(filename).suffix.lower()
    detected = EXTENSION_FORMATS.get(suffix)
    if detected is None:
        raise _validation_error("file", "Unsupported file type. Use TXT, JSONL, CSV, or JSON.")
    return detected


def sanitize_filename(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/")
    name = PurePath(raw).name.strip()
    cleaned = "".join(char for char in name if ord(char) >= 32 and ord(char) != 127)
    return cleaned[:255] or "dataset"


def parse_dataset(
    data: bytes,
    filename: str,
    text_field: str | None,
    *,
    max_records: int,
    max_chars: int,
) -> ParsedDataset:
    """Parse an uploaded file without modifying the original bytes."""

    if not data:
        raise _validation_error("file", "The file is empty.")
    detected = detect_format(filename)
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _validation_error("file", "File must be valid UTF-8 text.") from None

    parsed = ParsedDataset()
    seen: set[str] = set()
    field_name = text_field or "text"

    if detected == "txt":
        parsed.resolved_text_field = None
        for line_no, line in enumerate(decoded.splitlines(), start=1):
            _add_text(parsed, seen, line, line_no, max_chars)

    elif detected == "jsonl":
        parsed.resolved_text_field = field_name
        for line_no, line in enumerate(decoded.splitlines(), start=1):
            if not line.strip():
                parsed.empty_count += 1
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                parsed.malformed_count += 1
                _add_issue(parsed, line_no, "Line is not valid JSON.")
                continue
            if not isinstance(item, dict):
                parsed.malformed_count += 1
                _add_issue(parsed, line_no, "Each JSONL line must be a JSON object.")
                continue
            if field_name not in item:
                parsed.malformed_count += 1
                _add_issue(parsed, line_no, f"Missing text field '{field_name}'.")
                continue
            _add_text(parsed, seen, item[field_name], line_no, max_chars)

    elif detected == "csv":
        parsed.resolved_text_field = field_name
        previous_limit = csv.field_size_limit()
        csv.field_size_limit(max(131072, max_chars * 2))
        try:
            reader = csv.reader(io.StringIO(decoded, newline=""))
            try:
                header = next(reader)
            except StopIteration:
                raise _validation_error("file", "CSV file is empty.") from None
            except csv.Error:
                raise _validation_error("file", "CSV header could not be parsed.") from None
            columns = [column.strip() for column in header]
            if field_name not in columns:
                available = ", ".join(columns[:12]) or "none"
                raise _validation_error(
                    "text_field",
                    f"CSV header does not contain a '{field_name}' column. Available columns: {available}.",
                )
            text_index = columns.index(field_name)
            try:
                for row_no, row in enumerate(reader, start=2):
                    if not row or all(not cell.strip() for cell in row):
                        parsed.empty_count += 1
                        continue
                    if len(row) != len(columns):
                        parsed.malformed_count += 1
                        _add_issue(
                            parsed,
                            row_no,
                            f"Row has {len(row)} columns; header has {len(columns)}.",
                        )
                        continue
                    _add_text(parsed, seen, row[text_index], row_no, max_chars)
            except csv.Error:
                parsed.malformed_count += 1
                _add_issue(parsed, parsed.records.__len__() + parsed.malformed_count + 2, "CSV row could not be parsed.")
        finally:
            csv.field_size_limit(previous_limit)

    elif detected == "json":
        parsed.resolved_text_field = field_name
        try:
            items = json.loads(decoded)
        except json.JSONDecodeError:
            raise _validation_error("file", "File is not valid JSON.") from None
        if not isinstance(items, list):
            raise _validation_error("file", "JSON dataset must be a top-level array of strings or objects.")
        for item_no, item in enumerate(items, start=1):
            if isinstance(item, str):
                _add_text(parsed, seen, item, item_no, max_chars)
            elif isinstance(item, dict):
                if field_name not in item:
                    parsed.malformed_count += 1
                    _add_issue(parsed, item_no, f"Missing text field '{field_name}'.")
                else:
                    _add_text(parsed, seen, item[field_name], item_no, max_chars)
            else:
                parsed.malformed_count += 1
                _add_issue(parsed, item_no, "Each item must be a string or a JSON object.")

    if not parsed.records:
        raise AppError(
            status_code=422,
            code="validation_error",
            message="No valid text records were found in this file.",
            fields=[
                field_error(
                    "file",
                    f"Found {parsed.malformed_count} malformed and {parsed.empty_count} empty entries.",
                )
            ],
        )
    if len(parsed.records) > max_records:
        raise _validation_error(
            "file",
            f"File contains more than {max_records:,} valid records. Split or reduce the file before importing.",
        )
    return parsed


def import_version(
    db: Session,
    owner_id: str,
    actor_id: str,
    dataset_id: str,
    *,
    filename: str | None,
    data: bytes,
    version: str | None,
    text_field: str | None,
    notes: str | None,
) -> DatasetVersionResponse:
    """Store the source file, parse it, and create a version with real diagnostics."""

    dataset, _ = _get_dataset_row(db, owner_id, dataset_id)
    if dataset.status == "archived":
        raise _archived_error()

    try:
        clean_version_value = clean_version(version)
    except ValueError as exc:
        raise _validation_error("version", str(exc)) from None
    try:
        clean_text_field_value = clean_text_field(text_field)
    except ValueError as exc:
        raise _validation_error("text_field", str(exc)) from None
    try:
        clean_notes_value = clean_notes(notes)
    except ValueError as exc:
        raise _validation_error("notes", str(exc)) from None

    settings = get_settings()
    if len(data) > settings.max_upload_bytes:
        raise AppError(
            status_code=413,
            code="payload_too_large",
            message="The uploaded file is too large.",
        )
    safe_filename = sanitize_filename(filename)
    detected = detect_format(safe_filename)

    duplicate = db.scalar(
        select(DatasetVersion.id).where(
            DatasetVersion.dataset_id == dataset.id, DatasetVersion.version == clean_version_value
        )
    )
    if duplicate is not None:
        raise _version_taken_error()
    artifact_service.ensure_capacity_for_bytes(db, owner_id, data)

    job = job_service.start_inline_job(
        db,
        owner_id=owner_id,
        project_id=dataset.project_id,
        kind="dataset.import",
        title=f"Import {dataset.identifier} {clean_version_value} ({safe_filename})",
        params={
            "dataset_id": dataset.id,
            "version": clean_version_value,
            "filename": safe_filename,
            "byte_size": len(data),
        },
    )
    job_id = job.id

    try:
        parsed = parse_dataset(
            data,
            safe_filename,
            clean_text_field_value,
            max_records=settings.max_dataset_records,
            max_chars=settings.max_record_chars,
        )
        media_type = mimetypes.guess_type(safe_filename)[0] or "application/octet-stream"
        artifact = artifact_service.store_bytes(
            db,
            owner_id,
            data,
            kind="dataset_source",
            filename=safe_filename,
            media_type=media_type,
        )
        version_id = new_id()
        version_row = DatasetVersion(
            id=version_id,
            dataset_id=dataset.id,
            version=clean_version_value,
            format=detected,
            source_artifact_id=artifact.id,
            source_filename=safe_filename,
            text_field=parsed.resolved_text_field,
            notes=clean_notes_value,
            byte_size=len(data),
            sha256=artifact.sha256,
            encoding="utf-8",
            record_count=len(parsed.records),
            duplicate_count=sum(1 for record in parsed.records if record.is_duplicate),
            malformed_count=parsed.malformed_count,
            empty_count=parsed.empty_count,
            char_count=sum(record.char_count for record in parsed.records),
            issues=parsed.issues,
            created_at=utcnow(),
        )
        db.add(version_row)
        db.flush()

        rows = [
            {
                "version_id": version_id,
                "record_index": index,
                "line_no": record.line_no,
                "text": record.text,
                "char_count": record.char_count,
                "content_hash": record.content_hash,
                "is_duplicate": record.is_duplicate,
                "split": None,
            }
            for index, record in enumerate(parsed.records)
        ]
        for start in range(0, len(rows), 2000):
            db.execute(insert(DatasetRecord), rows[start : start + 2000])

        dataset.updated_at = utcnow()
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="dataset.version_imported",
            resource_type="dataset_version",
            resource_id=version_id,
            summary=(
                f"Imported {dataset.name} version {version_row.version}: "
                f"{version_row.record_count:,} records, {version_row.duplicate_count:,} duplicates, "
                f"{version_row.malformed_count:,} malformed."
            ),
            details={
                "dataset_id": dataset.id,
                "project_id": dataset.project_id,
                "version": version_row.version,
                "format": version_row.format,
                "sha256": version_row.sha256,
                "record_count": version_row.record_count,
                "duplicate_count": version_row.duplicate_count,
                "malformed_count": version_row.malformed_count,
            },
        )
        db.commit()
    except AppError as exc:
        job_service.fail_job(db, job_id, exc.code, exc.message)
        raise
    except Exception:
        job_service.fail_job(
            db, job_id, "import_failed", "The import failed while reading or storing the file."
        )
        raise

    db.refresh(version_row)
    job_service.complete_job(
        db,
        job_id,
        {
            "dataset_version_id": version_row.id,
            "record_count": version_row.record_count,
            "duplicate_count": version_row.duplicate_count,
            "malformed_count": version_row.malformed_count,
            "empty_count": version_row.empty_count,
        },
    )
    return _version_response(version_row, {"train": 0, "validation": 0, "test": 0})


# ---------------------------------------------------------------------------
# Inspection and splits
# ---------------------------------------------------------------------------


def list_records(
    db: Session,
    owner_id: str,
    dataset_id: str,
    version_id: str,
    *,
    split: str | None = None,
    duplicate: str = "all",
    search: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> DatasetRecordListResponse:
    _, version = _get_version_row(db, owner_id, dataset_id, version_id)
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [DatasetRecord.version_id == version.id]
    if split:
        conditions.append(DatasetRecord.split == split)
    if duplicate == "only":
        conditions.append(DatasetRecord.is_duplicate.is_(True))
    elif duplicate == "exclude":
        conditions.append(DatasetRecord.is_duplicate.is_(False))
    if search:
        term = search.strip()
        if term:
            conditions.append(DatasetRecord.text.ilike(f"%{_escape_like(term)}%", escape="\\"))

    total = db.scalar(select(func.count(DatasetRecord.id)).where(*conditions)) or 0
    records = db.scalars(
        select(DatasetRecord)
        .where(*conditions)
        .order_by(DatasetRecord.record_index.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return DatasetRecordListResponse(
        items=[
            DatasetRecordResponse(
                record_index=record.record_index,
                line_no=record.line_no,
                split=record.split,
                text=record.text,
                char_count=record.char_count,
                is_duplicate=record.is_duplicate,
            )
            for record in records
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _bucket(seed: int, record_index: int) -> int:
    digest = hashlib.sha256(f"{seed}:{record_index}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 10_000


def create_split(
    db: Session,
    owner_id: str,
    actor_id: str,
    dataset_id: str,
    version_id: str,
    payload: DatasetSplitRequest,
) -> DatasetVersionResponse:
    dataset, version = _get_version_row(db, owner_id, dataset_id, version_id)
    if dataset.status == "archived":
        raise _archived_error()

    rows = db.execute(
        select(DatasetRecord.id, DatasetRecord.record_index).where(
            DatasetRecord.version_id == version.id,
            DatasetRecord.is_duplicate.is_(False),
        )
    ).all()
    train_cut = payload.train_percent * 100
    validation_cut = train_cut + payload.validation_percent * 100
    buckets: dict[str, list[int]] = {"train": [], "validation": [], "test": []}
    for record_id, record_index in rows:
        bucket = _bucket(payload.seed, record_index)
        if bucket < train_cut:
            target = "train"
        elif bucket < validation_cut:
            target = "validation"
        else:
            target = "test"
        buckets[target].append(record_id)

    # Duplicate records stay unsplit and are excluded from every split.
    db.execute(
        update(DatasetRecord)
        .where(DatasetRecord.version_id == version.id, DatasetRecord.is_duplicate.is_(True))
        .values(split=None)
    )
    for target, ids in buckets.items():
        for start in range(0, len(ids), 1000):
            db.execute(
                update(DatasetRecord)
                .where(DatasetRecord.id.in_(ids[start : start + 1000]))
                .values(split=target)
            )

    counts = SplitCounts(
        train=len(buckets["train"]),
        validation=len(buckets["validation"]),
        test=len(buckets["test"]),
    )
    manifest = SplitManifest(
        algorithm=SPLIT_ALGORITHM,
        seed=payload.seed,
        ratios=SplitRatios(
            train=payload.train_percent,
            validation=payload.validation_percent,
            test=payload.test_percent,
        ),
        counts=counts,
        duplicates_excluded=True,
        source_sha256=version.sha256,
    )
    now = utcnow()
    version.split_manifest = manifest.model_dump(mode="json")
    version.split_created_at = now
    dataset.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.split_created",
        resource_type="dataset_version",
        resource_id=version.id,
        summary=(
            f"Created split for {dataset.name} {version.version}: "
            f"{counts.train:,} train, {counts.validation:,} validation, {counts.test:,} test."
        ),
        details={
            "dataset_id": dataset.id,
            "version": version.version,
            "seed": payload.seed,
            "ratios": manifest.ratios.model_dump(),
            "counts": counts.model_dump(),
        },
    )
    db.commit()
    db.refresh(version)
    return _version_response(
        version,
        {"train": counts.train, "validation": counts.validation, "test": counts.test},
    )

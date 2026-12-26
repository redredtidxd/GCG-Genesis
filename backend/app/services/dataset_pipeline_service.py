"""Dataset Pipeline API service: queue, history, cancel/resume, artifact inspection.

The worker module owns execution. This service owns ownership checks, config
validation against the selected tokenizer, durable queue records, and lease
reconciliation for stale workers.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.engine.data.pipeline import (
    PIPELINE_ALGORITHM,
    SHUFFLE_ALGORITHM,
    SPLIT_ALGORITHM,
    assign_split,
)
from app.engine.tokenizers import TokenizerAdapterError, TokenizerConfigError, get_adapter
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.tokenizer import Tokenizer
from app.schemas.dataset_pipeline import (
    DatasetPipelineArtifact,
    DatasetPipelineConfig,
    DatasetPipelineCreate,
    DatasetPipelineRunListResponse,
    DatasetPipelineRunResponse,
    PipelineSequenceListResponse,
    PipelineSequenceResponse,
    PipelineSplitStats,
)
from app.services import artifact_service, audit_service, tokenizer_service

ARTIFACT_FORMAT = "genesis.dataset.v1.jsonl"
ARTIFACT_MEDIA_TYPE = "application/x-ndjson"
ACTIVE_STATUSES = ("queued", "running", "cancelling", "interrupted")
STALE_ACTIVE_STATUSES = ("running", "cancelling")


def _get_dataset_version(
    db: Session, owner_id: str, dataset_id: str, version_id: str
) -> tuple[Dataset, DatasetVersion]:
    row = db.execute(
        select(Dataset, DatasetVersion)
        .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.id)
        .where(
            Dataset.id == dataset_id,
            Dataset.owner_id == owner_id,
            DatasetVersion.id == version_id,
        )
    ).first()
    if row is None:
        dataset = db.scalar(
            select(Dataset).where(Dataset.id == dataset_id, Dataset.owner_id == owner_id)
        )
        if dataset is None:
            raise AppError(status_code=404, code="dataset_not_found", message="Dataset not found.")
        raise AppError(
            status_code=404, code="dataset_version_not_found", message="Dataset version not found."
        )
    return row[0], row[1]


def _row_query():
    return (
        select(DatasetPipelineRun, Dataset, DatasetVersion, Tokenizer, Artifact)
        .join(DatasetVersion, DatasetVersion.id == DatasetPipelineRun.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .join(Tokenizer, Tokenizer.id == DatasetPipelineRun.tokenizer_id)
        .outerjoin(Artifact, Artifact.id == DatasetPipelineRun.artifact_id)
    )


def _response(
    run: DatasetPipelineRun,
    dataset: Dataset,
    version: DatasetVersion,
    tokenizer: Tokenizer,
    artifact: Artifact | None,
) -> DatasetPipelineRunResponse:
    if run.status == "completed":
        progress = 100.0
    elif run.selected_documents > 0:
        progress = round(min(100.0, (run.cursor_position / run.selected_documents) * 100.0), 1)
    else:
        progress = 0.0
    split_stats: dict[str, PipelineSplitStats] | None = None
    if run.split_stats:
        split_stats = {
            key: PipelineSplitStats.model_validate(value)
            for key, value in dict(run.split_stats).items()
        }
    artifact_response = None
    if artifact is not None and run.artifact_id:
        artifact_response = DatasetPipelineArtifact(
            id=artifact.id,
            format=run.artifact_format or ARTIFACT_FORMAT,
            filename=artifact.filename,
            sha256=artifact.sha256,
            size_bytes=artifact.size_bytes,
            media_type=artifact.media_type,
            created_at=artifact.created_at,
        )
    return DatasetPipelineRunResponse(
        id=run.id,
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        dataset_version=version.version,
        project_id=dataset.project_id,
        tokenizer_id=tokenizer.id,
        tokenizer_name=tokenizer.name,
        tokenizer_identifier=tokenizer.identifier,
        tokenizer_version=tokenizer.version,
        tokenizer_algorithm=tokenizer.algorithm,
        job_id=run.job_id,
        run_number=run.run_number,
        status=run.status,
        config_hash=run.config_hash,
        processing_config=dict(run.processing_config or {}),
        batch_size=run.batch_size,
        sequence_length=run.sequence_length,
        cursor=run.cursor_position,
        selected_documents=run.selected_documents,
        processed_documents=run.processed_documents,
        failed_documents=run.failed_documents,
        remaining_documents=run.remaining_documents,
        skipped_duplicate_documents=run.skipped_duplicate_documents,
        processed_batches=run.processed_batches,
        total_batches=run.total_batches,
        progress_percent=progress,
        sequence_count=run.sequence_count,
        total_tokens=run.total_tokens,
        total_padded_tokens=run.total_padded_tokens,
        split_stats=split_stats,
        artifact=artifact_response,
        result_metadata=dict(run.result_metadata) if run.result_metadata else None,
        error_code=run.error_code,
        error_message=run.error_message,
        cancel_requested=bool(run.cancel_requested),
        can_cancel=run.status in ACTIVE_STATUSES,
        can_resume=run.status in ("interrupted", "cancelled"),
        attempt_count=run.attempt_count,
        resumed_count=run.resumed_count,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        updated_at=run.updated_at,
    )


def _fetch_run_row(
    db: Session,
    owner_id: str,
    run_id: str,
    *,
    dataset_id: str | None = None,
    version_id: str | None = None,
):
    conditions = [
        DatasetPipelineRun.id == run_id,
        DatasetPipelineRun.owner_id == owner_id,
        Dataset.owner_id == owner_id,
        Tokenizer.owner_id == owner_id,
    ]
    if dataset_id is not None:
        conditions.append(Dataset.id == dataset_id)
    if version_id is not None:
        conditions.append(DatasetVersion.id == version_id)
    return db.execute(_row_query().where(*conditions)).first()


def _require_run_row(
    db: Session,
    owner_id: str,
    run_id: str,
    *,
    dataset_id: str | None = None,
    version_id: str | None = None,
):
    row = _fetch_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    if row is None:
        raise AppError(
            status_code=404,
            code="dataset_pipeline_not_found",
            message="Pipeline run not found.",
        )
    return row


def _validation_error(field_name: str, message: str, *, code: str = "validation_error") -> AppError:
    return AppError(
        status_code=422,
        code=code,
        message=message,
        fields=[field_error(field_name, message)],
    )


def _resolve_special_ids(encoder: Any, config: DatasetPipelineConfig) -> dict[str, int | None]:
    """Resolve configured special tokens against the real tokenizer vocabulary."""

    checks: list[tuple[str, str, str]] = []
    if config.add_bos and config.bos_token:
        checks.append(("bos", "bos_token", config.bos_token))
    if config.add_eos and config.eos_token:
        checks.append(("eos", "eos_token", config.eos_token))
    if config.padding == "max_length" and config.pad_token:
        checks.append(("pad", "pad_token", config.pad_token))
    if config.packing and config.document_separator == "eos" and config.eos_token:
        if not any(key == "eos" for key, _, _ in checks):
            checks.append(("eos", "eos_token", config.eos_token))

    ids: dict[str, int | None] = {"bos": None, "eos": None, "pad": None, "sep": None}
    errors: list[dict[str, str]] = []
    for key, field_name, token in checks:
        token_id = encoder.token_to_id(token)
        if token_id is None:
            errors.append(
                field_error(
                    f"config.{field_name}",
                    f"Token '{token}' does not exist in the selected tokenizer version.",
                )
            )
        else:
            ids[key] = int(token_id)
    if errors:
        raise AppError(
            status_code=422,
            code="pipeline_token_not_found",
            message="One or more configured special tokens do not exist in the selected tokenizer.",
            fields=errors,
        )
    if config.packing and config.document_separator == "eos":
        ids["sep"] = ids["eos"]
    return ids


def verified_tokenizer_encoder(db: Session, owner_id: str, tokenizer: Tokenizer):
    """Read the tokenizer artifact with checksum verification and open a batch encoder."""

    data = tokenizer_service.read_verified_tokenizer_artifact(db, owner_id, tokenizer)
    adapter = get_adapter(tokenizer.algorithm)
    try:
        encoder = adapter.open_batch_encoder(data)
    except TokenizerConfigError as exc:
        raise AppError(
            status_code=422,
            code="tokenizer_runtime_unavailable",
            message=str(exc),
        ) from None
    except TokenizerAdapterError as exc:
        raise AppError(
            status_code=409,
            code="tokenizer_artifact_corrupted",
            message=str(exc),
        ) from None
    return encoder


def reconcile_stale_runs(db: Session) -> int:
    """Mark expired leases interrupted, or cancelled when cancellation was requested."""

    now = utcnow()
    rows = db.scalars(
        select(DatasetPipelineRun).where(
            DatasetPipelineRun.status.in_(STALE_ACTIVE_STATUSES),
            or_(
                DatasetPipelineRun.lease_expires_at.is_(None),
                DatasetPipelineRun.lease_expires_at < now,
            ),
        )
    ).all()
    changed = 0
    for run in rows:
        job = db.get(Job, run.job_id)
        version = db.get(DatasetVersion, run.dataset_version_id)
        if run.cancel_requested:
            run.status = "cancelled"
            run.finished_at = now
            run.error_code = None
            run.error_message = None
            if job is not None:
                job.state = "cancelled"
                job.finished_at = now
                job.error_code = None
                job.error_message = None
            action = "dataset.pipeline_cancelled"
            summary = (
                f"Cancelled pipeline run {run.run_number} after its worker lease expired while cancellation was requested."
            )
        else:
            run.status = "interrupted"
            run.error_code = "pipeline_lease_expired"
            run.error_message = (
                "The worker lease expired. The run can be resumed from its saved cursor."
            )
            if job is not None:
                job.state = "interrupted"
                job.error_code = run.error_code
                job.error_message = run.error_message
                job.finished_at = None
            action = "dataset.pipeline_interrupted"
            summary = (
                f"Marked pipeline run {run.run_number} interrupted after its worker lease expired."
            )
        run.lease_owner = None
        run.lease_expires_at = None
        run.updated_at = now
        audit_service.record(
            db,
            owner_id=run.owner_id,
            actor_id=run.owner_id,
            action=action,
            resource_type="dataset_version",
            resource_id=run.dataset_version_id,
            summary=summary,
            details={
                "pipeline_run_id": run.id,
                "status": run.status,
                "cursor": run.cursor_position,
                "dataset_version": version.version if version is not None else None,
                "job_id": run.job_id,
            },
        )
        changed += 1
    if changed:
        db.commit()
    return changed


def list_runs(
    db: Session, owner_id: str, dataset_id: str, version_id: str
) -> DatasetPipelineRunListResponse:
    _get_dataset_version(db, owner_id, dataset_id, version_id)
    reconcile_stale_runs(db)
    rows = db.execute(
        _row_query()
        .where(
            DatasetPipelineRun.dataset_version_id == version_id,
            DatasetPipelineRun.owner_id == owner_id,
            Dataset.owner_id == owner_id,
            Tokenizer.owner_id == owner_id,
        )
        .order_by(DatasetPipelineRun.created_at.desc(), DatasetPipelineRun.id.desc())
    ).all()
    items = [_response(*row) for row in rows]
    return DatasetPipelineRunListResponse(items=items, total=len(items))


def get_run(
    db: Session, owner_id: str, dataset_id: str, version_id: str, run_id: str
) -> DatasetPipelineRunResponse:
    _get_dataset_version(db, owner_id, dataset_id, version_id)
    reconcile_stale_runs(db)
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    return _response(*row)


def get_run_response(db: Session, owner_id: str, run_id: str) -> DatasetPipelineRunResponse:
    reconcile_stale_runs(db)
    row = _require_run_row(db, owner_id, run_id)
    return _response(*row)


def create_run(
    db: Session,
    owner_id: str,
    actor_id: str,
    dataset_id: str,
    version_id: str,
    payload: DatasetPipelineCreate,
) -> tuple[DatasetPipelineRunResponse, str]:
    dataset, version = _get_dataset_version(db, owner_id, dataset_id, version_id)
    if dataset.status == "archived":
        raise AppError(
            status_code=409,
            code="dataset_archived",
            message="This dataset is archived. Restore it before starting a pipeline run.",
        )
    tokenizer = db.scalar(
        select(Tokenizer).where(
            Tokenizer.id == payload.tokenizer_id, Tokenizer.owner_id == owner_id
        )
    )
    if tokenizer is None:
        raise AppError(status_code=404, code="tokenizer_not_found", message="Tokenizer not found.")
    if tokenizer.project_id != dataset.project_id:
        message = "The tokenizer version belongs to a different project than the dataset."
        raise AppError(
            status_code=422,
            code="tokenizer_project_mismatch",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    if tokenizer.status != "ready":
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="The tokenizer version is not ready. Choose a ready tokenizer version.",
        )

    config = payload.config
    if config.duplicate_policy == "fail" and version.duplicate_count > 0:
        raise _validation_error(
            "config.duplicate_policy",
            f"This dataset version has {version.duplicate_count} duplicate record(s). Choose exclude or include, or use another version.",
        )
    estimated_selected = (
        version.record_count - version.duplicate_count
        if config.duplicate_policy == "exclude"
        else version.record_count
    )
    if estimated_selected <= 0:
        raise _validation_error(
            "config.duplicate_policy",
            "No documents remain for this configuration. The dataset version is empty or all records are duplicates.",
        )

    try:
        encoder = verified_tokenizer_encoder(db, owner_id, tokenizer)
        _resolve_special_ids(encoder, config)
    except AppError:
        raise

    config_payload = config.model_dump(mode="json")
    snapshot = {
        "algorithm": PIPELINE_ALGORITHM,
        "split_algorithm": SPLIT_ALGORITHM,
        "shuffle_algorithm": SHUFFLE_ALGORITHM,
        "dataset": {
            "dataset_id": dataset.id,
            "dataset_version_id": version.id,
            "version": version.version,
            "source_sha256": version.sha256,
            "record_count": version.record_count,
            "duplicate_count": version.duplicate_count,
        },
        "tokenizer": {
            "id": tokenizer.id,
            "name": tokenizer.name,
            "identifier": tokenizer.identifier,
            "version": tokenizer.version,
            "algorithm": tokenizer.algorithm,
            "artifact_sha256": tokenizer.artifact_sha256,
        },
        "config": config_payload,
    }
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    config_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    existing_active = db.scalar(
        select(DatasetPipelineRun.id).where(
            DatasetPipelineRun.dataset_version_id == version.id,
            DatasetPipelineRun.tokenizer_id == tokenizer.id,
            DatasetPipelineRun.config_hash == config_hash,
            DatasetPipelineRun.status.in_(ACTIVE_STATUSES),
        )
    )
    if existing_active is not None:
        raise AppError(
            status_code=409,
            code="dataset_pipeline_exists",
            message="An active pipeline run already uses this dataset version, tokenizer version, and configuration.",
            fields=[
                field_error(
                    "config",
                    "Wait for the active run to finish, or cancel it before queueing the same configuration.",
                )
            ],
        )

    existing_runs = int(
        db.scalar(
            select(func.count(DatasetPipelineRun.id)).where(
                DatasetPipelineRun.dataset_version_id == version.id
            )
        )
        or 0
    )
    run_number = existing_runs + 1
    now = utcnow()
    run_id = new_id()
    job_id = new_id()
    job = Job(
        id=job_id,
        owner_id=owner_id,
        project_id=dataset.project_id,
        kind="dataset.pipeline",
        title=(
            f"Prepare {dataset.identifier} {version.version} with "
            f"{tokenizer.identifier} {tokenizer.version}"
        )[:160],
        state="queued",
        params={
            "pipeline_run_id": run_id,
            "dataset_version_id": version.id,
            "tokenizer_id": tokenizer.id,
            "config_hash": config_hash,
        },
        created_at=now,
    )
    run = DatasetPipelineRun(
        id=run_id,
        owner_id=owner_id,
        project_id=dataset.project_id,
        dataset_version_id=version.id,
        tokenizer_id=tokenizer.id,
        job_id=job_id,
        run_number=run_number,
        status="queued",
        config_hash=config_hash,
        processing_config=snapshot,
        batch_size=config.batch_size,
        sequence_length=config.sequence_length,
        cursor_position=0,
        index_built=False,
        cursor_state=None,
        selected_documents=0,
        processed_documents=0,
        failed_documents=0,
        remaining_documents=0,
        skipped_duplicate_documents=0,
        processed_batches=0,
        attempt_count=0,
        resumed_count=0,
        cancel_requested=False,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    db.flush()
    db.add(run)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.pipeline_queued",
        resource_type="dataset_version",
        resource_id=version.id,
        summary=(
            f"Queued pipeline run {run_number} for {dataset.name} {version.version} "
            f"with tokenizer {tokenizer.name} {tokenizer.version}."
        ),
        details={
            "pipeline_run_id": run_id,
            "job_id": job_id,
            "dataset_id": dataset.id,
            "tokenizer_id": tokenizer.id,
            "run_number": run_number,
            "config_hash": config_hash,
            "batch_size": config.batch_size,
            "sequence_length": config.sequence_length,
            "packing": config.packing,
            "shuffle": config.shuffle,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            status_code=409,
            code="dataset_pipeline_exists",
            message="A conflicting pipeline run was created concurrently. Refresh the history and try again.",
        ) from None
    row = _require_run_row(db, owner_id, run_id)
    return _response(*row), run_id


def cancel_run(
    db: Session, owner_id: str, actor_id: str, dataset_id: str, version_id: str, run_id: str
) -> DatasetPipelineRunResponse:
    _get_dataset_version(db, owner_id, dataset_id, version_id)
    reconcile_stale_runs(db)
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    run, dataset, version, tokenizer, artifact = row
    now = utcnow()
    if run.status in ("completed", "failed", "cancelled"):
        raise AppError(
            status_code=409,
            code="pipeline_not_cancellable",
            message="This pipeline run is already finished and cannot be cancelled.",
        )
    if run.status == "cancelling":
        return _response(run, dataset, version, tokenizer, artifact)
    if run.status in ("queued", "interrupted"):
        previous = run.status
        run.status = "cancelled"
        run.cancel_requested = True
        run.cancel_requested_at = run.cancel_requested_at or now
        run.finished_at = now
        run.lease_owner = None
        run.lease_expires_at = None
        run.error_code = None
        run.error_message = None
        run.updated_at = now
        job = db.get(Job, run.job_id)
        if job is not None:
            job.state = "cancelled"
            job.error_code = None
            job.error_message = None
            job.finished_at = now
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="dataset.pipeline_cancelled",
            resource_type="dataset_version",
            resource_id=version.id,
            summary=f"Cancelled pipeline run {run.run_number} for {dataset.name} {version.version}.",
            details={
                "pipeline_run_id": run.id,
                "previous_status": previous,
                "job_id": run.job_id,
                "cursor": run.cursor_position,
            },
        )
        db.commit()
        row = _require_run_row(
            db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
        )
        return _response(*row)

    run.status = "cancelling"
    run.cancel_requested = True
    run.cancel_requested_at = now
    run.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.pipeline_cancel_requested",
        resource_type="dataset_version",
        resource_id=version.id,
        summary=f"Requested cancellation of pipeline run {run.run_number} for {dataset.name} {version.version}.",
        details={
            "pipeline_run_id": run.id,
            "job_id": run.job_id,
            "cursor": run.cursor_position,
        },
    )
    db.commit()
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    return _response(*row)


def resume_run(
    db: Session,
    owner_id: str,
    actor_id: str,
    dataset_id: str,
    version_id: str,
    run_id: str,
) -> tuple[DatasetPipelineRunResponse, str]:
    dataset_check, version_check = _get_dataset_version(db, owner_id, dataset_id, version_id)
    reconcile_stale_runs(db)
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    run, dataset, version, tokenizer, artifact = row
    if run.status not in ("interrupted", "cancelled"):
        raise AppError(
            status_code=409,
            code="pipeline_not_resumable",
            message="Only interrupted or cancelled pipeline runs can be resumed.",
        )
    if dataset_check.status == "archived":
        raise AppError(
            status_code=409,
            code="dataset_archived",
            message="This dataset is archived. Restore it before resuming a pipeline run.",
        )
    if tokenizer.status != "ready":
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="The tokenizer version is not ready. Choose a ready tokenizer version.",
        )
    now = utcnow()
    previous = run.status
    run.status = "queued"
    run.cancel_requested = False
    run.cancel_requested_at = None
    run.error_code = None
    run.error_message = None
    run.finished_at = None
    run.lease_owner = None
    run.lease_expires_at = None
    run.resumed_count = (run.resumed_count or 0) + 1
    run.updated_at = now
    job = db.get(Job, run.job_id)
    if job is not None:
        job.state = "queued"
        job.error_code = None
        job.error_message = None
        job.finished_at = None
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.pipeline_resumed",
        resource_type="dataset_version",
        resource_id=version.id,
        summary=(
            f"Resumed pipeline run {run.run_number} for {dataset.name} {version.version} "
            f"from cursor {run.cursor_position}."
        ),
        details={
            "pipeline_run_id": run.id,
            "previous_status": previous,
            "job_id": run.job_id,
            "cursor": run.cursor_position,
            "resumed_count": run.resumed_count,
        },
    )
    db.commit()
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    return _response(*row), run_id


def inspect_sequences(
    db: Session,
    owner_id: str,
    dataset_id: str,
    version_id: str,
    run_id: str,
    *,
    split: str | None = None,
    limit: int = 10,
    offset: int = 0,
) -> PipelineSequenceListResponse:
    _get_dataset_version(db, owner_id, dataset_id, version_id)
    row = _require_run_row(
        db, owner_id, run_id, dataset_id=dataset_id, version_id=version_id
    )
    run, _dataset, _version, _tokenizer, artifact = row
    if run.status != "completed" or artifact is None:
        raise AppError(
            status_code=409,
            code="dataset_pipeline_not_complete",
            message="Sequences are available only after a pipeline run completes.",
        )
    store = artifact_service.get_store()
    try:
        path = store.path_for(artifact.storage_key)
    except ValueError:
        raise AppError(
            status_code=409,
            code="dataset_pipeline_artifact_corrupted",
            message="The pipeline artifact storage key is invalid.",
        ) from None
    if (
        artifact.kind != "dataset_pipeline"
        or artifact.sha256 != (run.artifact_sha256 or "")
        or not path.is_file()
        or path.stat().st_size != artifact.size_bytes
    ):
        raise AppError(
            status_code=409,
            code="dataset_pipeline_artifact_corrupted",
            message="The pipeline artifact is missing or does not match its stored metadata.",
        )

    limit = max(1, min(limit, 50))
    offset = max(0, offset)
    digest = hashlib.sha256()
    total = 0
    items: list[PipelineSequenceResponse] = []
    try:
        with open(path, "rb") as handle:
            for raw_line in handle:
                digest.update(raw_line)
                if not raw_line.strip():
                    continue
                payload = json.loads(raw_line.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("sequence line is not an object")
                seq_split = payload.get("split")
                if seq_split not in ("train", "validation", "test"):
                    raise ValueError("sequence split is invalid")
                input_ids = payload.get("input_ids")
                attention_mask = payload.get("attention_mask")
                document_ids = payload.get("document_ids")
                if (
                    not isinstance(input_ids, list)
                    or not all(isinstance(value, int) for value in input_ids)
                    or not isinstance(attention_mask, list)
                    or len(attention_mask) != len(input_ids)
                    or not all(isinstance(value, int) for value in attention_mask)
                    or not isinstance(document_ids, list)
                    or not all(isinstance(value, int) for value in document_ids)
                ):
                    raise ValueError("sequence payload is invalid")
                sequence_index = int(payload["sequence_index"])
                token_count = int(payload["token_count"])
                padded_tokens = int(payload["padded_tokens"])
                truncated = bool(payload.get("truncated", False))
                if split is not None and seq_split != split:
                    continue
                if offset <= total < offset + limit:
                    items.append(
                        PipelineSequenceResponse(
                            sequence_index=sequence_index,
                            split=seq_split,
                            document_ids=document_ids,
                            input_ids=input_ids,
                            attention_mask=attention_mask,
                            token_count=token_count,
                            padded_tokens=padded_tokens,
                            truncated=truncated,
                        )
                    )
                total += 1
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        raise AppError(
            status_code=409,
            code="dataset_pipeline_artifact_corrupted",
            message="The pipeline artifact could not be parsed as valid sequence JSONL.",
        ) from None
    if digest.hexdigest() != artifact.sha256:
        raise AppError(
            status_code=409,
            code="dataset_pipeline_artifact_corrupted",
            message="The pipeline artifact checksum does not match its stored SHA-256.",
        )
    return PipelineSequenceListResponse(
        run_id=run.id,
        artifact_sha256=artifact.sha256,
        artifact_format=run.artifact_format or ARTIFACT_FORMAT,
        checksum_valid=True,
        split=split,  # type: ignore[arg-type]
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )

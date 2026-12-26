"""Lease-based streaming worker for Dataset Pipeline runs.

The same execution code is used by the optional inline FastAPI background task
and by the standalone durable worker (``python -m app.worker``). Runs claim an
exclusive lease, persist a cursor and exact data-file offset after every batch,
and can be recovered, cancelled, or resumed without loading the dataset or the
output artifact into memory.
"""

from __future__ import annotations

import json
import math
import os
import struct
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import utcnow
from app.engine.data import pipeline as core
from app.engine.tokenizers import TokenizerAdapterError
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.tokenizer import Tokenizer
from app.schemas.dataset_pipeline import DatasetPipelineConfig
from app.services import artifact_service, audit_service
from app.services import dataset_pipeline_service as pipeline_service
from app.services.dataset_pipeline_service import ARTIFACT_FORMAT, ARTIFACT_MEDIA_TYPE

SPLITS = ("train", "validation", "test")


class _RunCancelled(Exception):
    """Raised during index preparation when cancellation is requested."""


def _factory_for_bind(bind=None):
    if bind is None:
        from app.db.session import SessionLocal

        return SessionLocal
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


def _safe_message(exc: BaseException, limit: int = 300) -> str:
    if isinstance(exc, AppError):
        return exc.message[:limit]
    if isinstance(exc, TokenizerAdapterError):
        return str(exc)[:limit]
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return message[:limit]


def _empty_split_stats() -> dict[str, dict[str, int]]:
    return {
        split: {
            "documents": 0,
            "sequences": 0,
            "tokens": 0,
            "padded_tokens": 0,
            "truncated_documents": 0,
        }
        for split in SPLITS
    }


def _normalize_split_stats(value: Any) -> dict[str, dict[str, int]]:
    stats = _empty_split_stats()
    if isinstance(value, dict):
        for split in SPLITS:
            incoming = value.get(split)
            if isinstance(incoming, dict):
                for key in stats[split]:
                    stats[split][key] = int(incoming.get(key) or 0)
    return stats


def _base_metadata(config: DatasetPipelineConfig, snapshot: dict) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "algorithm": core.PIPELINE_ALGORITHM,
        "format": ARTIFACT_FORMAT,
        "split_algorithm": core.SPLIT_ALGORITHM,
        "shuffle_algorithm": core.SHUFFLE_ALGORITHM,
        "split": {
            "seed": config.seed,
            "ratios": {
                "train": config.train_percent,
                "validation": config.validation_percent,
                "test": config.test_percent,
            },
        },
        "shuffle": (
            {
                "enabled": True,
                "seed": config.shuffle_seed,
                "algorithm": core.SHUFFLE_ALGORITHM,
            }
            if config.shuffle
            else {"enabled": False, "algorithm": "source-order"}
        ),
        "outcomes": {
            "empty_documents": 0,
            "invalid_documents": 0,
            "tokenization_failures": 0,
            "overlong_skipped": 0,
        },
        "reproducibility": {
            "config_hash": snapshot.get("config_hash"),
            "dataset_source_sha256": (snapshot.get("dataset") or {}).get("source_sha256"),
            "tokenizer_artifact_sha256": (snapshot.get("tokenizer") or {}).get("artifact_sha256"),
        },
        "sequence_options": {
            "sequence_length": config.sequence_length,
            "packing": config.packing,
            "document_separator": config.document_separator,
            "truncation": config.truncation,
            "padding": config.padding,
            "add_bos": config.add_bos,
            "add_eos": config.add_eos,
        },
    }
    return meta


def _write_at_offset(path: Path, offset: int, payload: bytes) -> None:
    """Write batch bytes at the persisted offset so retries overwrite, never duplicate."""

    with open(path, "r+b") as handle:
        handle.seek(offset)
        if payload:
            handle.write(payload)
        handle.truncate(offset + len(payload))
        handle.flush()
        os.fsync(handle.fileno())


def _fresh_state(db: Session, run_id: str):
    row = db.execute(
        select(
            DatasetPipelineRun.status,
            DatasetPipelineRun.cancel_requested,
            DatasetPipelineRun.lease_owner,
            DatasetPipelineRun.cursor_position,
        ).where(DatasetPipelineRun.id == run_id)
    ).first()
    return row


def _check_worker(db: Session, run_id: str, worker_id: str) -> str:
    """Return ``ok``, ``cancelled``, ``lease_lost``, or ``missing``."""

    db.rollback()
    row = _fresh_state(db, run_id)
    if row is None:
        return "missing"
    status, cancel_requested, lease_owner, _cursor = row
    if cancel_requested or status == "cancelling":
        return "cancelled"
    if status != "running" or lease_owner != worker_id:
        return "lease_lost"
    return "ok"


def _acquire_guard(db: Session, run_id: str, worker_id: str, now) -> str:
    """Renew the lease with an ownership guard and start the write transaction.

    Returns ``ok``, ``cancelled``, or ``lease_lost``. The caller must keep the
    transaction open until its progress/artifact commit, or roll back without
    writing output bytes.
    """

    lease_until = now + timedelta(seconds=get_settings().pipeline_lease_seconds)
    result = db.execute(
        update(DatasetPipelineRun)
        .where(
            DatasetPipelineRun.id == run_id,
            DatasetPipelineRun.lease_owner == worker_id,
            DatasetPipelineRun.status.in_(("running", "cancelling")),
            DatasetPipelineRun.cancel_requested.is_(False),
        )
        .values(lease_expires_at=lease_until, heartbeat_at=now, updated_at=now)
    )
    if result.rowcount == 1:
        return "ok"
    db.rollback()
    db.expire_all()
    row = _fresh_state(db, run_id)
    if row is None:
        return "lease_lost"
    status, cancel_requested, _lease_owner, _cursor = row
    if cancel_requested or status == "cancelling":
        return "cancelled"
    return "lease_lost"


def claim_run(db: Session, run_id: str | None, *, worker_id: str) -> DatasetPipelineRun | None:
    """Atomically acquire a queued/interrupted run with a fresh lease."""

    pipeline_service.reconcile_stale_runs(db)
    now = utcnow()
    lease_until = now + timedelta(seconds=get_settings().pipeline_lease_seconds)
    statement = select(
        DatasetPipelineRun.id,
        DatasetPipelineRun.job_id,
        DatasetPipelineRun.status,
    ).where(DatasetPipelineRun.status.in_(("queued", "interrupted")))
    if run_id is not None:
        statement = statement.where(DatasetPipelineRun.id == run_id)
    else:
        statement = statement.order_by(
            DatasetPipelineRun.created_at.asc(), DatasetPipelineRun.id.asc()
        ).limit(25)
    candidates = db.execute(statement).all()
    for candidate_id, job_id, previous_status in candidates:
        result = db.execute(
            update(DatasetPipelineRun)
            .where(
                DatasetPipelineRun.id == candidate_id,
                DatasetPipelineRun.status == previous_status,
            )
            .values(
                status="running",
                lease_owner=worker_id,
                lease_expires_at=lease_until,
                heartbeat_at=now,
                attempt_count=DatasetPipelineRun.attempt_count + 1,
                resumed_count=DatasetPipelineRun.resumed_count
                + (1 if previous_status == "interrupted" else 0),
                started_at=func.coalesce(DatasetPipelineRun.started_at, now),
                error_code=None,
                error_message=None,
                updated_at=now,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            continue
        job = db.get(Job, job_id)
        if job is not None:
            job.state = "running"
            if job.started_at is None:
                job.started_at = now
            job.error_code = None
            job.error_message = None
            job.finished_at = None
        db.commit()
        db.expire_all()
        return db.get(DatasetPipelineRun, candidate_id)
    return None


def _finalize_cancelled(db: Session, run_id: str) -> str:
    db.rollback()
    run = db.get(DatasetPipelineRun, run_id)
    if run is None:
        return "missing"
    if run.status == "cancelled":
        return "cancelled"
    if run.status in ("completed", "failed"):
        return run.status
    now = utcnow()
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
    version = db.get(DatasetVersion, run.dataset_version_id)
    dataset = db.get(Dataset, version.dataset_id) if version is not None else None
    audit_service.record(
        db,
        owner_id=run.owner_id,
        actor_id=run.owner_id,
        action="dataset.pipeline_cancelled",
        resource_type="dataset_version",
        resource_id=run.dataset_version_id,
        summary=(
            f"Cancelled pipeline run {run.run_number} for "
            f"{dataset.name if dataset is not None else 'dataset'} "
            f"{version.version if version is not None else ''} at cursor {run.cursor_position}."
        ).strip(),
        details={
            "pipeline_run_id": run.id,
            "job_id": run.job_id,
            "dataset_id": dataset.id if dataset is not None else None,
            "cursor": run.cursor_position,
            "status": "cancelled",
        },
    )
    db.commit()
    return "cancelled"


def _fail_run(db: Session, run_id: str, code: str, message: str) -> None:
    db.rollback()
    run = db.get(DatasetPipelineRun, run_id)
    if run is None:
        return
    if run.status in ("completed", "cancelled"):
        return
    now = utcnow()
    run.status = "failed"
    run.error_code = code[:64]
    run.error_message = message[:300]
    run.finished_at = now
    run.lease_owner = None
    run.lease_expires_at = None
    run.updated_at = now
    job = db.get(Job, run.job_id)
    if job is not None:
        job.state = "failed"
        job.error_code = run.error_code
        job.error_message = run.error_message
        job.finished_at = now
    version = db.get(DatasetVersion, run.dataset_version_id)
    dataset = db.get(Dataset, version.dataset_id) if version is not None else None
    audit_service.record(
        db,
        owner_id=run.owner_id,
        actor_id=run.owner_id,
        action="dataset.pipeline_failed",
        resource_type="dataset_version",
        resource_id=run.dataset_version_id,
        summary=(
            f"Pipeline run {run.run_number} failed for "
            f"{dataset.name if dataset is not None else 'dataset'}: {message[:180]}"
        ),
        details={
            "pipeline_run_id": run.id,
            "job_id": run.job_id,
            "dataset_id": dataset.id if dataset is not None else None,
            "error_code": run.error_code,
            "cursor": run.cursor_position,
        },
    )
    db.commit()
    artifact_service.remove_pipeline_staging([run_id])


def process_claimed_run(
    db: Session,
    run: DatasetPipelineRun,
    *,
    worker_id: str,
    max_batches: int | None = None,
) -> str:
    """Execute or continue a claimed run. Returns a terminal/pause marker."""

    run_id = run.id
    owner_id = run.owner_id
    store = artifact_service.get_store()
    staging = store.staging_dir(run_id)
    index_path = staging / "docs.idx"
    data_path = staging / "sequences.jsonl"
    try:
        snapshot = dict(run.processing_config or {})
        config_model = DatasetPipelineConfig.model_validate(snapshot.get("config") or {})
        config = config_model.model_dump(mode="json")
        version = db.get(DatasetVersion, run.dataset_version_id)
        dataset = db.get(Dataset, version.dataset_id) if version is not None else None
        tokenizer = db.get(Tokenizer, run.tokenizer_id)
        if version is None or dataset is None or tokenizer is None:
            raise core.PipelineDocumentError(
                "pipeline_source_missing", "The dataset version or tokenizer no longer exists."
            )
        encoder = pipeline_service.verified_tokenizer_encoder(db, owner_id, tokenizer)
        special_ids = pipeline_service._resolve_special_ids(encoder, config_model)
        snapshot["config_hash"] = run.config_hash

        check = _check_worker(db, run_id, worker_id)
        if check == "cancelled":
            return _finalize_cancelled(db, run_id)
        if check == "lease_lost":
            return "lease_lost"
        if check == "missing":
            return "missing"

        policy = config_model.duplicate_policy
        batch_size = config_model.batch_size
        shuffle_enabled = bool(config_model.shuffle)

        # ---- Preparation pass: stream records, handle duplicates, write compact index ----
        if not run.index_built:
            store.remove_staging(run_id)
            staging.mkdir(parents=True, exist_ok=True)
            with open(data_path, "wb"):
                pass
            tmp_index = staging / "docs.idx.tmp"
            selected = 0
            skipped_dups = 0
            last_index = -1
            with open(tmp_index, "wb") as handle:
                while True:
                    rows = db.execute(
                        select(
                            DatasetRecord.record_index, DatasetRecord.is_duplicate
                        )
                        .where(
                            DatasetRecord.version_id == run.dataset_version_id,
                            DatasetRecord.record_index > last_index,
                        )
                        .order_by(DatasetRecord.record_index.asc())
                        .limit(1000)
                    ).all()
                    if not rows:
                        break
                    for record_index, is_duplicate in rows:
                        if is_duplicate:
                            skipped_dups += 1
                            if policy == "fail":
                                raise core.PipelineDocumentError(
                                    "pipeline_duplicate_document",
                                    f"Document {record_index} is a duplicate and duplicate_policy is fail.",
                                )
                            if policy == "exclude":
                                continue
                        handle.write(struct.pack("<Q", int(record_index)))
                        selected += 1
                    last_index = int(rows[-1][0])
                    db.rollback()
                    cancel = db.scalar(
                        select(DatasetPipelineRun.cancel_requested).where(
                            DatasetPipelineRun.id == run_id
                        )
                    )
                    if cancel:
                        raise _RunCancelled
                handle.flush()
                os.fsync(handle.fileno())
            if selected == 0:
                raise core.PipelineDocumentError(
                    "pipeline_empty_corpus", "No documents remain after duplicate handling."
                )
            tmp_index.replace(index_path)
            total_batches = math.ceil(selected / batch_size)
            now = utcnow()
            lease_until = now + timedelta(seconds=get_settings().pipeline_lease_seconds)
            metadata = _base_metadata(config_model, snapshot)
            guard = db.execute(
                update(DatasetPipelineRun)
                .where(
                    DatasetPipelineRun.id == run_id,
                    DatasetPipelineRun.lease_owner == worker_id,
                    DatasetPipelineRun.status.in_(("running", "cancelling")),
                    DatasetPipelineRun.cancel_requested.is_(False),
                )
                .values(
                    index_built=True,
                    selected_documents=selected,
                    remaining_documents=selected,
                    skipped_duplicate_documents=skipped_dups,
                    total_batches=total_batches,
                    cursor_position=0,
                    cursor_state={"pending": None, "next_sequence_index": 0, "data_offset": 0},
                    processed_documents=0,
                    failed_documents=0,
                    processed_batches=0,
                    sequence_count=0,
                    total_tokens=0,
                    total_padded_tokens=0,
                    split_stats=_empty_split_stats(),
                    result_metadata=metadata,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    updated_at=now,
                )
            )
            if guard.rowcount != 1:
                db.rollback()
                check = _check_worker(db, run_id, worker_id)
                if check == "cancelled":
                    store.remove_staging(run_id)
                    return _finalize_cancelled(db, run_id)
                return "lease_lost"
            db.commit()
            db.expire_all()
            run = db.get(DatasetPipelineRun, run_id)
            if run is None:
                return "missing"
        elif not index_path.is_file() or not data_path.is_file():
            raise core.PipelineDocumentError(
                "pipeline_staging_missing",
                "The saved staging files are missing. Cancel this run and start a new one.",
            )

        state = dict(run.cursor_state or {})
        pending = state.get("pending")
        next_sequence_index = int(state.get("next_sequence_index", 0))
        data_offset = int(state.get("data_offset", 0))
        selected = int(run.selected_documents)
        processed_total = int(run.processed_documents)
        failed_total = int(run.failed_documents)
        batches_total = int(run.processed_batches)
        split_stats = _normalize_split_stats(run.split_stats)
        metadata = dict(run.result_metadata or _base_metadata(config_model, snapshot))
        outcomes = dict(metadata.get("outcomes") or {})
        for key in ("empty_documents", "invalid_documents", "tokenization_failures", "overlong_skipped"):
            outcomes[key] = int(outcomes.get(key) or 0)
        metadata["outcomes"] = outcomes

        if shuffle_enabled and selected > 1:
            shuffle_a, shuffle_b = core.shuffle_params(config_model.shuffle_seed, selected)
        else:
            shuffle_a, shuffle_b = 1, 0

        batches_this_call = 0
        while True:
            db.rollback()
            fresh = _fresh_state(db, run_id)
            if fresh is None:
                return "missing"
            fresh_status, fresh_cancel, fresh_owner, fresh_cursor = fresh
            if fresh_cancel or fresh_status == "cancelling":
                return _finalize_cancelled(db, run_id)
            if fresh_status != "running" or fresh_owner != worker_id:
                return "lease_lost"
            cursor = int(fresh_cursor)
            if cursor >= selected:
                break

            start = cursor
            end = min(start + batch_size, selected)
            record_indexes: list[int] = []
            with open(index_path, "rb") as index_file:
                for position in range(start, end):
                    ordinal = (
                        (shuffle_a * position + shuffle_b) % selected
                        if shuffle_enabled and selected > 1
                        else position
                    )
                    index_file.seek(ordinal * 8)
                    raw = index_file.read(8)
                    if len(raw) != 8:
                        raise core.PipelineDocumentError(
                            "pipeline_staging_corrupt",
                            "The staging document index is incomplete.",
                        )
                    record_indexes.append(struct.unpack("<Q", raw)[0])

            rows_map: dict[int, str] = {}
            for chunk_start in range(0, len(record_indexes), 400):
                chunk = record_indexes[chunk_start : chunk_start + 400]
                rows = db.execute(
                    select(DatasetRecord.record_index, DatasetRecord.text).where(
                        DatasetRecord.version_id == run.dataset_version_id,
                        DatasetRecord.record_index.in_(chunk),
                    )
                ).all()
                for record_index, text in rows:
                    rows_map[int(record_index)] = text
            for record_index in record_indexes:
                if record_index not in rows_map:
                    raise core.PipelineDocumentError(
                        "pipeline_document_missing",
                        f"Dataset document {record_index} no longer exists.",
                    )

            processed_delta = 0
            failed_delta = 0
            valid_docs: list[tuple[int, str, str]] = []
            for record_index in record_indexes:
                text = rows_map[record_index]
                split = core.assign_split(
                    config_model.seed,
                    record_index,
                    config_model.train_percent,
                    config_model.validation_percent,
                )
                normalized = core.normalize_document(
                    text,
                    normalization=config_model.normalization,
                    lowercase=config_model.lowercase,
                    collapse_whitespace=config_model.collapse_whitespace,
                )
                if normalized == "":
                    outcomes["empty_documents"] += 1
                    if config_model.empty_policy == "fail":
                        raise core.PipelineDocumentError(
                            "pipeline_empty_document",
                            f"Document {record_index} is empty after normalization and empty_policy is fail.",
                        )
                    failed_delta += 1
                    continue
                if core.is_invalid_document(normalized):
                    outcomes["invalid_documents"] += 1
                    if config_model.invalid_policy == "fail":
                        raise core.PipelineDocumentError(
                            "pipeline_invalid_document",
                            f"Document {record_index} contains invalid control characters and invalid_policy is fail.",
                        )
                    failed_delta += 1
                    continue
                valid_docs.append((record_index, split, normalized))

            encoded_pairs: list[tuple[int, str, list[int] | None]] = []
            if valid_docs:
                try:
                    batch_ids = encoder.encode_batch_ids([doc[2] for doc in valid_docs])
                    if len(batch_ids) != len(valid_docs):
                        raise ValueError("Tokenizer batch result count changed.")
                    encoded_pairs = [
                        (doc[0], doc[1], ids) for doc, ids in zip(valid_docs, batch_ids)
                    ]
                except Exception:
                    for record_index, split, normalized in valid_docs:
                        try:
                            ids = encoder.encode_batch_ids([normalized])[0]
                        except Exception:
                            ids = None
                        encoded_pairs.append((record_index, split, ids))

            assembler = core.SequenceAssembler(
                config,
                special_ids,
                pending=pending,
                next_index=next_sequence_index,
            )
            for record_index, split, ids in encoded_pairs:
                if ids is None:
                    outcomes["tokenization_failures"] += 1
                    if config_model.error_policy == "fail":
                        raise core.PipelineDocumentError(
                            "pipeline_tokenization_failed",
                            f"Document {record_index} could not be tokenized and error_policy is fail.",
                        )
                    failed_delta += 1
                    continue
                if not ids:
                    outcomes["empty_documents"] += 1
                    if config_model.empty_policy == "fail":
                        raise core.PipelineDocumentError(
                            "pipeline_empty_document",
                            f"Document {record_index} produced zero tokens and empty_policy is fail.",
                        )
                    failed_delta += 1
                    continue
                accepted = assembler.add_document(record_index, split, ids)
                if accepted:
                    processed_delta += 1
                    split_stats[split]["documents"] += 1
                    if assembler.last_truncated:
                        split_stats[split]["truncated_documents"] += 1
                else:
                    failed_delta += 1
                    if assembler.last_skip_reason == "overlong":
                        outcomes["overlong_skipped"] += 1

            for sequence in assembler.emitted:
                stats = split_stats[sequence["split"]]
                stats["sequences"] += 1
                stats["tokens"] += int(sequence["token_count"])
                stats["padded_tokens"] += int(sequence["padded_tokens"])
            sequence_total = sum(stats["sequences"] for stats in split_stats.values())
            token_total = sum(stats["tokens"] for stats in split_stats.values())
            padded_total = sum(stats["padded_tokens"] for stats in split_stats.values())
            processed_new = processed_total + processed_delta
            failed_new = failed_total + failed_delta
            new_state = assembler.state()
            new_state["data_offset"] = data_offset
            payload = b"".join(
                (
                    json.dumps(sequence, ensure_ascii=False, separators=(",", ":")) + "\n"
                ).encode("utf-8")
                for sequence in assembler.emitted
            )
            new_offset = data_offset + len(payload)

            db.rollback()
            now = utcnow()
            guard = _acquire_guard(db, run_id, worker_id, now)
            if guard == "cancelled":
                return _finalize_cancelled(db, run_id)
            if guard != "ok":
                return "lease_lost"
            lease_until = now + timedelta(seconds=get_settings().pipeline_lease_seconds)
            _write_at_offset(data_path, data_offset, payload)
            new_state["data_offset"] = new_offset
            result = db.execute(
                update(DatasetPipelineRun)
                .where(
                    DatasetPipelineRun.id == run_id,
                    DatasetPipelineRun.lease_owner == worker_id,
                    DatasetPipelineRun.status.in_(("running", "cancelling")),
                )
                .values(
                    cursor_position=end,
                    remaining_documents=selected - end,
                    processed_documents=processed_new,
                    failed_documents=failed_new,
                    processed_batches=batches_total + 1,
                    cursor_state=new_state,
                    sequence_count=sequence_total,
                    total_tokens=token_total,
                    total_padded_tokens=padded_total,
                    split_stats=split_stats,
                    result_metadata=metadata,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                db.rollback()
                return "lease_lost"
            db.commit()

            processed_total = processed_new
            failed_total = failed_new
            batches_total += 1
            data_offset = new_offset
            pending = new_state.get("pending")
            next_sequence_index = int(new_state.get("next_sequence_index", 0))
            batches_this_call += 1
            if max_batches is not None and batches_this_call >= max_batches and end < selected:
                return "paused"

        # ---- All documents are processed; flush an open packed sequence ----
        db.rollback()
        fresh = _fresh_state(db, run_id)
        if fresh is None:
            return "missing"
        fresh_status, fresh_cancel, fresh_owner, _cursor = fresh
        if fresh_cancel or fresh_status == "cancelling":
            return _finalize_cancelled(db, run_id)
        if fresh_status != "running" or fresh_owner != worker_id:
            return "lease_lost"

        if pending is not None:
            assembler = core.SequenceAssembler(
                config,
                special_ids,
                pending=pending,
                next_index=next_sequence_index,
            )
            assembler.flush_pending()
            for sequence in assembler.emitted:
                stats = split_stats[sequence["split"]]
                stats["sequences"] += 1
                stats["tokens"] += int(sequence["token_count"])
                stats["padded_tokens"] += int(sequence["padded_tokens"])
            sequence_total = sum(stats["sequences"] for stats in split_stats.values())
            token_total = sum(stats["tokens"] for stats in split_stats.values())
            padded_total = sum(stats["padded_tokens"] for stats in split_stats.values())
            payload = b"".join(
                (
                    json.dumps(sequence, ensure_ascii=False, separators=(",", ":")) + "\n"
                ).encode("utf-8")
                for sequence in assembler.emitted
            )
            new_state = assembler.state()
            new_offset = data_offset + len(payload)

            db.rollback()
            now = utcnow()
            guard = _acquire_guard(db, run_id, worker_id, now)
            if guard == "cancelled":
                return _finalize_cancelled(db, run_id)
            if guard != "ok":
                return "lease_lost"
            lease_until = now + timedelta(seconds=get_settings().pipeline_lease_seconds)
            _write_at_offset(data_path, data_offset, payload)
            new_state["data_offset"] = new_offset
            result = db.execute(
                update(DatasetPipelineRun)
                .where(
                    DatasetPipelineRun.id == run_id,
                    DatasetPipelineRun.lease_owner == worker_id,
                    DatasetPipelineRun.status.in_(("running", "cancelling")),
                )
                .values(
                    cursor_position=selected,
                    remaining_documents=0,
                    cursor_state=new_state,
                    sequence_count=sequence_total,
                    total_tokens=token_total,
                    total_padded_tokens=padded_total,
                    split_stats=split_stats,
                    result_metadata=metadata,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                db.rollback()
                return "lease_lost"
            db.commit()
            data_offset = new_offset
            pending = None
            next_sequence_index = int(new_state.get("next_sequence_index", 0))
        else:
            sequence_total = sum(stats["sequences"] for stats in split_stats.values())
            token_total = sum(stats["tokens"] for stats in split_stats.values())
            padded_total = sum(stats["padded_tokens"] for stats in split_stats.values())

        # ---- Finalize artifact and job in a guarded transaction ----
        check = _check_worker(db, run_id, worker_id)
        if check == "cancelled":
            return _finalize_cancelled(db, run_id)
        if check == "lease_lost":
            return "lease_lost"
        if check == "missing":
            return "missing"

        db.rollback()
        now = utcnow()
        guard = _acquire_guard(db, run_id, worker_id, now)
        if guard == "cancelled":
            return _finalize_cancelled(db, run_id)
        if guard != "ok":
            return "lease_lost"

        row = db.execute(
            select(DatasetPipelineRun, Dataset, DatasetVersion, Tokenizer)
            .join(DatasetVersion, DatasetVersion.id == DatasetPipelineRun.dataset_version_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .join(Tokenizer, Tokenizer.id == DatasetPipelineRun.tokenizer_id)
            .where(DatasetPipelineRun.id == run_id)
        ).first()
        if row is None:
            db.rollback()
            return "missing"
        run_row, dataset_row, version_row, tokenizer_row = row
        metadata = dict(metadata)
        metadata["counts"] = {
            "selected_documents": selected,
            "processed_documents": processed_total,
            "failed_documents": failed_total,
            "remaining_documents": 0,
            "sequence_count": sequence_total,
            "total_tokens": token_total,
            "total_padded_tokens": padded_total,
        }
        filename = (
            f"{dataset_row.identifier}-{version_row.version}-pipeline-{run_row.run_number:03d}.jsonl"
        )
        artifact = artifact_service.store_file(
            db,
            owner_id,
            data_path,
            kind="dataset_pipeline",
            filename=filename,
            media_type=ARTIFACT_MEDIA_TYPE,
        )
        finish = utcnow()
        result = db.execute(
            update(DatasetPipelineRun)
            .where(
                DatasetPipelineRun.id == run_id,
                DatasetPipelineRun.lease_owner == worker_id,
                DatasetPipelineRun.status.in_(("running", "cancelling")),
            )
            .values(
                status="completed",
                cursor_position=selected,
                remaining_documents=0,
                processed_documents=processed_total,
                failed_documents=failed_total,
                cursor_state={
                    "pending": None,
                    "next_sequence_index": next_sequence_index,
                    "data_offset": data_offset,
                },
                sequence_count=sequence_total,
                total_tokens=token_total,
                total_padded_tokens=padded_total,
                split_stats=split_stats,
                result_metadata=metadata,
                artifact_id=artifact.id,
                artifact_sha256=artifact.sha256,
                artifact_size_bytes=artifact.size_bytes,
                artifact_format=ARTIFACT_FORMAT,
                artifact_filename=artifact.filename,
                error_code=None,
                error_message=None,
                lease_owner=None,
                lease_expires_at=None,
                heartbeat_at=now,
                updated_at=finish,
                finished_at=finish,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            return "lease_lost"
        job = db.get(Job, run_row.job_id)
        if job is not None:
            job.state = "completed"
            job.result = {
                "pipeline_run_id": run_id,
                "artifact_sha256": artifact.sha256,
                "artifact_size_bytes": artifact.size_bytes,
                "artifact_format": ARTIFACT_FORMAT,
                "sequence_count": sequence_total,
                "total_tokens": token_total,
                "total_padded_tokens": padded_total,
                "processed_documents": processed_total,
                "failed_documents": failed_total,
                "config_hash": run_row.config_hash,
            }
            job.error_code = None
            job.error_message = None
            job.finished_at = finish
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=owner_id,
            action="dataset.pipeline_completed",
            resource_type="dataset_version",
            resource_id=version_row.id,
            summary=(
                f"Prepared pipeline run {run_row.run_number} for {dataset_row.name} "
                f"{version_row.version}: {sequence_total:,} sequences, {token_total:,} real tokens, "
                f"{artifact.size_bytes:,} artifact bytes."
            ),
            details={
                "pipeline_run_id": run_id,
                "job_id": run_row.job_id,
                "dataset_id": dataset_row.id,
                "tokenizer_id": tokenizer_row.id,
                "run_number": run_row.run_number,
                "config_hash": run_row.config_hash,
                "selected_documents": selected,
                "processed_documents": processed_total,
                "failed_documents": failed_total,
                "sequence_count": sequence_total,
                "total_tokens": token_total,
                "total_padded_tokens": padded_total,
                "artifact_sha256": artifact.sha256,
                "artifact_size_bytes": artifact.size_bytes,
                "artifact_format": ARTIFACT_FORMAT,
            },
        )
        db.commit()
        artifact_service.remove_pipeline_staging([run_id])
        return "completed"
    except _RunCancelled:
        db.rollback()
        run = db.get(DatasetPipelineRun, run_id)
        if run is not None and not run.index_built:
            store.remove_staging(run_id)
        return _finalize_cancelled(db, run_id)
    except core.PipelineDocumentError as exc:
        _fail_run(db, run_id, exc.code, exc.message)
        return "failed"
    except AppError as exc:
        _fail_run(db, run_id, exc.code, exc.message)
        return "failed"
    except TokenizerAdapterError as exc:
        _fail_run(db, run_id, "tokenizer_artifact_corrupted", _safe_message(exc))
        return "failed"
    except Exception as exc:  # pragma: no cover - defensive worker boundary
        _fail_run(db, run_id, "pipeline_failed", _safe_message(exc))
        return "failed"


def execute_pipeline_run(run_id: str, bind=None, worker_id: str | None = None) -> None:
    """Background entry point: claim one specific queued run and process it."""

    factory = _factory_for_bind(bind)
    db = factory()
    try:
        wid = worker_id or f"inline-{uuid4().hex[:12]}"
        claimed = claim_run(db, run_id, worker_id=wid)
        if claimed is None:
            return
        process_claimed_run(db, claimed, worker_id=claimed.lease_owner or wid)
    finally:
        db.close()


def run_worker_once(
    *,
    session_factory=None,
    worker_id: str | None = None,
    max_batches: int | None = None,
) -> str | None:
    """Claim and process one queued/interrupted run. Returns its ID, or None."""

    factory = session_factory or _factory_for_bind(None)
    db = factory()
    try:
        wid = worker_id or f"worker-{uuid4().hex[:12]}"
        claimed = claim_run(db, None, worker_id=wid)
        if claimed is None:
            return None
        run_id = claimed.id
        process_claimed_run(
            db,
            claimed,
            worker_id=claimed.lease_owner or wid,
            max_batches=max_batches,
        )
        return run_id
    finally:
        db.close()

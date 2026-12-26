"""Background execution for real tokenizer training and dataset token counting.

Routes queue rows in the database and schedule these functions with FastAPI
BackgroundTasks. Each task opens its own session on the same engine so it also
works under TestClient and with SQLite in-memory test databases.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.utils import new_id, utcnow
from app.engine.tokenizers import TokenizerAdapterError, get_adapter
from app.models.artifact import Artifact
from app.models.dataset import DatasetRecord, DatasetVersion
from app.models.job import Job
from app.models.tokenizer import DatasetTokenization, Tokenizer
from app.services import artifact_service, audit_service


def _session_factory(bind):
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


def _safe_error(exc: BaseException) -> str:
    if isinstance(exc, TokenizerAdapterError):
        return str(exc)[:300]
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return message[:300]


def _record_job_failure(
    db: Session, job_id: str, *, code: str, message: str
) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    job.state = "failed"
    job.error_code = code[:64]
    job.error_message = message[:300]
    job.finished_at = utcnow()
    db.commit()


def execute_tokenizer_training(tokenizer_id: str, job_id: str, bind) -> None:
    factory = _session_factory(bind)
    db = factory()
    try:
        row = db.get(Tokenizer, tokenizer_id)
        job = db.get(Job, job_id)
        if row is None or job is None:
            return
        now = utcnow()
        row.status = "training"
        row.updated_at = now
        job.state = "running"
        job.started_at = now
        db.commit()

        config = dict(row.training_config or {})
        corpus = dict(config.get("corpus") or {})
        dataset_version_id = str(corpus.get("dataset_version_id") or "")
        split = corpus.get("split")
        include_duplicates = bool(corpus.get("include_duplicates", False))
        conditions = [DatasetRecord.version_id == dataset_version_id]
        if split:
            conditions.append(DatasetRecord.split == split)
        if not include_duplicates:
            conditions.append(DatasetRecord.is_duplicate.is_(False))

        processed = 0

        def texts() -> Iterator[str]:
            nonlocal processed
            statement = (
                select(DatasetRecord.text)
                .where(*conditions)
                .order_by(DatasetRecord.record_index.asc())
                .execution_options(yield_per=1000)
            )
            for text in db.scalars(statement):
                processed += 1
                yield text

        adapter = get_adapter(row.algorithm)
        trained = adapter.train(
            {
                "algorithm": row.algorithm,
                "vocab_size": config.get("vocab_size", row.vocab_size),
                "min_frequency": config.get("min_frequency"),
                "special_tokens": list(config.get("special_tokens") or row.special_tokens or []),
                "normalizer": (row.normalization or {}).get("type", "none"),
                "pre_tokenizer": (row.pre_tokenization or {}).get("type", "whitespace"),
                "decoder": (row.decoder or {}).get("type", "none"),
            },
            texts(),
        )
        if processed == 0:
            raise TokenizerAdapterError("The training corpus contained no documents at execution time.")

        artifact = artifact_service.store_bytes(
            db,
            row.owner_id,
            trained.data,
            kind="tokenizer",
            filename=f"{row.identifier}-{row.version}.tokenizer.json",
            media_type="application/json",
        )
        now = utcnow()
        row.status = "ready"
        row.actual_vocab_size = trained.actual_vocab_size
        row.artifact_id = artifact.id
        row.artifact_sha256 = artifact.sha256
        row.artifact_size_bytes = artifact.size_bytes
        row.error_code = None
        row.error_message = None
        row.updated_at = now
        provenance = dict(row.source_provenance or {})
        provenance.update(
            {
                "training_result": {
                    "requested_vocab_size": trained.requested_vocab_size,
                    "actual_vocab_size": trained.actual_vocab_size,
                    "corpus_documents": processed,
                    "artifact_bytes": artifact.size_bytes,
                    "engine": trained.engine,
                    "engine_version": trained.engine_version,
                }
            }
        )
        row.source_provenance = provenance

        job = db.get(Job, job_id)
        if job is not None:
            job.state = "completed"
            job.result = {
                "tokenizer_id": row.id,
                "actual_vocab_size": row.actual_vocab_size,
                "requested_vocab_size": row.vocab_size,
                "sha256": row.artifact_sha256,
                "corpus_documents": processed,
            }
            job.finished_at = now
        audit_service.record(
            db,
            owner_id=row.owner_id,
            actor_id=row.owner_id,
            action="tokenizer.trained",
            resource_type="tokenizer",
            resource_id=row.id,
            summary=(
                f"Trained {row.algorithm} tokenizer {row.name} {row.version}: "
                f"{trained.actual_vocab_size:,} actual vocabulary entries from {processed:,} documents."
            ),
            details={
                "project_id": row.project_id,
                "requested_vocab_size": trained.requested_vocab_size,
                "actual_vocab_size": trained.actual_vocab_size,
                "corpus_documents": processed,
                "sha256": row.artifact_sha256,
                "job_id": job_id,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            row = db.get(Tokenizer, tokenizer_id)
            if row is not None:
                row.status = "failed"
                row.error_code = "tokenizer_training_failed"
                row.error_message = _safe_error(exc)
                row.updated_at = utcnow()
            _record_job_failure(
                db,
                job_id,
                code="tokenizer_training_failed",
                message=_safe_error(exc),
            )
        finally:
            db.close()
    else:
        db.close()


def execute_dataset_tokenization(tokenization_id: str, job_id: str, bind) -> None:
    factory = _session_factory(bind)
    db = factory()
    try:
        row = db.get(DatasetTokenization, tokenization_id)
        job = db.get(Job, job_id)
        if row is None or job is None:
            return
        tokenizer = db.get(Tokenizer, row.tokenizer_id)
        version = db.get(DatasetVersion, row.dataset_version_id)
        if tokenizer is None or version is None:
            raise RuntimeError("The dataset version or tokenizer no longer exists.")
        now = utcnow()
        row.status = "running"
        row.started_at = now
        job.state = "running"
        job.started_at = now
        db.commit()

        if tokenizer.status != "ready" or not tokenizer.artifact_id:
            raise RuntimeError("The tokenizer version is not ready.")
        artifact = db.scalar(
            select(Artifact).where(
                Artifact.id == tokenizer.artifact_id,
                Artifact.owner_id == row.owner_id,
            )
        )
        if artifact is None:
            raise RuntimeError("The tokenizer artifact is missing from storage.")
        store = artifact_service.get_store()
        if not store.exists(artifact.storage_key):
            raise RuntimeError("The tokenizer artifact is missing from storage.")
        data = store.read(artifact.storage_key)
        if hashlib.sha256(data).hexdigest() != (tokenizer.artifact_sha256 or ""):
            raise RuntimeError("The tokenizer artifact checksum does not match its stored SHA-256.")

        processing_config = dict(row.processing_config or {})
        include_duplicates = bool(processing_config.get("include_duplicates", False))
        conditions = [DatasetRecord.version_id == version.id]
        if not include_duplicates:
            conditions.append(DatasetRecord.is_duplicate.is_(False))

        processed = 0

        def texts() -> Iterator[str]:
            nonlocal processed
            statement = (
                select(DatasetRecord.text)
                .where(*conditions)
                .order_by(DatasetRecord.record_index.asc())
                .execution_options(yield_per=1000)
            )
            for text in db.scalars(statement):
                processed += 1
                yield text

        adapter = get_adapter(tokenizer.algorithm)
        total_tokens, failed = adapter.encode_documents(data, texts())
        successful = processed - failed
        now = utcnow()
        row.document_count = processed
        row.failed_document_count = failed
        row.token_count = total_tokens
        row.finished_at = now
        row.result_metadata = {
            "total_tokens": total_tokens,
            "document_count": processed,
            "successful_document_count": successful,
            "failed_document_count": failed,
            "duplicates_excluded": not include_duplicates,
            "add_special_tokens": False,
            "tokenizer_identifier": tokenizer.identifier,
            "tokenizer_version": tokenizer.version,
            "tokenizer_sha256": tokenizer.artifact_sha256,
            "dataset_version": version.version,
            "average_tokens_per_document": (
                round(total_tokens / successful, 3) if successful > 0 else None
            ),
        }
        if processed > 0 and successful == 0:
            row.status = "failed"
            row.error_code = "tokenization_all_documents_failed"
            row.error_message = "Every document failed during tokenization."
            if job is not None:
                job.state = "failed"
                job.error_code = row.error_code
                job.error_message = row.error_message
                job.finished_at = now
        else:
            row.status = "completed"
            row.error_code = None
            row.error_message = None
            if job is not None:
                job.state = "completed"
                job.result = {
                    "tokenization_id": row.id,
                    "token_count": total_tokens,
                    "document_count": processed,
                    "failed_document_count": failed,
                    "run_number": row.run_number,
                }
                job.finished_at = now
        audit_service.record(
            db,
            owner_id=row.owner_id,
            actor_id=row.owner_id,
            action="dataset.tokenized",
            resource_type="dataset_version",
            resource_id=version.id,
            summary=(
                f"Counted {total_tokens:,} real tokens for {processed:,} documents with "
                f"tokenizer {tokenizer.name} {tokenizer.version} (run {row.run_number})."
            ),
            details={
                "tokenization_id": row.id,
                "tokenizer_id": tokenizer.id,
                "dataset_version_id": version.id,
                "token_count": total_tokens,
                "document_count": processed,
                "failed_document_count": failed,
                "run_number": row.run_number,
                "include_duplicates": include_duplicates,
                "job_id": job_id,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            row = db.get(DatasetTokenization, tokenization_id)
            if row is not None:
                row.status = "failed"
                row.error_code = "tokenization_failed"
                row.error_message = _safe_error(exc)
                row.finished_at = utcnow()
            _record_job_failure(
                db,
                job_id,
                code="tokenization_failed",
                message=_safe_error(exc),
            )
        finally:
            db.close()
    else:
        db.close()

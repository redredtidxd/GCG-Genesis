"""Tokenizer Manager service: training queue, import, validation, inspection, export."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePath

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, field_error
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.engine.tokenizers import (
    ImportedTokenizer,
    TokenizerAdapterError,
    TokenizerConfigError,
    TokenizerFormatError,
    get_adapter,
)
from app.engine.tokenizers.huggingface import (
    ALGORITHM_DECODERS,
    ALGORITHM_DEFAULTS,
    ALGORITHM_DEFAULT_SPECIAL_TOKENS,
    ALGORITHM_PRE_TOKENIZERS,
    DECODER_OPTIONS,
    NORMALIZER_OPTIONS,
)
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.tokenizer import DatasetTokenization, Tokenizer
from app.schemas.model import ModelConfig
from app.schemas.tokenizer import (
    DatasetTokenizationStatus,
    TokenizerCapabilitiesResponse,
    TokenizerCorpus,
    TokenizerDatasetAssociation,
    TokenizerDetailResponse,
    TokenizerEngineInfo,
    TokenizerInspectRequest,
    TokenizerInspectResponse,
    TokenizerListResponse,
    TokenizerModelAssociation,
    TokenizerResponse,
    TokenizerSummary,
    TokenizerTrainRequest,
    TokenizerVersionSummary,
    UnexusCompatibilityResponse,
    UnexusInspectedFile,
    UnexusKnownProfile,
)
from app.services import artifact_service, audit_service, job_service

MAX_PAGE_SIZE = 100
UNEXUS_RELATIVE_CANDIDATES = (
    "tokenizer.json",
    "unexus_v01_tokenizer.json",
    "unexus-v0.1-tokenizer.json",
    "tokenizer/tokenizer.json",
    "assets/tokenizer.json",
    "unexus/tokenizer.json",
)
UNEXUS_KNOWN_PROFILE = UnexusKnownProfile()
UNEXUS_LANGUAGES_NOTE = (
    "Spanish and English support is documented uNexus v0.1 profile metadata and "
    "cannot be verified from tokenizer.json alone."
)
UNEXUS_CORPUS_NOTE = (
    "The identity of the original uNexus v0.1 training corpus cannot be verified "
    "from tokenizer.json alone."
)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _validation_error(field_name: str, message: str) -> AppError:
    return AppError(
        status_code=422,
        code="validation_error",
        message=message,
        fields=[field_error(field_name, message)],
    )


def _version_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="tokenizer_version_taken",
        message="This project already has this tokenizer identifier and version.",
        fields=[field_error("version", "This tokenizer version is already in use for the identifier.")],
    )


def _owned_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def _get_row(db: Session, owner_id: str, tokenizer_id: str) -> tuple[Tokenizer, str]:
    row = db.execute(
        select(Tokenizer, Project.name)
        .join(Project, Project.id == Tokenizer.project_id)
        .where(
            Tokenizer.id == tokenizer_id,
            Tokenizer.owner_id == owner_id,
            Project.owner_id == owner_id,
        )
    ).first()
    if row is None:
        raise AppError(status_code=404, code="tokenizer_not_found", message="Tokenizer not found.")
    return row[0], row[1]


def get_owned_tokenizer(db: Session, owner_id: str, tokenizer_id: str) -> Tokenizer:
    return _get_row(db, owner_id, tokenizer_id)[0]


def _summary(row: Tokenizer, project_name: str) -> TokenizerSummary:
    return TokenizerSummary(
        id=row.id,
        project_id=row.project_id,
        project_name=project_name,
        name=row.name,
        identifier=row.identifier,
        version=row.version,
        algorithm=row.algorithm,
        vocab_size=row.vocab_size,
        actual_vocab_size=row.actual_vocab_size,
        status=row.status,
        source=row.source,
        special_tokens_count=len(row.special_tokens or []),
        created_at=row.created_at,
    )


def _response(row: Tokenizer, project_name: str) -> TokenizerResponse:
    return TokenizerResponse(
        id=row.id,
        project_id=row.project_id,
        project_name=project_name,
        name=row.name,
        identifier=row.identifier,
        version=row.version,
        algorithm=row.algorithm,
        vocab_size=row.vocab_size,
        actual_vocab_size=row.actual_vocab_size,
        special_tokens=list(row.special_tokens or []),
        normalization=dict(row.normalization or {}),
        pre_tokenization=dict(row.pre_tokenization or {}),
        decoder=dict(row.decoder or {}),
        training_config=dict(row.training_config or {}),
        source=row.source,
        source_provenance=dict(row.source_provenance or {}),
        status=row.status,
        artifact_sha256=row.artifact_sha256,
        artifact_size_bytes=row.artifact_size_bytes,
        error_code=row.error_code,
        error_message=row.error_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _check_duplicate(db: Session, project_id: str, identifier: str, version: str) -> None:
    duplicate = db.scalar(
        select(Tokenizer.id).where(
            Tokenizer.project_id == project_id,
            Tokenizer.identifier == identifier,
            Tokenizer.version == version,
        )
    )
    if duplicate is not None:
        raise _version_taken_error()


def _clean_filename(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/")
    name = PurePath(raw).name.strip()
    cleaned = "".join(char for char in name if ord(char) >= 32 and ord(char) != 127)
    return cleaned[:255] or "tokenizer.json"


def _require_json_upload(filename: str | None, data: bytes) -> str:
    safe_name = _clean_filename(filename)
    if PurePath(safe_name).suffix.lower() != ".json":
        raise _validation_error(
            "file",
            "Unsupported tokenizer file type. Upload a Hugging Face tokenizer.json file.",
        )
    settings = get_settings()
    if len(data) > settings.max_tokenizer_file_bytes:
        raise AppError(
            status_code=413,
            code="payload_too_large",
            message="The tokenizer file is too large.",
        )
    if not data:
        raise _validation_error("file", "The file is empty.")
    return safe_name


def _tokenizer_artifact_bytes(db: Session, owner_id: str, row: Tokenizer) -> bytes:
    if row.status != "ready" or not row.artifact_id:
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="This tokenizer version is not ready. Wait for training or choose a ready version.",
        )
    artifact = db.scalar(
        select(Artifact).where(Artifact.id == row.artifact_id, Artifact.owner_id == owner_id)
    )
    if artifact is None:
        raise AppError(
            status_code=409,
            code="tokenizer_artifact_corrupted",
            message="The tokenizer artifact is missing from storage.",
        )
    try:
        store = artifact_service.get_store()
        if not store.exists(artifact.storage_key):
            raise FileNotFoundError
        data = store.read(artifact.storage_key)
    except Exception:
        raise AppError(
            status_code=409,
            code="tokenizer_artifact_corrupted",
            message="The tokenizer artifact is missing from storage.",
        ) from None
    if hashlib.sha256(data).hexdigest() != (row.artifact_sha256 or ""):
        raise AppError(
            status_code=409,
            code="tokenizer_artifact_corrupted",
            message="The tokenizer artifact checksum does not match its stored SHA-256.",
        )
    return data


def read_verified_tokenizer_artifact(db: Session, owner_id: str, row: Tokenizer) -> bytes:
    """Public wrapper used by the dataset pipeline worker and queue validation."""

    return _tokenizer_artifact_bytes(db, owner_id, row)


def _artifact_checksum_valid(db: Session, owner_id: str, row: Tokenizer) -> bool | None:
    if row.status != "ready" or not row.artifact_id:
        return None
    try:
        _tokenizer_artifact_bytes(db, owner_id, row)
        return True
    except AppError:
        return False


def list_tokenizers(
    db: Session,
    owner_id: str,
    *,
    project_id: str | None = None,
    search: str | None = None,
    algorithm: str | None = None,
    status: str | None = None,
    source: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> TokenizerListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [Tokenizer.owner_id == owner_id, Project.owner_id == owner_id]
    if project_id:
        conditions.append(Tokenizer.project_id == project_id)
    if algorithm:
        conditions.append(Tokenizer.algorithm == algorithm)
    if status:
        conditions.append(Tokenizer.status == status)
    if source:
        conditions.append(Tokenizer.source == source)
    if search:
        term = search.strip()
        if term:
            pattern = f"%{_escape_like(term)}%"
            conditions.append(
                Tokenizer.name.ilike(pattern, escape="\\")
                | Tokenizer.identifier.ilike(pattern, escape="\\")
            )
    base = select(Tokenizer, Project.name).join(Project, Project.id == Tokenizer.project_id)
    total = (
        db.scalar(
            select(func.count(Tokenizer.id))
            .select_from(Tokenizer)
            .join(Project, Project.id == Tokenizer.project_id)
            .where(*conditions)
        )
        or 0
    )
    rows = db.execute(
        base.where(*conditions)
        .order_by(Tokenizer.updated_at.desc(), Tokenizer.created_at.desc(), Tokenizer.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TokenizerListResponse(
        items=[_summary(row, project_name) for row, project_name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_tokenizer(db: Session, owner_id: str, tokenizer_id: str) -> TokenizerDetailResponse:
    row, project_name = _get_row(db, owner_id, tokenizer_id)
    base = _response(row, project_name)
    history_rows = db.scalars(
        select(Tokenizer)
        .where(
            Tokenizer.owner_id == owner_id,
            Tokenizer.project_id == row.project_id,
            Tokenizer.identifier == row.identifier,
        )
        .order_by(Tokenizer.created_at.desc(), Tokenizer.id.desc())
    ).all()
    version_history = [
        TokenizerVersionSummary(
            id=item.id,
            version=item.version,
            status=item.status,
            source=item.source,
            algorithm=item.algorithm,
            actual_vocab_size=item.actual_vocab_size,
            created_at=item.created_at,
        )
        for item in history_rows
    ]

    model_rows = db.execute(
        select(ModelVersion, RegisteredModel)
        .join(RegisteredModel, RegisteredModel.id == ModelVersion.model_id)
        .where(
            ModelVersion.tokenizer_id == row.id,
            RegisteredModel.owner_id == owner_id,
        )
        .order_by(RegisteredModel.name.asc(), ModelVersion.created_at.desc())
    ).all()
    associated_models = [
        TokenizerModelAssociation(
            model_id=model.id,
            model_name=model.name,
            model_identifier=model.identifier,
            version_id=version.id,
            version=version.version,
        )
        for version, model in model_rows
    ]

    dataset_rows = db.execute(
        select(DatasetTokenization, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == DatasetTokenization.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            DatasetTokenization.tokenizer_id == row.id,
            DatasetTokenization.owner_id == owner_id,
            Dataset.owner_id == owner_id,
        )
        .order_by(DatasetTokenization.created_at.desc(), DatasetTokenization.id.desc())
    ).all()
    associated_datasets = [
        TokenizerDatasetAssociation(
            dataset_id=dataset.id,
            dataset_name=dataset.name,
            dataset_identifier=dataset.identifier,
            version_id=version.id,
            version=version.version,
            tokenization_id=tokenization.id,
            run_number=tokenization.run_number,
            status=tokenization.status,
            token_count=tokenization.token_count,
            document_count=tokenization.document_count,
            created_at=tokenization.created_at,
        )
        for tokenization, version, dataset in dataset_rows
    ]
    return TokenizerDetailResponse(
        **base.model_dump(),
        version_history=version_history,
        associated_models=associated_models,
        associated_datasets=associated_datasets,
        artifact_checksum_valid=_artifact_checksum_valid(db, owner_id, row),
    )


def capabilities() -> TokenizerCapabilitiesResponse:
    from app.engine.tokenizers.registry import available_algorithms

    return TokenizerCapabilitiesResponse(
        algorithms=[TokenizerEngineInfo.model_validate(item) for item in available_algorithms()],
        normalizers=list(NORMALIZER_OPTIONS),
        pre_tokenizers={key: list(value) for key, value in ALGORITHM_PRE_TOKENIZERS.items()},
        decoders={key: list(value) for key, value in ALGORITHM_DECODERS.items()},
        defaults={key: dict(value) for key, value in ALGORITHM_DEFAULTS.items()},
        default_special_tokens={
            key: list(value) for key, value in ALGORITHM_DEFAULT_SPECIAL_TOKENS.items()
        },
        max_tokenizer_file_bytes=get_settings().max_tokenizer_file_bytes,
    )


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------


def queue_training(
    db: Session,
    owner_id: str,
    actor_id: str,
    payload: TokenizerTrainRequest,
) -> tuple[TokenizerResponse, str]:
    project = _owned_project(db, owner_id, payload.project_id)
    _check_duplicate(db, project.id, payload.identifier, payload.version)

    corpus = payload.corpus
    version_row = db.scalar(
        select(DatasetVersion)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            DatasetVersion.id == corpus.dataset_version_id,
            Dataset.owner_id == owner_id,
            Dataset.project_id == project.id,
        )
    )
    if version_row is None:
        raise AppError(
            status_code=404,
            code="dataset_version_not_found",
            message="Training corpus dataset version was not found in this project.",
        )
    dataset = db.get(Dataset, version_row.dataset_id)
    if dataset is not None and dataset.status == "archived":
        raise AppError(
            status_code=409,
            code="dataset_archived",
            message="The selected training corpus belongs to an archived dataset.",
        )
    if corpus.split and version_row.split_manifest is None:
        raise _validation_error(
            "corpus.split",
            f"Dataset version {version_row.version} has no split manifest. Create a split first or omit corpus.split.",
        )
    conditions = [DatasetRecord.version_id == version_row.id]
    if corpus.split:
        conditions.append(DatasetRecord.split == corpus.split)
    if not corpus.include_duplicates:
        conditions.append(DatasetRecord.is_duplicate.is_(False))
    document_count = int(db.scalar(select(func.count(DatasetRecord.id)).where(*conditions)) or 0)
    if document_count == 0:
        raise _validation_error(
            "corpus",
            "The selected corpus contains no records for these settings. Choose another dataset version, split, or duplicate setting.",
        )

    adapter = get_adapter(payload.algorithm)
    engine_version = adapter.engine_version()
    if engine_version is None:
        raise AppError(
            status_code=422,
            code="tokenizer_runtime_unavailable",
            message="Tokenizer runtime is not installed. Install the worker extra with tokenizers>=0.20,<1.0.",
        )

    now = utcnow()
    tokenizer_id = new_id()
    job_id = new_id()
    training_config = {
        "vocab_size": payload.vocab_size,
        "min_frequency": payload.min_frequency,
        "special_tokens": list(payload.special_tokens),
        "normalizer": payload.normalizer,
        "pre_tokenizer": payload.pre_tokenizer,
        "decoder": payload.decoder,
        "language_metadata": list(payload.language_metadata),
        "corpus": {
            "dataset_id": dataset.id if dataset is not None else None,
            "dataset_version_id": version_row.id,
            "dataset_version": version_row.version,
            "split": corpus.split,
            "include_duplicates": corpus.include_duplicates,
            "document_count": document_count,
        },
    }
    row = Tokenizer(
        id=tokenizer_id,
        owner_id=owner_id,
        project_id=project.id,
        name=payload.name,
        identifier=payload.identifier,
        version=payload.version,
        algorithm=payload.algorithm,
        vocab_size=payload.vocab_size,
        actual_vocab_size=None,
        special_tokens=list(payload.special_tokens),
        normalization={"type": payload.normalizer},
        pre_tokenization={"type": payload.pre_tokenizer},
        decoder={"type": payload.decoder},
        training_config=training_config,
        source="trained",
        source_provenance={
            "origin": "trained",
            "engine": adapter.engine_name,
            "engine_version": engine_version,
            "corpus": dict(training_config["corpus"]),
            "requested_vocab_size": payload.vocab_size,
        },
        status="queued",
        created_at=now,
        updated_at=now,
    )
    job = Job(
        id=job_id,
        owner_id=owner_id,
        project_id=project.id,
        kind="tokenizer.train",
        title=f"Train tokenizer {payload.identifier} {payload.version}"[:160],
        state="queued",
        params={
            "tokenizer_id": tokenizer_id,
            "algorithm": payload.algorithm,
            "vocab_size": payload.vocab_size,
            "dataset_version_id": version_row.id,
        },
        created_at=now,
    )
    db.add(row)
    db.add(job)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="tokenizer.training_queued",
        resource_type="tokenizer",
        resource_id=tokenizer_id,
        summary=(
            f"Queued real {payload.algorithm} tokenizer training for {payload.name} "
            f"{payload.version} on {document_count:,} corpus documents."
        ),
        details={
            "project_id": project.id,
            "identifier": payload.identifier,
            "version": payload.version,
            "algorithm": payload.algorithm,
            "requested_vocab_size": payload.vocab_size,
            "dataset_version_id": version_row.id,
            "document_count": document_count,
            "job_id": job_id,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _version_taken_error() from None
    db.refresh(row)
    return _response(row, project.name), job_id


# ---------------------------------------------------------------------------
# Import and uNexus compatibility
# ---------------------------------------------------------------------------


def _validate_imported(data: bytes, safe_name: str) -> ImportedTokenizer:
    adapter = get_adapter("bpe")
    engine_version = adapter.engine_version()
    if engine_version is None:
        raise AppError(
            status_code=422,
            code="tokenizer_runtime_unavailable",
            message="Tokenizer runtime is not installed. Install the worker extra with tokenizers>=0.20,<1.0.",
        )
    try:
        return adapter.validate_import(data, max_bytes=get_settings().max_tokenizer_file_bytes)
    except TokenizerFormatError as exc:
        raise AppError(
            status_code=422,
            code="tokenizer_incompatible",
            message=str(exc),
            fields=[field_error("file", str(exc))],
        ) from None
    except TokenizerAdapterError as exc:
        raise AppError(
            status_code=422,
            code="tokenizer_incompatible",
            message=str(exc),
            fields=[field_error("file", str(exc))],
        ) from None


def _store_imported(
    db: Session,
    *,
    owner_id: str,
    actor_id: str,
    project: Project,
    name: str,
    identifier: str,
    version: str,
    notes: str,
    safe_filename: str,
    data: bytes,
    imported: ImportedTokenizer,
    profile: str | None = None,
    compatibility_verified: bool | None = None,
    source_label: str | None = None,
    job_id: str | None = None,
) -> TokenizerResponse:
    _check_duplicate(db, project.id, identifier, version)
    artifact_service.ensure_capacity_for_bytes(db, owner_id, data)
    now = utcnow()
    if job_id is None:
        job = job_service.start_inline_job(
            db,
            owner_id=owner_id,
            project_id=project.id,
            kind="tokenizer.import",
            title=f"Import tokenizer {identifier} {version} ({safe_filename})",
            params={
                "identifier": identifier,
                "version": version,
                "filename": safe_filename,
                "byte_size": len(data),
            },
        )
        job_id = job.id
    tokenizer_id = new_id()
    try:
        artifact = artifact_service.store_bytes(
            db,
            owner_id,
            data,
            kind="tokenizer",
            filename=f"{identifier}-{version}.tokenizer.json",
            media_type="application/json",
        )
        provenance: dict = {
            "origin": "imported",
            "original_filename": safe_filename,
            "source_sha256": artifact.sha256,
            "source_format": "huggingface.tokenizer.json",
            "preserved_unchanged": True,
            "engine": imported.engine,
            "engine_version": imported.engine_version,
            "warnings": list(imported.warnings),
        }
        if notes:
            provenance["notes"] = notes
        if profile:
            provenance.update(
                {
                    "profile": profile,
                    "source_label": source_label,
                    "compatibility_verified": bool(compatibility_verified),
                    "compatibility_method": "authorized_read_only_source_inspection",
                    "known_profile": {
                        "algorithm": "bpe",
                        "vocab_size": 16000,
                        "languages": ["es", "en"],
                    },
                    "unverified": [UNEXUS_LANGUAGES_NOTE, UNEXUS_CORPUS_NOTE],
                }
            )
        training_config = dict(imported.training_config)
        if notes:
            training_config["notes"] = notes
        row = Tokenizer(
            id=tokenizer_id,
            owner_id=owner_id,
            project_id=project.id,
            name=name,
            identifier=identifier,
            version=version,
            algorithm=imported.algorithm,
            vocab_size=imported.vocab_size,
            actual_vocab_size=imported.vocab_size,
            special_tokens=list(imported.special_tokens),
            normalization=dict(imported.normalization),
            pre_tokenization=dict(imported.pre_tokenization),
            decoder=dict(imported.decoder),
            training_config=training_config,
            source="imported",
            source_provenance=provenance,
            status="ready",
            artifact_id=artifact.id,
            artifact_sha256=artifact.sha256,
            artifact_size_bytes=artifact.size_bytes,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="tokenizer.imported",
            resource_type="tokenizer",
            resource_id=tokenizer_id,
            summary=(
                f"Imported {imported.algorithm} tokenizer {name} {version} with "
                f"{imported.vocab_size:,} vocabulary entries. Original bytes were preserved unchanged."
            ),
            details={
                "project_id": project.id,
                "identifier": identifier,
                "version": version,
                "algorithm": imported.algorithm,
                "vocab_size": imported.vocab_size,
                "sha256": artifact.sha256,
                "original_filename": safe_filename,
                "profile": profile,
            },
        )
        db.commit()
    except AppError as exc:
        job_service.fail_job(db, job_id, exc.code, exc.message)
        raise
    except Exception:
        job_service.fail_job(
            db, job_id, "tokenizer_import_failed", "The tokenizer import failed while validating or storing the file."
        )
        raise
    db.refresh(row)
    job_service.complete_job(
        db,
        job_id,
        {
            "tokenizer_id": row.id,
            "algorithm": row.algorithm,
            "vocab_size": row.actual_vocab_size,
            "sha256": row.artifact_sha256,
        },
    )
    return _response(row, project.name)


def import_tokenizer(
    db: Session,
    owner_id: str,
    actor_id: str,
    *,
    project_id: str,
    name: str,
    identifier: str,
    version: str,
    notes: str,
    filename: str | None,
    data: bytes,
) -> TokenizerResponse:
    from app.schemas.tokenizer import clean_identifier, clean_tokenizer_name
    from app.schemas.model import clean_version

    project = _owned_project(db, owner_id, project_id.strip())
    try:
        clean_name = clean_tokenizer_name(name)
        clean_identifier_value = clean_identifier(identifier)
        clean_version_value = clean_version(version)
    except ValueError as exc:
        raise _validation_error("name", str(exc)) from None
    if len(notes or "") > 2000:
        raise _validation_error("notes", "Notes must be 2,000 characters or fewer.")
    safe_name = _require_json_upload(filename, data)
    _check_duplicate(db, project.id, clean_identifier_value, clean_version_value)
    job = job_service.start_inline_job(
        db,
        owner_id=owner_id,
        project_id=project.id,
        kind="tokenizer.import",
        title=f"Import tokenizer {clean_identifier_value} {clean_version_value} ({safe_name})",
        params={
            "identifier": clean_identifier_value,
            "version": clean_version_value,
            "filename": safe_name,
            "byte_size": len(data),
        },
    )
    try:
        imported = _validate_imported(data, safe_name)
    except AppError as exc:
        job_service.fail_job(db, job.id, exc.code, exc.message)
        raise
    return _store_imported(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        project=project,
        name=clean_name,
        identifier=clean_identifier_value,
        version=clean_version_value,
        notes=(notes or "").strip(),
        safe_filename=safe_name,
        data=data,
        imported=imported,
        job_id=job.id,
    )


@dataclass
class _UnexusScan:
    response: UnexusCompatibilityResponse
    selected_label: str | None = None
    selected_bytes: bytes | None = None


def _scan_unexus_source() -> _UnexusScan:
    settings = get_settings()
    profile = UNEXUS_KNOWN_PROFILE
    configured = bool(settings.unexus_source_dir.strip())
    inspected: list[UnexusInspectedFile] = []
    selected_label: str | None = None
    selected_bytes: bytes | None = None
    base_unverified = [
        "Real uNexus v0.1 compatibility remains unverified until authorized original tokenizer files are inspected from the read-only source location.",
        UNEXUS_LANGUAGES_NOTE,
        UNEXUS_CORPUS_NOTE,
    ]
    if not configured:
        return _UnexusScan(
            response=UnexusCompatibilityResponse(
                status="unavailable",
                source_configured=False,
                compatibility_verified=False,
                message=(
                    "No authorized read-only uNexus source directory is configured. "
                    "The original tokenizer files are not present, so real uNexus v0.1 compatibility remains unverified."
                ),
                known_profile=profile,
                inspected_files=[],
                unverified=base_unverified,
            )
        )

    root = Path(settings.unexus_source_dir).expanduser()
    try:
        resolved_root = root.resolve()
        accessible = resolved_root.is_dir()
    except OSError:
        accessible = False
    if not accessible:
        return _UnexusScan(
            response=UnexusCompatibilityResponse(
                status="unavailable",
                source_configured=True,
                compatibility_verified=False,
                message=(
                    "The configured uNexus source location is not accessible as a directory. "
                    "Real uNexus v0.1 compatibility remains unverified."
                ),
                known_profile=profile,
                inspected_files=[],
                unverified=base_unverified,
            )
        )

    adapter = get_adapter("bpe")
    engine_version = adapter.engine_version()
    max_bytes = settings.max_tokenizer_file_bytes
    for relative in UNEXUS_RELATIVE_CANDIDATES:
        path = (resolved_root / relative).resolve()
        if not path.is_relative_to(resolved_root):
            continue
        if not path.is_file():
            continue
        item = UnexusInspectedFile(
            filename=relative,
            exists=True,
            valid=False,
            compatible=False,
            issues=[],
        )
        try:
            data = path.read_bytes()
        except OSError:
            item.issues.append("The file could not be read from the authorized read-only location.")
            inspected.append(item)
            continue
        item.byte_size = len(data)
        item.sha256 = hashlib.sha256(data).hexdigest()
        if engine_version is None:
            item.issues.append("Tokenizer runtime is not installed; the file could not be inspected.")
            inspected.append(item)
            continue
        if len(data) > max_bytes:
            item.issues.append(f"The file exceeds the {max_bytes:,}-byte tokenizer limit.")
            inspected.append(item)
            continue
        try:
            imported = adapter.validate_import(data, max_bytes=max_bytes)
        except TokenizerAdapterError as exc:
            item.issues.append(str(exc))
            inspected.append(item)
            continue
        item.valid = True
        item.algorithm = imported.algorithm
        item.vocab_size = imported.vocab_size
        if imported.algorithm != profile.algorithm:
            item.issues.append(
                f"Algorithm is {imported.algorithm}, but the uNexus v0.1 profile requires BPE."
            )
        if imported.vocab_size != profile.vocab_size:
            item.issues.append(
                f"Vocabulary size is {imported.vocab_size:,}, but the uNexus v0.1 profile requires 16,000."
            )
        item.compatible = imported.algorithm == profile.algorithm and imported.vocab_size == profile.vocab_size
        if item.compatible and selected_label is None:
            selected_label = relative
            selected_bytes = data
        inspected.append(item)

    if selected_label is not None and selected_bytes is not None:
        return _UnexusScan(
            response=UnexusCompatibilityResponse(
                status="available",
                source_configured=True,
                compatibility_verified=True,
                message=(
                    f"An authorized original tokenizer artifact ({selected_label}) matches the documented "
                    "uNexus v0.1 profile: BPE, 16,000 vocabulary entries. Original files are read-only and unchanged. "
                    "Spanish/English support and original corpus identity remain profile metadata, not verifiable from tokenizer.json alone."
                ),
                known_profile=profile,
                inspected_files=inspected,
                unverified=[UNEXUS_LANGUAGES_NOTE, UNEXUS_CORPUS_NOTE],
            ),
            selected_label=selected_label,
            selected_bytes=selected_bytes,
        )
    return _UnexusScan(
        response=UnexusCompatibilityResponse(
            status="incompatible",
            source_configured=True,
            compatibility_verified=False,
            message=(
                "Tokenizer files were inspected, but none matches the uNexus v0.1 profile of BPE with a 16,000-token vocabulary. "
                "Real compatibility remains unverified."
                if inspected
                else "No candidate tokenizer.json file was found in the authorized uNexus source location. Real uNexus v0.1 compatibility remains unverified."
            ),
            known_profile=profile,
            inspected_files=inspected,
            unverified=base_unverified,
        )
    )


def unexus_compatibility() -> UnexusCompatibilityResponse:
    return _scan_unexus_source().response


def import_unexus_tokenizer(
    db: Session,
    owner_id: str,
    actor_id: str,
    *,
    project_id: str,
    name: str,
    identifier: str,
    version: str,
) -> TokenizerResponse:
    from app.schemas.tokenizer import clean_identifier, clean_tokenizer_name
    from app.schemas.model import clean_version

    project = _owned_project(db, owner_id, project_id.strip())
    try:
        clean_name = clean_tokenizer_name(name)
        clean_identifier_value = clean_identifier(identifier)
        clean_version_value = clean_version(version)
    except ValueError as exc:
        raise _validation_error("name", str(exc)) from None
    _check_duplicate(db, project.id, clean_identifier_value, clean_version_value)
    scan = _scan_unexus_source()
    if scan.response.status == "unavailable":
        raise AppError(
            status_code=409,
            code="unexus_source_unavailable",
            message=scan.response.message,
        )
    if scan.response.status != "available" or scan.selected_bytes is None or scan.selected_label is None:
        raise AppError(
            status_code=422,
            code="unexus_tokenizer_incompatible",
            message=scan.response.message,
            fields=(
                [field_error("file", item.filename + ": " + "; ".join(item.issues)) for item in scan.response.inspected_files if item.issues]
                or [field_error("file", "No candidate tokenizer.json file was found.")]
            ),
        )
    data = scan.selected_bytes
    if len(data) > get_settings().max_tokenizer_file_bytes:
        raise AppError(status_code=413, code="payload_too_large", message="The tokenizer file is too large.")
    imported = _validate_imported(data, PurePath(scan.selected_label).name)
    if imported.algorithm != "bpe" or imported.vocab_size != 16000:
        raise AppError(
            status_code=422,
            code="unexus_tokenizer_incompatible",
            message="The inspected tokenizer no longer matches the uNexus v0.1 BPE 16,000-token profile.",
        )
    return _store_imported(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        project=project,
        name=clean_name,
        identifier=clean_identifier_value,
        version=clean_version_value,
        notes="",
        safe_filename=PurePath(scan.selected_label).name,
        data=data,
        imported=imported,
        profile="unexus_v01",
        compatibility_verified=True,
        source_label=scan.selected_label,
    )


# ---------------------------------------------------------------------------
# Inspect, export, delete
# ---------------------------------------------------------------------------


def inspect_tokenizer(
    db: Session, owner_id: str, tokenizer_id: str, payload: TokenizerInspectRequest
) -> TokenizerInspectResponse:
    row, _ = _get_row(db, owner_id, tokenizer_id)
    data = _tokenizer_artifact_bytes(db, owner_id, row)
    adapter = get_adapter(row.algorithm)
    try:
        result = adapter.inspect(data, payload.text)
    except TokenizerFormatError as exc:
        raise AppError(
            status_code=409,
            code="tokenizer_artifact_corrupted",
            message=str(exc),
        ) from None
    return TokenizerInspectResponse(
        text=payload.text,
        token_ids=result.token_ids,
        pieces=result.pieces,
        token_count=result.token_count,
        decoded=result.decoded,
    )


@dataclass
class ExportArtifact:
    data: bytes
    filename: str
    sha256: str


def export_tokenizer(
    db: Session, owner_id: str, actor_id: str, tokenizer_id: str
) -> ExportArtifact:
    row, _ = _get_row(db, owner_id, tokenizer_id)
    data = _tokenizer_artifact_bytes(db, owner_id, row)
    sha256 = row.artifact_sha256 or hashlib.sha256(data).hexdigest()
    filename = f"{row.identifier}-{row.version}.tokenizer.json"
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="tokenizer.exported",
        resource_type="tokenizer",
        resource_id=row.id,
        summary=f"Exported tokenizer {row.name} {row.version} (SHA-256 {sha256[:12]}…).",
        details={"sha256": sha256, "byte_size": len(data), "version": row.version},
    )
    db.commit()
    return ExportArtifact(data=data, filename=filename, sha256=sha256)


def delete_tokenizer(
    db: Session,
    owner_id: str,
    actor_id: str,
    tokenizer_id: str,
    *,
    confirm: bool,
) -> None:
    row, _ = _get_row(db, owner_id, tokenizer_id)
    if not confirm:
        raise AppError(
            status_code=409,
            code="tokenizer_delete_confirmation_required",
            message=(
                "Deleting a tokenizer version removes its stored artifact when unreferenced. "
                "Repeat with confirm=true to confirm this irreversible action."
            ),
        )
    if row.status in {"queued", "training"}:
        raise AppError(
            status_code=409,
            code="tokenizer_busy",
            message="This tokenizer version is still training. Wait for it to finish before deleting.",
        )
    model_refs = int(
        db.scalar(
            select(func.count(ModelVersion.id)).where(ModelVersion.tokenizer_id == row.id)
        )
        or 0
    )
    dataset_refs = int(
        db.scalar(
            select(func.count(DatasetTokenization.id)).where(
                DatasetTokenization.tokenizer_id == row.id
            )
        )
        or 0
    )
    from app.models.dataset_pipeline import DatasetPipelineRun

    pipeline_refs = int(
        db.scalar(
            select(func.count(DatasetPipelineRun.id)).where(
                DatasetPipelineRun.tokenizer_id == row.id
            )
        )
        or 0
    )
    from app.models.training import TrainingJob

    training_refs = int(
        db.scalar(
            select(func.count(TrainingJob.id)).where(TrainingJob.tokenizer_id == row.id)
        )
        or 0
    )
    if model_refs or dataset_refs or pipeline_refs or training_refs:
        raise AppError(
            status_code=409,
            code="tokenizer_in_use",
            message=(
                "This tokenizer version is referenced by model versions, dataset tokenizations, "
                "pipeline runs, or training jobs and cannot be deleted. "
                f"References: {model_refs} model version(s), {dataset_refs} tokenization record(s), "
                f"{pipeline_refs} pipeline run(s), {training_refs} training job(s)."
            ),
        )
    name = row.name
    identifier = row.identifier
    project_id = row.project_id
    artifact_ids = [row.artifact_id] if row.artifact_id else []
    db.delete(row)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="tokenizer.deleted",
        resource_type="tokenizer",
        resource_id=tokenizer_id,
        summary=f"Deleted tokenizer {name} version {row.version} and released its stored artifact.",
        details={
            "project_id": project_id,
            "identifier": identifier,
            "version": row.version,
            "sha256": row.artifact_sha256,
        },
    )
    db.commit()
    artifact_service.cleanup_unreferenced(db, owner_id, artifact_ids)


# ---------------------------------------------------------------------------
# Model compatibility
# ---------------------------------------------------------------------------


def validate_model_tokenizer(
    db: Session,
    owner_id: str,
    project_id: str,
    tokenizer_id: str,
    config: ModelConfig,
) -> Tokenizer:
    row = db.scalar(
        select(Tokenizer).where(Tokenizer.id == tokenizer_id, Tokenizer.owner_id == owner_id)
    )
    if row is None:
        raise AppError(status_code=404, code="tokenizer_not_found", message="Tokenizer not found.")
    if row.project_id != project_id:
        message = "The tokenizer version belongs to a different project than the model."
        raise AppError(
            status_code=422,
            code="tokenizer_project_mismatch",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    if row.status != "ready":
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="The tokenizer version is not ready. Choose a ready tokenizer version.",
        )
    issues: list[str] = []
    kind = config.tokenizer.kind
    if kind == "byte":
        issues.append(
            "Model tokenizer kind 'byte' is not supported by Tokenizer Manager. Use bpe, wordpiece, or unigram."
        )
    elif row.algorithm != kind:
        issues.append(
            f"Tokenizer algorithm is {row.algorithm}, but the model version requires {kind}."
        )
    actual_vocab = row.actual_vocab_size if row.actual_vocab_size is not None else row.vocab_size
    if actual_vocab != config.tokenizer.vocab_size:
        issues.append(
            f"Tokenizer actual vocabulary size is {actual_vocab:,}, but the model version declares "
            f"{config.tokenizer.vocab_size:,} in config.tokenizer.vocab_size."
        )
    if issues:
        message = " ".join(issues)
        raise AppError(
            status_code=422,
            code="tokenizer_incompatible",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    return row

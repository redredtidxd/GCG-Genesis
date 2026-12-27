"""M7 staged source import service (owner-scoped, read-only source, provenance)."""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.engine.checkpointing.manifest import CheckpointManifest, CheckpointFileInfo
from app.engine.checkpointing.registry import (
    CHECKPOINT_CONTRACT_VERSION,
    CHECKPOINT_FORMAT_VERSION,
    CHECKPOINT_MEDIA_TYPE,
)
from app.engine.checkpointing.storage import CheckpointStorage
from app.engine.checkpointing.validator import CheckpointValidator, validate_safetensors_structure
from app.engine.config import TrainingConfig, config_hash
from app.importer.architecture import analyze_architecture
from app.importer.checkpoints import build_genesis_state_payload, inspect_safe_state_files
from app.importer.constants import IMPORTER_VERSION, UNEXUS_PROFILE, UNEXUS_PROVIDER
from app.importer.datasets import (
    SPLIT_VALUES,
    SUPPORTED_DATASET_FORMATS,
    DatasetReadError,
    iter_dataset_records,
    sanitize_identifier,
    sanitize_version,
)
from app.importer.scanner import SourceAccess, scan_source, update_inventory
from app.importer.weights import _spool_to_temp
from app.importer.preview import COMPATIBLE_STATES, build_preview
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.source_import import ImportedResource, SourceImport
from app.models.tokenizer import Tokenizer
from app.models.training import TrainingJob, TrainingMetric
from app.schemas.checkpoint import CheckpointResumeRequest
from app.schemas.model import ModelConfig, clean_model_name, clean_version
from app.schemas.project import clean_identifier
from app.schemas.source_import import (
    ImportedResourceListResponse,
    ImportedResourceResponse,
    ProviderProfileResponse,
    SourceImportExecuteRequest,
    SourceImportListResponse,
    SourceImportResponse,
    SourceImportSelection,
    SourceScanRequest,
    SourceStatusResponse,
    UnexusProjectResponse,
)
from app.schemas.training import TrainingJobResponse
from app.services import artifact_service, audit_service, checkpoint_service, tokenizer_service
from app.services.model_params import estimate_parameters


logger = logging.getLogger("genesis.source_import")


class _ComponentFailure(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        issues: list[str] | None = None,
        items: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.issues = issues or []
        self.items = items or []


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _owned_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == owner_id))
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def _require_import(db: Session, owner_id: str, import_id: str) -> SourceImport:
    row = db.scalar(select(SourceImport).where(SourceImport.id == import_id, SourceImport.owner_id == owner_id))
    if row is None:
        raise AppError(status_code=404, code="source_import_not_found", message="Import record not found.")
    return row


def _response(row: SourceImport) -> SourceImportResponse:
    return SourceImportResponse(
        id=row.id,
        project_id=row.project_id,
        provider=row.provider,
        original_project_identifier=row.original_project_identifier,
        source_label=row.source_label,
        source_directory_id=row.source_directory_id,
        source_dir=row.source_dir,
        source_kind=row.source_kind,
        importer_version=row.importer_version,
        status=row.status,
        inventory=list(row.inventory or []),
        rejected_entries=list(row.rejected_entries or []),
        preview=dict(row.preview or {}),
        selection=dict(row.selection or {}),
        report=dict(row.report or {}),
        warnings=list(row.warnings or []),
        error_code=row.error_code,
        error_message=row.error_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
    )


def _resource_response(row: ImportedResource) -> ImportedResourceResponse:
    return ImportedResourceResponse(
        id=row.id,
        import_id=row.import_id,
        project_id=row.project_id,
        provider=row.provider,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        original_project_identifier=row.original_project_identifier,
        source_directory_id=row.source_directory_id,
        source_label=row.source_label,
        source_relative_path=row.source_relative_path,
        source_sha256=row.source_sha256,
        importer_version=row.importer_version,
        verification_status=row.verification_status,
        warnings=list(row.warnings or []),
        details=dict(row.details or {}),
        created_at=row.created_at,
    )


def _infer_project_identifier(
    preview: dict[str, Any],
    payload: SourceScanRequest,
    source_label: str,
) -> tuple[str, str]:
    if payload.project_identifier:
        return payload.project_identifier, "user_supplied"
    architecture = preview.get("architecture") or {}
    original = architecture.get("original_config") if isinstance(architecture, dict) else None
    if isinstance(original, dict):
        for key in ("project_identifier", "project_id", "model_identifier", "model_id"):
            value = original.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:80], "source_config"
    if payload.provider == UNEXUS_PROVIDER:
        return UNEXUS_PROFILE["model_identifier"], "documented_profile"
    return source_label[:80], "source_label"


def source_status() -> SourceStatusResponse:
    settings = get_settings()
    configured = (settings.unexus_source_dir or "").strip()
    if not configured:
        return SourceStatusResponse(
            source_configured=False,
            provider=UNEXUS_PROVIDER,
            source_dir=None,
            source_label=None,
            source_available=False,
            message=(
                "GENESIS_UNEXUS_SOURCE_DIR is not configured. The workspace owner can set it or supply an "
                "authorized source directory in the import workflow."
            ),
        )
    path = Path(configured).expanduser()
    available = path.exists() and not path.is_symlink() and (path.is_dir() or path.suffix.lower() == ".zip")
    return SourceStatusResponse(
        source_configured=True,
        provider=UNEXUS_PROVIDER,
        source_dir=str(path),
        source_label=path.name or None,
        source_available=available,
        message=(
            "Configured source is available for a read-only scan."
            if available
            else "Configured source is missing, is a symbolic link, or is not a directory/ZIP archive."
        ),
    )


def provider_profile() -> ProviderProfileResponse:
    from app.importer.datasets import _parquet_available

    return ProviderProfileResponse(
        provider=UNEXUS_PROVIDER,
        importer_version=IMPORTER_VERSION,
        documented_profile=UNEXUS_PROFILE,
        supported_dataset_formats=list(SUPPORTED_DATASET_FORMATS),
        parquet_supported=_parquet_available(),
        note=(
            "The ON-U-001 profile is documented reference metadata, not proof of source contents. "
            "Importers are provider-generic; unexus enables ON-U-001 comparisons."
        ),
    )


def _validate_scan_path(payload: SourceScanRequest, *, allow_external_path: bool) -> None:
    """Reject user-supplied paths outside the configured authorized source root.

    Normal users may only scan the configured ``GENESIS_UNEXUS_SOURCE_DIR`` root or
    paths inside it. An arbitrary server path is an operator capability, and even
    then it must stay inside the configured root when one exists.
    """

    if payload.source_path is None:
        return
    configured = (get_settings().unexus_source_dir or "").strip()
    if configured:
        try:
            configured_root = Path(configured).expanduser().resolve(strict=True)
            requested_root = Path(payload.source_path).expanduser().resolve(strict=True)
        except OSError:
            # Missing or unreadable paths get the normal source_directory_unavailable error.
            return
        inside = requested_root == configured_root or (
            configured_root.is_dir() and requested_root.is_relative_to(configured_root)
        )
        if not inside:
            raise AppError(
                status_code=403,
                code="source_path_not_allowed",
                message=(
                    "source_path must stay inside the configured authorized source directory "
                    "(GENESIS_UNEXUS_SOURCE_DIR)."
                ),
            )
    elif not allow_external_path:
        raise AppError(
            status_code=403,
            code="source_path_not_allowed",
            message=(
                "Only administrators may scan an arbitrary server path. Omit source_path to use "
                "the configured source, or ask an administrator to configure GENESIS_UNEXUS_SOURCE_DIR."
            ),
        )


def scan_source_import(
    db: Session,
    owner_id: str,
    actor_id: str,
    payload: SourceScanRequest,
    *,
    allow_external_path: bool = False,
) -> SourceImportResponse:
    project = _owned_project(db, owner_id, payload.project_id)
    _validate_scan_path(payload, allow_external_path=allow_external_path)
    try:
        access = SourceAccess.open(payload.source_path)
    except AppError:
        raise
    with access:
        inventory, rejected, stats = scan_source(access)
        preview = build_preview(access, inventory, rejected, stats, provider=payload.provider)
        identifier, identifier_source = _infer_project_identifier(preview, payload, access.label)
        preview["project_identifier"] = identifier
        preview["source"]["original_project_identifier"] = identifier
        preview["source"]["identifier_source"] = identifier_source
        # Treat rejected entries as visible warnings, never silently skipped files.
        for entry in rejected:
            text = f"{entry.get('relative_path')}: {entry.get('message')}"
            if text not in preview["warnings"]:
                preview["warnings"].append(text)
        now = utcnow()
        row = SourceImport(
            id=new_id(),
            owner_id=owner_id,
            project_id=project.id,
            provider=payload.provider,
            original_project_identifier=identifier,
            source_label=access.label,
            source_directory_id=access.source_directory_id,
            source_dir=str(access.root),
            source_kind=access.kind,
            importer_version=IMPORTER_VERSION,
            status="scanned",
            inventory=inventory,
            rejected_entries=rejected,
            preview=preview,
            selection={},
            report={},
            warnings=list(preview.get("warnings") or []),
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="import.scanned",
            resource_type="source_import",
            resource_id=row.id,
            summary=(
                f"Scanned read-only source '{access.label}' ({len(inventory)} files, {len(rejected)} rejected) "
                f"for {payload.provider} import into project {project.name}."
            ),
            details={
                "project_id": project.id,
                "provider": payload.provider,
                "original_project_identifier": identifier,
                "source_directory_id": access.source_directory_id,
                "files_discovered": len(inventory),
                "files_rejected": len(rejected),
                "read_only": True,
            },
        )
        db.commit()
        db.refresh(row)
        return _response(row)


def list_source_imports(
    db: Session,
    owner_id: str,
    *,
    project_id: str | None = None,
    provider: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SourceImportListResponse:
    conditions = [SourceImport.owner_id == owner_id]
    if project_id:
        conditions.append(SourceImport.project_id == project_id)
    if provider:
        conditions.append(SourceImport.provider == provider)
    total = db.scalar(select(func.count(SourceImport.id)).where(*conditions)) or 0
    rows = list(
        db.scalars(
            select(SourceImport)
            .where(*conditions)
            .order_by(SourceImport.created_at.desc(), SourceImport.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return SourceImportListResponse(items=[_response(row) for row in rows], total=total, limit=limit, offset=offset)


def get_source_import(db: Session, owner_id: str, import_id: str) -> SourceImportResponse:
    return _response(_require_import(db, owner_id, import_id))


def _artifact_keys() -> set[str]:
    store = artifact_service.get_store()
    root = Path(store.root)
    keys: set[str] = set()
    hash_root = root / "sha256"
    if hash_root.is_dir():
        for prefix in hash_root.iterdir():
            if not prefix.is_dir() or len(prefix.name) != 2:
                continue
            for path in prefix.iterdir():
                if path.is_file() and len(path.name) == 64:
                    keys.add(f"sha256/{prefix.name}/{path.name}")
    return keys


def _cleanup_new_artifacts(db: Session, keys_before: set[str]) -> None:
    keys_after = _artifact_keys()
    new_keys = keys_after - keys_before
    if not new_keys:
        return
    store = artifact_service.get_store()
    for key in sorted(new_keys):
        remaining = db.scalar(select(func.count(Artifact.id)).where(Artifact.storage_key == key)) or 0
        if remaining == 0:
            try:
                store.remove(key)
            except Exception:
                pass


def _add_resource(
    db: Session,
    rec: SourceImport,
    *,
    resource_type: str,
    resource_id: str,
    relative_path: str,
    source_sha256: str | None,
    verification_status: str,
    warnings: list[str] | None = None,
    details: dict[str, Any] | None = None,
) -> ImportedResource:
    row = ImportedResource(
        id=new_id(),
        owner_id=rec.owner_id,
        import_id=rec.id,
        project_id=rec.project_id,
        provider=rec.provider,
        resource_type=resource_type,
        resource_id=resource_id,
        original_project_identifier=rec.original_project_identifier,
        source_directory_id=rec.source_directory_id,
        source_label=rec.source_label,
        source_relative_path=relative_path[:512],
        source_sha256=source_sha256,
        importer_version=IMPORTER_VERSION,
        verification_status=verification_status,
        warnings=list(warnings or []),
        details=dict(details or {}),
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def _media_type(filename: str, fallback: str = "application/octet-stream") -> str:
    guessed = mimetypes.guess_type(filename)[0]
    return guessed or fallback


def _store_source_file(
    db: Session,
    owner_id: str,
    access: SourceAccess,
    rel_path: str,
    *,
    kind: str,
    filename: str | None = None,
    media_type: str | None = None,
) -> Artifact:
    safe_name = (filename or Path(rel_path).name)[:255]
    media = media_type or _media_type(safe_name)
    temp_path: Path | None = None
    try:
        if access.kind == "directory":
            source_path = access._safe_disk_path(rel_path)
            if not source_path.is_file() or source_path.is_symlink():
                raise AppError(422, "source_unreadable", "The source file cannot be stored safely.")
        else:
            temp_path = _spool_to_temp(access, rel_path, access.limits.max_file_bytes)
            source_path = temp_path
        artifact = artifact_service.store_file(
            db,
            owner_id,
            source_path,
            kind=kind,
            filename=safe_name,
            media_type=media,
        )
        return artifact
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _source_inventory_map(inventory: list[dict[str, Any]], *, include_rejected: bool = False) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for item in inventory:
        result[str(item.get("relative_path"))] = item.get("sha256")
    return result


def _verify_source_unchanged(rec: SourceImport, access: SourceAccess) -> tuple[bool, list[str]]:
    current, current_rejected, _stats = scan_source(access)
    expected = _source_inventory_map(rec.inventory or [])
    actual = _source_inventory_map(current)
    # Files rejected at scan time (special files, unsafe archive members) are still part of the
    # authorized source snapshot; changes to them must also be detected.
    for item in rec.rejected_entries or []:
        rel = str(item.get("relative_path") or "")
        if rel:
            expected.setdefault(rel, None)
    for item in current_rejected:
        rel = str(item.get("relative_path") or "")
        if rel:
            actual.setdefault(rel, None)
    problems: list[str] = []
    for rel, sha in expected.items():
        if rel not in actual:
            problems.append(f"Source file '{rel}' was removed since the scan.")
        elif actual[rel] != sha:
            problems.append(f"Source file '{rel}' changed since the scan.")
    for rel in actual:
        if rel not in expected:
            problems.append(f"Source file '{rel}' was added since the scan.")
    return not problems, problems


def _component_tokenizer(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    access: SourceAccess,
    preview: dict[str, Any],
    selection: SourceImportSelection,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    component = preview.get("components", {}).get("tokenizer") or {}
    tokprev = preview.get("tokenizer") or {}
    if not component.get("importable"):
        issues = list(component.get("issues") or [])
        if not tokprev.get("available"):
            raise _ComponentFailure(
                "tokenizer_unavailable",
                "No verified tokenizer artifact is available; the tokenizer was not imported or fabricated. "
                + " ".join(issues[:2]),
                issues=issues,
            )
        raise _ComponentFailure(
            "tokenizer_unverified",
            "Tokenizer artifact could not be verified by real encode/decode tests: " + " ".join(issues[:2]),
            issues=issues,
        )
    rel = tokprev.get("source_file")
    if not rel:
        raise _ComponentFailure("tokenizer_unavailable", "Tokenizer preview has no source file.")
    settings = get_settings()
    data = access.read_bytes(rel, max_bytes=settings.max_tokenizer_file_bytes)
    digest = hashlib.sha256(data).hexdigest()
    expected_sha = tokprev.get("source_sha256")
    if expected_sha and digest != expected_sha:
        raise _ComponentFailure("source_changed", "Tokenizer file changed after the scan; re-scan the source.")
    from app.engine.tokenizers import get_adapter

    sample = "Hola mundo uNexus genesis"
    try:
        adapter = get_adapter("bpe")
        imported = adapter.validate_import(data, max_bytes=settings.max_tokenizer_file_bytes)
        inspection = adapter.inspect(data, sample)
    except Exception as exc:
        raise _ComponentFailure(
            "tokenizer_incompatible", f"Tokenizer validation failed at import time: {str(exc)[:300]}"
        ) from None
    if not inspection.token_ids or not inspection.decoded:
        raise _ComponentFailure(
            "tokenizer_unverified", "Tokenizer encode/decode verification did not return real tokens and text."
        )
    identifier = sanitize_identifier(f"{rec.original_project_identifier}-tokenizer", prefix="unexus-tokenizer")
    version = "v1" if rec.provider == UNEXUS_PROVIDER else "v0.1"
    duplicate = db.scalar(
        select(Tokenizer.id).where(
            Tokenizer.project_id == project.id,
            Tokenizer.identifier == identifier,
            Tokenizer.version == version,
        )
    )
    if duplicate is not None:
        raise _ComponentFailure(
            "tokenizer_conflict",
            f"Tokenizer '{identifier}' version '{version}' already exists in this project; existing versions are never overwritten.",
        )
    artifact = artifact_service.store_bytes(
        db,
        owner_id,
        data,
        kind="tokenizer",
        filename=f"{identifier}-{version}.tokenizer.json",
        media_type="application/json",
    )
    provenance = {
        "origin": "source_import",
        "importer_version": IMPORTER_VERSION,
        "provider": rec.provider,
        "import_id": rec.id,
        "original_project_identifier": rec.original_project_identifier,
        "source_directory_id": rec.source_directory_id,
        "source_label": rec.source_label,
        "source_relative_path": rel,
        "source_sha256": digest,
        "original_filename": Path(rel).name,
        "preserved_unchanged": True,
        "verification_status": "verified",
        "engine": imported.engine,
        "engine_version": imported.engine_version,
        "warnings": list(tokprev.get("warnings") or []),
        "languages_verified": False,
        "documented_profile": tokprev.get("documented_profile"),
        "encode_decode_verified": True,
    }
    training_config = {
        key: value
        for key, value in dict(imported.training_config).items()
        if key not in ("vocab", "vocab_entries", "tokens", "merges")
        and not (isinstance(value, (list, dict)) and len(value) > 64)
    }
    training_config["vocabulary_preserved_in_artifact"] = True
    now = utcnow()
    tokenizer_id = new_id()
    row = Tokenizer(
        id=tokenizer_id,
        owner_id=owner_id,
        project_id=project.id,
        name=f"{rec.original_project_identifier} tokenizer"[:80],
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
    db.flush()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="tokenizer.imported",
        resource_type="tokenizer",
        resource_id=tokenizer_id,
        summary=(
            f"Imported {imported.algorithm} tokenizer {identifier} {version} with "
            f"{imported.vocab_size:,} vocabulary entries from '{rel}'."
        ),
        details={
            "project_id": project.id,
            "import_id": rec.id,
            "source_relative_path": rel,
            "sha256": digest,
            "algorithm": imported.algorithm,
            "vocab_size": imported.vocab_size,
            "encode_decode_verified": True,
            "source_preserved": True,
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="tokenizer",
        resource_id=row.id,
        relative_path=rel,
        source_sha256=digest,
        verification_status="verified",
        warnings=list(tokprev.get("warnings") or []),
        details={
            "identifier": row.identifier,
            "version": row.version,
            "algorithm": row.algorithm,
            "vocab_size": row.vocab_size,
            "artifact_id": artifact.id,
            "artifact_sha256": artifact.sha256,
            "encode_decode_verified": True,
            "compatibility": tokprev.get("compatibility"),
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="artifact",
        resource_id=artifact.id,
        relative_path=rel,
        source_sha256=digest,
        verification_status="verified",
        details={"artifact_kind": "tokenizer", "filename": artifact.filename, "sha256": artifact.sha256},
    )
    items = [
        {
            "component": "tokenizer",
            "status": "verified",
            "resource_id": tokenizer_id,
            "message": f"Registered tokenizer {identifier} {version} ({imported.vocab_size:,} tokens, encode/decode verified).",
            "warnings": list(tokprev.get("warnings") or []),
            "issues": [],
        }
    ]
    return items, {"tokenizer_id": tokenizer_id, "tokenizer_identifier": identifier, "tokenizer_version": version}


def _component_architecture(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    access: SourceAccess,
    preview: dict[str, Any],
    selection: SourceImportSelection,
    ctx: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    component = preview.get("components", {}).get("architecture") or {}
    arch = preview.get("architecture") or {}
    if not component.get("importable") or not arch.get("normalized_config"):
        raise _ComponentFailure(
            "architecture_incompatible",
            "No validated architecture configuration is available: "
            + " ".join((component.get("issues") or arch.get("issues") or ["missing configuration"])[:3]),
            issues=list(component.get("issues") or arch.get("issues") or []),
        )
    source_file = arch.get("source_file")
    if not source_file:
        raise _ComponentFailure("architecture_incompatible", "Architecture preview has no source file.")
    config_model = ModelConfig.model_validate(arch["normalized_config"])
    source_bytes = access.read_bytes(source_file)
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    if arch.get("source_sha256") and source_sha != arch["source_sha256"]:
        raise _ComponentFailure("source_changed", "Architecture configuration changed after the scan; re-scan the source.")
    identifier_text = selection.model_identifier or rec.original_project_identifier
    try:
        identifier = clean_identifier(sanitize_identifier(identifier_text, prefix="unexus-model"))
    except ValueError as exc:
        raise _ComponentFailure("model_identifier_invalid", str(exc)) from None
    try:
        name = clean_model_name(selection.model_name or f"{rec.original_project_identifier} Imported Model"[:80])
    except ValueError as exc:
        raise _ComponentFailure("model_name_invalid", str(exc)) from None
    try:
        version_label = clean_version(selection.model_version or "v0.1")
    except ValueError as exc:
        raise _ComponentFailure("model_version_invalid", str(exc)) from None
    duplicate = db.scalar(
        select(RegisteredModel.id).where(
            RegisteredModel.project_id == project.id, RegisteredModel.identifier == identifier
        )
    )
    if duplicate is not None:
        raise _ComponentFailure(
            "model_identifier_taken",
            f"A model with identifier '{identifier}' already exists in this project; existing models are never overwritten.",
        )
    linked_tokenizer = None
    warnings = list(arch.get("warnings") or [])
    tok_id = ctx.get("tokenizer_id")
    if tok_id:
        try:
            linked_tokenizer = tokenizer_service.validate_model_tokenizer(
                db, owner_id, project.id, tok_id, config_model
            )
        except AppError as exc:
            warnings.append(
                "Tokenizer was imported but not linked to the model because compatibility validation failed: " + exc.message
            )
            linked_tokenizer = None
    else:
        warnings.append("Model imported without a linked tokenizer because no verified tokenizer was imported.")
    breakdown = estimate_parameters(config_model).model_dump(mode="json")
    config_artifact = artifact_service.store_bytes(
        db,
        owner_id,
        source_bytes,
        kind="model_config",
        filename=f"{identifier}-{version_label}.source-config.json",
        media_type="application/json",
    )
    now = utcnow()
    series = "U" if (rec.provider == UNEXUS_PROVIDER or identifier.startswith("on-u")) else "custom"
    model_id = new_id()
    version_id = new_id()
    description = (
        f"Imported from {rec.provider} source '{rec.source_label}' ({rec.original_project_identifier}). "
        f"Field provenance: "
        + ", ".join(f"{key}={value}" for key, value in sorted((arch.get("field_sources") or {}).items()))
    )[:4000]
    model = RegisteredModel(
        id=model_id,
        owner_id=owner_id,
        project_id=project.id,
        name=name,
        identifier=identifier,
        series=series,
        description=description,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(model)
    db.flush()
    model_version = ModelVersion(
        id=version_id,
        model_id=model_id,
        version=version_label,
        config=config_model.model_dump(mode="json"),
        param_count=int(breakdown["total"]),
        param_breakdown=breakdown,
        tokenizer_id=linked_tokenizer.id if linked_tokenizer is not None else None,
        created_at=now,
    )
    db.add(model_version)
    db.flush()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="model.imported",
        resource_type="model",
        resource_id=model_id,
        summary=(
            f"Imported model {name} ({identifier} {version_label}, {series}-Series, {breakdown['total']:,} parameters) "
            f"from '{source_file}'."
        ),
        details={
            "project_id": project.id,
            "import_id": rec.id,
            "identifier": identifier,
            "version": version_label,
            "series": series,
            "parameter_count": breakdown["total"],
            "source_relative_path": source_file,
            "source_sha256": source_sha,
            "tokenizer_id": linked_tokenizer.id if linked_tokenizer is not None else None,
            "field_sources": arch.get("field_sources"),
            "discrepancies": arch.get("discrepancies"),
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="model",
        resource_id=model_id,
        relative_path=source_file,
        source_sha256=source_sha,
        verification_status="verified",
        warnings=warnings,
        details={
            "identifier": identifier,
            "version": version_label,
            "series": series,
            "architecture": config_model.architecture,
            "parameter_count": breakdown["total"],
            "model_version_id": version_id,
            "tokenizer_id": linked_tokenizer.id if linked_tokenizer is not None else None,
            "field_sources": arch.get("field_sources"),
            "discrepancies": arch.get("discrepancies"),
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="model_version",
        resource_id=version_id,
        relative_path=source_file,
        source_sha256=source_sha,
        verification_status="verified",
        warnings=warnings,
        details={
            "model_id": model_id,
            "version": version_label,
            "config": config_model.model_dump(mode="json"),
            "param_count": breakdown["total"],
            "param_breakdown": breakdown,
            "tokenizer_id": linked_tokenizer.id if linked_tokenizer is not None else None,
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="artifact",
        resource_id=config_artifact.id,
        relative_path=source_file,
        source_sha256=source_sha,
        verification_status="verified",
        details={
            "artifact_kind": "model_config",
            "filename": config_artifact.filename,
            "sha256": config_artifact.sha256,
            "original_bytes_preserved": True,
        },
    )
    item = {
        "component": "architecture",
        "status": "verified",
        "resource_id": model_id,
        "message": (
            f"Imported model {name} ({identifier} {version_label}) with {breakdown['total']:,} parameters."
        ),
        "warnings": warnings,
        "issues": [],
    }
    return [item], {
        "model_id": model_id,
        "model_version_id": version_id,
        "model_identifier": identifier,
        "model_version_label": version_label,
        "model_config": config_model.model_dump(mode="json"),
        "model_series": series,
    }


def _import_one_dataset_group(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    access: SourceAccess,
    group: dict[str, Any],
    *,
    text_field: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if group.get("compatibility") == "Incompatible":
        raise _ComponentFailure(
            "dataset_incompatible",
            f"Dataset '{group.get('identifier')}' is incompatible: " + " ".join((group.get("issues") or [])[:3]),
            issues=list(group.get("issues") or []),
        )
    formats = {str(file_entry.get("format") or "").lower() for file_entry in group.get("files", [])}
    if len(formats) != 1:
        raise _ComponentFailure("dataset_format_unsupported", "Mixed-format dataset groups are not imported as one version.")
    fmt = next(iter(formats))
    if fmt not in SUPPORTED_DATASET_FORMATS:
        raise _ComponentFailure(
            "dataset_format_unsupported",
            f"Dataset format '{fmt}' is not supported by the installed dependencies or Genesis dataset versions.",
        )
    identifier = sanitize_identifier(str(group.get("identifier") or "dataset"), prefix="dataset")
    existing = db.scalar(
        select(Dataset).where(Dataset.project_id == project.id, Dataset.identifier == identifier)
    )
    if existing is not None:
        raise _ComponentFailure(
            "dataset_identifier_taken",
            f"Dataset '{identifier}' already exists in this project; existing datasets are never overwritten.",
        )
    group_name = str(group.get("name") or identifier)[:80]
    now = utcnow()
    dataset = Dataset(
        id=new_id(),
        owner_id=owner_id,
        project_id=project.id,
        name=group_name,
        identifier=identifier,
        description=(
            f"Imported from {rec.provider} source '{rec.source_label}' ({rec.original_project_identifier}); "
            "original bytes preserved unchanged. No automatic cleaning or record removal was applied."
        ),
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(dataset)
    db.flush()
    items: list[dict[str, Any]] = []
    versions_created: list[dict[str, Any]] = []
    group_base_version = str(group.get("version") or "v1")
    for file_index, file_entry in enumerate(group.get("files", []), start=1):
        rel = file_entry["path"]
        if rec.original_project_identifier and len(group["files"]) == 1:
            version_label = sanitize_version(group_base_version)
        else:
            suffix = str(file_entry.get("split") or Path(rel).stem)
            version_label = sanitize_version(f"{group_base_version}-{suffix}-{file_index}")
        duplicate_version = db.scalar(
            select(DatasetVersion.id).where(
                DatasetVersion.dataset_id == dataset.id, DatasetVersion.version == version_label
            )
        )
        if duplicate_version is not None:
            raise _ComponentFailure(
                "dataset_version_conflict",
                f"Dataset '{identifier}' version '{version_label}' already exists; existing versions are never overwritten.",
            )
        artifact = _store_source_file(
            db,
            owner_id,
            access,
            rel,
            kind="dataset_source",
            filename=Path(rel).name[:255],
            media_type=_media_type(rel),
        )
        expected_sha = file_entry.get("sha256")
        if expected_sha and artifact.sha256 != expected_sha:
            raise _ComponentFailure("source_changed", f"Dataset file '{rel}' changed after the scan; re-scan the source.")
        split_manifest: dict[str, int] | None = None
        issues: list[str] = []
        record_count = duplicate_count = malformed_count = empty_count = 0
        char_count = 0
        split_counts: dict[str, int] = {}
        seen_hashes: set[str] = set()
        version_id = new_id()
        version = DatasetVersion(
            id=version_id,
            dataset_id=dataset.id,
            version=version_label,
            format=fmt,
            source_artifact_id=artifact.id,
            source_filename=Path(rel).name[:255],
            text_field=text_field,
            notes=(
                f"Source-imported from relative path '{rel}' (import {rec.id}); original bytes preserved. "
                "Duplicates, malformed records and empty records are counted, never silently removed."
            ),
            byte_size=artifact.size_bytes,
            sha256=artifact.sha256,
            encoding="utf-8",
            record_count=0,
            duplicate_count=0,
            malformed_count=0,
            empty_count=0,
            char_count=0,
            issues=[],
            split_manifest=None,
            split_created_at=None,
            created_at=now,
        )
        db.add(version)
        db.flush()
        batch: list[dict[str, Any]] = []
        record_index = 0
        settings = get_settings()
        try:
            for row in iter_dataset_records(
                access, rel, fmt, text_field=text_field, default_split=file_entry.get("split")
            ):
                if row.get("_empty"):
                    continue
                if row.get("error"):
                    malformed_count += 1
                    if len(issues) < 50:
                        issues.append({"line": int(row.get("line_no") or 0), "reason": str(row["error"])[:500]})
                    continue
                if row.get("empty"):
                    empty_count += 1
                    continue
                text = row["text"]
                record_count += 1
                if record_count > settings.max_dataset_records:
                    raise _ComponentFailure(
                        "dataset_record_limit_exceeded",
                        f"Dataset file '{rel}' exceeds the configured maximum of {settings.max_dataset_records:,} records.",
                    )
                char_count += len(text)
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                is_duplicate = digest in seen_hashes
                if is_duplicate:
                    duplicate_count += 1
                else:
                    seen_hashes.add(digest)
                split = row.get("split")
                split = split if split in SPLIT_VALUES else None
                if split:
                    split_counts[split] = split_counts.get(split, 0) + 1
                batch.append(
                    {
                        "version_id": version_id,
                        "record_index": record_index,
                        "line_no": int(row.get("line_no") or record_index + 1),
                        "text": text,
                        "char_count": len(text),
                        "content_hash": digest,
                        "is_duplicate": is_duplicate,
                        "split": split,
                    }
                )
                record_index += 1
                if len(batch) >= 500:
                    db.execute(insert(DatasetRecord), batch)
                    batch = []
            if batch:
                db.execute(insert(DatasetRecord), batch)
        except DatasetReadError as exc:
            raise _ComponentFailure("dataset_unreadable", f"{rel}: {exc.message}") from None
        except _ComponentFailure:
            raise
        except AppError:
            raise
        version.record_count = record_count
        version.duplicate_count = duplicate_count
        version.malformed_count = malformed_count
        version.empty_count = empty_count
        version.char_count = char_count
        version.issues = issues
        if any(name in SPLIT_VALUES for name in split_counts):
            split_manifest = {name: count for name, count in split_counts.items() if name in SPLIT_VALUES}
            from app.schemas.dataset import SplitCounts, SplitManifest, SplitRatios

            train_count = int(split_counts.get("train", 0))
            validation_count = int(split_counts.get("validation", 0))
            test_count = int(split_counts.get("test", 0))
            total_split = max(1, train_count + validation_count + test_count)
            train_pct = round(100 * train_count / total_split)
            validation_pct = round(100 * validation_count / total_split)
            if train_pct + validation_pct > 100:
                validation_pct = max(0, 100 - train_pct)
            test_pct = max(0, 100 - train_pct - validation_pct)
            # Preserve the source-declared split labels and their real counts. The
            # existing M3 SplitManifest schema identifies its hashed-split contract,
            # so ratios/counts record what the source actually contained.
            manifest = SplitManifest(
                seed=0,
                ratios=SplitRatios(train=train_pct, validation=validation_pct, test=test_pct),
                counts=SplitCounts(train=train_count, validation=validation_count, test=test_count),
                duplicates_excluded=False,
                source_sha256=version.sha256,
            )
            version.split_manifest = manifest.model_dump(mode="json")
            version.split_created_at = now
            warnings_extra = (
                "Source-declared split labels were preserved on records; the stored split manifest "
                "records source counts/ratios and marks duplicates_excluded=false."
            )
            if len(issues) < 50:
                entry = {"line": 0, "reason": warnings_extra}
                if entry not in issues:
                    issues.append(entry)
        db.flush()
        warnings = list(group.get("warnings") or [])
        if duplicate_count:
            warnings.append(f"{duplicate_count} duplicate record(s) kept and marked.")
        if malformed_count:
            warnings.append(f"{malformed_count} malformed record(s) counted; valid records preserved.")
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="dataset.imported",
            resource_type="dataset_version",
            resource_id=version_id,
            summary=(
                f"Imported dataset {identifier} {version_label} ({fmt}, {record_count:,} records, "
                f"{duplicate_count:,} duplicates) from '{rel}'."
            ),
            details={
                "project_id": project.id,
                "import_id": rec.id,
                "dataset_id": dataset.id,
                "version": version_label,
                "format": fmt,
                "record_count": record_count,
                "duplicate_count": duplicate_count,
                "malformed_count": malformed_count,
                "empty_count": empty_count,
                "token_count": group.get("token_count"),
                "source_relative_path": rel,
                "sha256": artifact.sha256,
            },
        )
        if file_index == 1:
            _add_resource(
                db,
                rec,
                resource_type="dataset",
                resource_id=dataset.id,
                relative_path=file_entry["path"],
                source_sha256=file_entry.get("sha256"),
                verification_status="verified",
                warnings=warnings,
                details={
                    "identifier": dataset.identifier,
                    "name": dataset.name,
                    "compatibility": group.get("compatibility"),
                    "files": [entry["path"] for entry in group.get("files", [])],
                },
            )
        _add_resource(
            db,
            rec,
            resource_type="dataset_version",
            resource_id=version_id,
            relative_path=rel,
            source_sha256=artifact.sha256,
            verification_status="verified",
            warnings=warnings,
            details={
                "dataset_id": dataset.id,
                "identifier": identifier,
                "version": version_label,
                "format": fmt,
                "record_count": record_count,
                "duplicate_count": duplicate_count,
                "malformed_count": malformed_count,
                "empty_count": empty_count,
                "char_count": char_count,
                "token_count": group.get("token_count"),
                "token_count_method": group.get("token_count_method"),
                "split_manifest": split_manifest,
                "split_counts": group.get("split_counts"),
                "source_artifact_id": artifact.id,
                "source_artifact_sha256": artifact.sha256,
                "compatibility": group.get("compatibility"),
            },
        )
        _add_resource(
            db,
            rec,
            resource_type="artifact",
            resource_id=artifact.id,
            relative_path=rel,
            source_sha256=artifact.sha256,
            verification_status="verified",
            details={"artifact_kind": "dataset_source", "filename": artifact.filename, "sha256": artifact.sha256},
        )
        items.append(
            {
                "component": "dataset",
                "dataset_identifier": identifier,
                "version": version_label,
                "status": "verified",
                "resource_id": version_id,
                "dataset_id": dataset.id,
                "message": (
                    f"Imported dataset {identifier} {version_label} ({record_count:,} records, "
                    f"{duplicate_count:,} duplicates, {malformed_count:,} malformed, {empty_count:,} empty)."
                ),
                "warnings": warnings,
                "issues": issues,
            }
        )
        versions_created.append(
            {
                "dataset_id": dataset.id,
                "dataset_version_id": version_id,
                "version": version_label,
                "identifier": identifier,
                "format": fmt,
                "record_count": record_count,
                "artifact_id": artifact.id,
                "artifact_sha256": artifact.sha256,
                "split_manifest": split_manifest,
            }
        )
        group["_version_ids"] = [*(group.get("_version_ids") or []), version_id]
    return items, {"dataset_versions_created": versions_created}


def _component_datasets(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    access: SourceAccess,
    preview: dict[str, Any],
    selection: SourceImportSelection,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    datasets = preview.get("datasets") or {}
    groups = list(datasets.get("groups") or [])
    if selection.dataset_identifiers:
        wanted = {sanitize_identifier(value, prefix="dataset") for value in selection.dataset_identifiers}
        groups = [group for group in groups if sanitize_identifier(str(group.get("identifier")), prefix="dataset") in wanted]
        if not groups:
            raise _ComponentFailure("dataset_not_found", "None of the selected dataset identifiers were discovered in the source.")
    if not groups:
        raise _ComponentFailure(
            "dataset_unavailable",
            "No dataset files were discovered in the source. "
            + " ".join((datasets.get("warnings") or [])[:2]),
            issues=list(datasets.get("warnings") or []),
        )
    items: list[dict[str, Any]] = []
    created: list[dict[str, Any]] = []
    for group in groups:
        keys_before = _artifact_keys()
        try:
            with db.begin_nested():
                group_items, updates = _import_one_dataset_group(
                    db,
                    owner_id,
                    actor_id,
                    rec,
                    project,
                    access,
                    group,
                    text_field=group.get("text_field"),
                )
            items.extend(group_items)
            created.extend(updates.get("dataset_versions_created", []))
        except _ComponentFailure as exc:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "dataset",
                    "dataset_identifier": group.get("identifier"),
                    "status": "failed",
                    "code": exc.code,
                    "message": exc.message,
                    "issues": exc.issues,
                    "warnings": [],
                }
            )
        except AppError as exc:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "dataset",
                    "dataset_identifier": group.get("identifier"),
                    "status": "failed",
                    "code": exc.code,
                    "message": exc.message,
                    "issues": [],
                    "warnings": [],
                }
            )
        except Exception:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "dataset",
                    "dataset_identifier": group.get("identifier"),
                    "status": "failed",
                    "code": "dataset_import_failed",
                    "message": "The dataset group could not be imported because of an unexpected storage or validation error.",
                    "issues": [],
                    "warnings": [],
                }
            )
    updates: dict[str, Any] = {"dataset_versions_created": created}
    if created:
        # Prefer a version with a training split or the first created version.
        primary = next(
            (entry for entry in created if entry.get("split_manifest") is None or "train" in entry["split_manifest"]),
            created[0],
        )
        updates["pipeline_candidate"] = primary
    if not any(item.get("status") == "verified" for item in items):
        # Surface component-level failure for the final status/report.
        first = next((item for item in items if item.get("status") == "failed"), None)
        if first is not None:
            raise _ComponentFailure(first.get("code", "dataset_import_failed"), first.get("message", "Dataset import failed."), issues=first.get("issues", []))
    return items, updates


def _component_weights(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    access: SourceAccess,
    preview: dict[str, Any],
    selection: SourceImportSelection,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    weights = preview.get("weights") or {}
    entries = list(weights.get("weights") or [])
    if not entries:
        raise _ComponentFailure("weights_unavailable", "No model weight files were discovered in the source.")
    items: list[dict[str, Any]] = []
    for entry in entries:
        rel = entry["relative_path"]
        if not entry.get("valid"):
            items.append(
                {
                    "component": "weights",
                    "status": "failed",
                    "code": "weights_invalid",
                    "message": f"Weights '{rel}' failed safetensors integrity validation.",
                    "resource_id": None,
                    "issues": list(entry.get("issues") or []),
                    "warnings": [],
                }
            )
            continue
        if not entry.get("loadable") or entry.get("compatibility") not in COMPATIBLE_STATES:
            warnings = list(entry.get("issues") or [])
            if entry.get("compatibility") == "Unverified":
                # Preserve unverified weights as artifacts but never claim loadability.
                try:
                    artifact = _store_source_file(
                        db,
                        owner_id,
                        access,
                        rel,
                        kind="other",
                        filename=Path(rel).name[:255],
                        media_type="application/x-safetensors",
                    )
                except AppError as exc:
                    items.append(
                        {
                            "component": "weights",
                            "status": "failed",
                            "code": exc.code,
                            "message": exc.message,
                            "resource_id": None,
                            "issues": [],
                            "warnings": [],
                        }
                    )
                    continue
                if entry.get("sha256") and artifact.sha256 != entry["sha256"]:
                    raise _ComponentFailure("source_changed", f"Weights file '{rel}' changed after the scan; re-scan the source.")
                _add_resource(
                    db,
                    rec,
                    resource_type="artifact",
                    resource_id=artifact.id,
                    relative_path=rel,
                    source_sha256=artifact.sha256,
                    verification_status="checksum_verified",
                    warnings=["Weights were stored but not claimed loadable: tensor compatibility against an architecture could not be verified."],
                    details={
                        "artifact_kind": "weights",
                        "format": "safetensors",
                        "filename": artifact.filename,
                        "sha256": artifact.sha256,
                        "tensor_count": entry.get("tensor_count"),
                        "parameter_count": entry.get("parameter_count"),
                        "loadable": False,
                        "validation": entry.get("validation"),
                    },
                )
                items.append(
                    {
                        "component": "weights",
                        "status": "unverified",
                        "resource_id": artifact.id,
                        "message": f"Weights '{rel}' were preserved as an artifact but loadability is unverified.",
                        "issues": warnings,
                        "warnings": warnings,
                    }
                )
            else:
                items.append(
                    {
                        "component": "weights",
                        "status": "failed",
                        "code": "weights_incompatible",
                        "message": f"Weights '{rel}' are not compatible with the imported architecture: " + " ".join(warnings[:3]),
                        "resource_id": None,
                        "issues": warnings,
                        "warnings": [],
                    }
                )
            continue
        try:
            artifact = _store_source_file(
                db,
                owner_id,
                access,
                rel,
                kind="other",
                filename=Path(rel).name[:255],
                media_type="application/x-safetensors",
            )
        except AppError as exc:
            items.append(
                {
                    "component": "weights",
                    "status": "failed",
                    "code": exc.code,
                    "message": exc.message,
                    "resource_id": None,
                    "issues": [],
                    "warnings": [],
                }
            )
            continue
        if entry.get("sha256") and artifact.sha256 != entry["sha256"]:
            raise _ComponentFailure("source_changed", f"Weights file '{rel}' changed after the scan; re-scan the source.")
        warnings = list(entry.get("warnings") or [])
        validation = entry.get("validation") or {}
        _add_resource(
            db,
            rec,
            resource_type="artifact",
            resource_id=artifact.id,
            relative_path=rel,
            source_sha256=artifact.sha256,
            verification_status="verified",
            warnings=warnings,
            details={
                "artifact_kind": "weights",
                "format": "safetensors",
                "filename": artifact.filename,
                "sha256": artifact.sha256,
                "tensor_count": entry.get("tensor_count"),
                "parameter_count": entry.get("parameter_count"),
                "weight_parameter_count": validation.get("weight_parameter_count"),
                "expected_parameter_count": validation.get("expected_parameter_count"),
                "loadable": bool(entry.get("loadable")),
                "tensor_validation": {
                    "missing_tensors": validation.get("missing_tensors", []),
                    "unexpected_tensors": validation.get("unexpected_tensors", []),
                    "shape_mismatches": validation.get("shape_mismatches", []),
                },
                "compatibility": entry.get("compatibility"),
            },
        )
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="weights.imported",
            resource_type="artifact",
            resource_id=artifact.id,
            summary=(
                f"Imported safetensors weights '{rel}' ({entry.get('tensor_count')} tensors, "
                f"{entry.get('parameter_count'):,} values) into the Artifact Store without modifying the source."
            ),
            details={
                "project_id": project.id,
                "import_id": rec.id,
                "sha256": artifact.sha256,
                "loadable": True,
                "source_relative_path": rel,
            },
        )
        items.append(
            {
                "component": "weights",
                "status": "verified",
                "resource_id": artifact.id,
                "message": (
                    f"Stored safetensors '{rel}' ({entry.get('tensor_count')} tensors); tensor names and shapes "
                    "match the imported architecture."
                ),
                "issues": [],
                "warnings": warnings,
            }
        )
    if not any(item.get("status") in ("verified", "unverified") for item in items):
        first = next((item for item in items if item.get("status") == "failed"), None)
        if first is not None:
            raise _ComponentFailure(first.get("code", "weights_invalid"), first.get("message", "Weight import failed."), issues=first.get("issues", []))
    return items, {}


def _select_training_config(preview: dict[str, Any]) -> TrainingConfig | None:
    tc = preview.get("training_config") or {}
    if tc.get("status") != "verified" or not isinstance(tc.get("normalized_config"), dict):
        return None
    try:
        return TrainingConfig.model_validate(tc["normalized_config"])
    except Exception:
        return None


def _component_training_history(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    project: Project,
    preview: dict[str, Any],
    ctx: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    history = preview.get("training_history") or {}
    comp = preview.get("components", {}).get("training_history") or {}
    if not comp.get("importable"):
        raise _ComponentFailure(
            "training_history_unavailable",
            "No importable training history metadata was discovered: " + " ".join((history.get("issues") or [])[:2]),
            issues=list(history.get("issues") or []),
        )
    training_config = _select_training_config(preview)
    if training_config is None:
        raise _ComponentFailure(
            "training_config_unavailable",
            "Training history cannot be registered as a historical run without a validated training configuration. "
            + " ".join(((preview.get("training_config") or {}).get("issues") or [])[:2]),
            issues=list((preview.get("training_config") or {}).get("issues") or []),
        )
    missing = [
        label
        for label, key in (
            ("model", "model_id"),
            ("model_version", "model_version_id"),
            ("tokenizer", "tokenizer_id"),
            ("dataset_version", "pipeline_candidate"),
            ("pipeline_run", "pipeline_run_id"),
            ("pipeline_artifact", "pipeline_artifact_id"),
        )
        if not ctx.get(key)
    ]
    if missing:
        raise _ComponentFailure(
            "training_dependencies_missing",
            "Historical training run was not registered because dependent imported resources are missing: "
            + ", ".join(missing)
            + ". The imported historical run must reference real model, tokenizer, dataset, and pipeline artifacts.",
        )
    model = db.get(RegisteredModel, ctx["model_id"])
    version = db.get(ModelVersion, ctx["model_version_id"])
    dataset_version_id = ctx.get("dataset_version_id") or (ctx.get("pipeline_candidate") or {}).get("dataset_version_id")
    dataset_version = db.get(DatasetVersion, dataset_version_id) if dataset_version_id else None
    pipeline = db.get(DatasetPipelineRun, ctx["pipeline_run_id"])
    tokenizer = db.get(Tokenizer, ctx["tokenizer_id"])
    artifact = db.get(Artifact, ctx["pipeline_artifact_id"])
    dataset = db.get(Dataset, dataset_version.dataset_id) if dataset_version is not None else None
    if not all([model, version, dataset_version, dataset, pipeline, tokenizer, artifact]):
        raise _ComponentFailure("training_dependencies_missing", "A dependent imported resource disappeared before historical run registration.")
    model_config = ModelConfig.model_validate(version.config)
    hash_value = config_hash(training_config, model_config)
    config_payload = training_config.model_dump(mode="json")
    summary = dict(history.get("summary") or {})
    metrics = list(history.get("metrics") or [])
    source_file = (history.get("files") or [None])[0] or "training_history"
    started_at = _parse_iso(summary.get("started_at"))
    finished_at = _parse_iso(summary.get("finished_at"))
    now = utcnow()
    raw_status = str(summary.get("status") or "unknown").lower()
    status_map = {
        "completed": "completed",
        "complete": "completed",
        "finished": "completed",
        "done": "completed",
        "success": "completed",
        "failed": "failed",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "interrupted": "interrupted",
    }
    job_status = status_map.get(raw_status, "completed")
    warnings: list[str] = []
    if raw_status not in status_map:
        warnings.append(
            f"Source training status was '{raw_status or 'missing'}'; the historical run is registered as completed metadata with that caveat."
        )
    steps = summary.get("steps")
    current_step = int(steps) if isinstance(steps, int) and steps >= 0 else 0
    epoch_value = summary.get("epoch")
    if not isinstance(epoch_value, int) or epoch_value < 0:
        epochs = [metric.get("epoch") for metric in metrics if isinstance(metric.get("epoch"), int)]
        epoch_value = max(epochs) if epochs else 0
    tokens_processed = summary.get("tokens_seen")
    if not isinstance(tokens_processed, int) or tokens_processed < 0:
        tokens_processed = max(
            [metric.get("tokens_processed") for metric in metrics if isinstance(metric.get("tokens_processed"), int)]
            or [0]
        )
        if not summary.get("tokens_seen"):
            warnings.append("Source did not report tokens_seen; the historical progress preserves the last reported metric value or 0.")
    precision = training_config.precision
    strategy = "sft" if training_config.training_type == "supervised_fine_tuning" else "causal_lm"
    dataset_snapshot = {
        "dataset": {
            "dataset_id": dataset.id,
            "name": dataset.name,
            "identifier": dataset.identifier,
            "dataset_version_id": dataset_version.id,
            "version": dataset_version.version,
            "source_sha256": dataset_version.sha256,
            "record_count": dataset_version.record_count,
        },
        "pipeline_run": {
            "pipeline_run_id": pipeline.id,
            "status": pipeline.status,
            "config_hash": pipeline.config_hash,
            "sequence_length": pipeline.sequence_length,
            "sequence_count": pipeline.sequence_count,
            "total_tokens": pipeline.total_tokens,
            "split_stats": dict(pipeline.split_stats or {}),
        },
        "artifact": {
            "artifact_id": artifact.id,
            "sha256": artifact.sha256,
            "size_bytes": artifact.size_bytes,
            "filename": artifact.filename,
            "media_type": artifact.media_type,
        },
        "tokenizer": {
            "tokenizer_id": tokenizer.id,
            "identifier": tokenizer.identifier,
            "version": tokenizer.version,
            "algorithm": tokenizer.algorithm,
            "actual_vocab_size": tokenizer.actual_vocab_size,
            "artifact_sha256": tokenizer.artifact_sha256,
        },
        "origin": "imported_historical",
    }
    model_snapshot = {
        "model_id": model.id,
        "identifier": model.identifier,
        "version": version.version,
        "series": model.series,
        "architecture": model_config.architecture,
        "param_count": version.param_count,
        "source_import_id": rec.id,
    }
    strategy_snapshot = {
        "key": strategy,
        "training_type": training_config.training_type,
        "origin": "imported_historical",
        "genesis_executed": False,
    }
    result_metadata = {
        "imported_historical": True,
        "historical": True,
        "execution_origin": "imported_historical",
        "genesis_executed": False,
        "genesis_resumed": False,
        "metrics_origin": "source_reported",
        "source_reported": summary,
        "source_file": source_file,
        "source_provenance": {
            "import_id": rec.id,
            "original_project_identifier": rec.original_project_identifier,
            "source_directory_id": rec.source_directory_id,
            "source_relative_path": source_file,
            "source_sha256": next((item.get("sha256") for item in rec.inventory if item.get("relative_path") == source_file), None),
            "importer_version": IMPORTER_VERSION,
        },
        "distinction_note": (
            "This is an imported historical uNexus training run reported by the source. Genesis did not execute or resume it."
        ),
        "warnings": warnings,
    }
    reproducibility = {
        "origin": "imported_historical",
        "genesis_executed": False,
        "config_format": "genesis.training.v1",
        "config_hash": hash_value,
        "seed": training_config.seed,
        "dataset_artifact_sha256": artifact.sha256,
        "pipeline_config_hash": pipeline.config_hash,
        "tokenizer_artifact_sha256": tokenizer.artifact_sha256,
        "model_version_id": version.id,
    }
    job_mirror_id = new_id()
    training_job_id = new_id()
    mirror = Job(
        id=job_mirror_id,
        owner_id=owner_id,
        project_id=project.id,
        kind="training.run",
        title=f"Imported historical run: {model.identifier} {version.version}"[:160],
        state=job_status,
        params={
            "training_job_id": training_job_id,
            "model_id": model.id,
            "model_version_id": version.id,
            "dataset_version_id": dataset_version.id,
            "pipeline_run_id": pipeline.id,
            "tokenizer_id": tokenizer.id,
            "strategy": strategy,
            "config_hash": hash_value,
            "imported_historical": True,
        },
        result=result_metadata,
        created_at=started_at or now,
        started_at=started_at,
        finished_at=finished_at,
    )
    db.add(mirror)
    db.flush()
    job = TrainingJob(
        id=training_job_id,
        owner_id=owner_id,
        project_id=project.id,
        model_id=model.id,
        model_version_id=version.id,
        dataset_id=dataset.id,
        dataset_version_id=dataset_version.id,
        pipeline_run_id=pipeline.id,
        tokenizer_id=tokenizer.id,
        job_id=job_mirror_id,
        status=job_status,
        strategy=strategy,
        optimizer=training_config.optimizer,
        lr_schedule=training_config.lr_schedule,
        config_hash=hash_value,
        training_config=config_payload,
        model_config=model_config.model_dump(mode="json"),
        model_snapshot=model_snapshot,
        dataset_snapshot=dataset_snapshot,
        strategy_snapshot=strategy_snapshot,
        sequence_length=training_config.sequence_length,
        micro_batch_size=training_config.micro_batch_size,
        gradient_accumulation_steps=training_config.gradient_accumulation_steps,
        max_steps=training_config.max_steps,
        max_epochs=training_config.max_epochs,
        requested_device=training_config.device,
        assigned_device=None,
        device_used=None,
        precision=precision,
        precision_used=None,
        cpu_fallback_used=False,
        current_epoch=int(epoch_value),
        current_step=current_step,
        tokens_processed=int(tokens_processed),
        train_loss=summary.get("train_loss"),
        validation_loss=summary.get("validation_loss"),
        throughput_tokens_per_second=summary.get("throughput_tokens_per_second"),
        dataset_summary=dataset_snapshot,
        result_metadata=result_metadata,
        reproducibility=reproducibility,
        dispatch_requested=False,
        attempt_count=0,
        created_at=started_at or now,
        updated_at=finished_at or now,
        started_at=started_at,
        finished_at=finished_at,
    )
    db.add(job)
    db.flush()
    metric_count = 0
    for metric in metrics:
        timestamp = _parse_iso(metric.get("timestamp")) or finished_at or now
        db.add(
            TrainingMetric(
                training_job_id=training_job_id,
                owner_id=owner_id,
                kind=metric["kind"],
                step=int(metric["step"]),
                epoch=int(metric.get("epoch") or 0),
                loss=float(metric["loss"]),
                learning_rate=metric.get("learning_rate"),
                grad_norm=metric.get("grad_norm"),
                tokens_processed=int(metric.get("tokens_processed") or 0),
                tokens_per_second=metric.get("tokens_per_second"),
                created_at=timestamp,
            )
        )
        metric_count += 1
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="training.historical_imported",
        resource_type="training_job",
        resource_id=training_job_id,
        summary=(
            f"Registered imported historical training run {summary.get('run_name', 'run')} "
            f"({metric_count} source-reported metrics); Genesis did not execute or resume it."
        ),
        details={
            "project_id": project.id,
            "import_id": rec.id,
            "execution_origin": "imported_historical",
            "genesis_executed": False,
            "source_reported": True,
            "source_relative_path": source_file,
            "metrics": metric_count,
            "steps": current_step,
            "max_steps": training_config.max_steps,
        },
    )
    _add_resource(
        db,
        rec,
        resource_type="training_job",
        resource_id=training_job_id,
        relative_path=source_file,
        source_sha256=result_metadata["source_provenance"]["source_sha256"],
        verification_status="verified",
        warnings=warnings,
        details={
            "execution_origin": "imported_historical",
            "genesis_executed": False,
            "metrics_origin": "source_reported",
            "metric_count": metric_count,
            "source_status": raw_status,
            "summary": summary,
            "job_id": job_mirror_id,
            "config_hash": hash_value,
            "metrics_recalculated_by_genesis": [],
        },
    )
    item = {
        "component": "training_history",
        "status": "verified",
        "resource_id": training_job_id,
        "message": (
            f"Registered imported historical training run as completed metadata with {metric_count} source-reported metric rows; "
            "Genesis did not execute this run."
        ),
        "warnings": warnings + list(history.get("warnings") or []),
        "issues": [],
    }
    return [item], {
        "training_job_id": training_job_id,
        "training_job": job,
        "training_config": training_config,
        "config_hash": hash_value,
        "job_snapshot": dataset_snapshot,
        "job_mirror_id": job_mirror_id,
        "model_snapshot": model_snapshot,
        "strategy_snapshot": strategy_snapshot,
        "history_summary": summary,
        "history_metrics": metrics,
    }


def _component_checkpoints(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    preview: dict[str, Any],
    ctx: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checkpoints = preview.get("checkpoints") or {}
    plans = list(checkpoints.get("plans") or [])
    serialization = list(checkpoints.get("serialization_files") or [])
    items: list[dict[str, Any]] = []
    # Report unsafe or inspection-only serialization files explicitly.
    for serial in serialization:
        if serial.get("format") == "torch_zip" and serial.get("safe_structure"):
            items.append(
                {
                    "component": "checkpoint_inspection",
                    "status": "inspection_only",
                    "resource_id": None,
                    "source_relative_path": serial.get("relative_path"),
                    "message": (
                        "PyTorch ZIP checkpoint was structurally inspected without executing pickle code; "
                        "training state was not recovered and no resumability is claimed."
                    ),
                    "warnings": list(serial.get("warnings") or []),
                    "issues": list(serial.get("issues") or []),
                }
            )
        elif not serial.get("safe_structure"):
            items.append(
                {
                    "component": "checkpoint_security",
                    "status": "failed",
                    "code": "unsafe_checkpoint_rejected",
                    "resource_id": None,
                    "source_relative_path": serial.get("relative_path"),
                    "message": "Unsafe PyTorch/pickle checkpoint rejected: " + " ".join((serial.get("issues") or [])[:2]),
                    "issues": list(serial.get("issues") or []),
                    "warnings": [],
                }
            )
    convertible = [plan for plan in plans if plan.get("status") in ("full_resumable", "weights_only", "weights_only_fallback")]
    if not convertible:
        # If plans exist only as inspection-only/incompatible, report each with clear status.
        if plans:
            for plan in plans:
                if plan.get("status") == "inspection_only":
                    items.append(
                        {
                            "component": "checkpoint",
                            "status": "inspection_only",
                            "resource_id": None,
                            "message": "Source checkpoint is inspection-only: " + " ".join((plan.get("warnings") or plan.get("issues") or [])[:2]),
                            "warnings": list(plan.get("warnings") or []),
                            "issues": list(plan.get("issues") or []),
                        }
                    )
                else:
                    items.append(
                        {
                            "component": "checkpoint",
                            "status": "failed",
                            "code": "checkpoint_incompatible",
                            "resource_id": None,
                            "message": f"Checkpoint '{plan.get('descriptor_path')}' cannot be converted: "
                            + " ".join((plan.get("issues") or plan.get("warnings") or ["missing safe weights"])[:3]),
                            "issues": list(plan.get("issues") or []),
                            "warnings": list(plan.get("warnings") or []),
                        }
                    )
        if not items:
            raise _ComponentFailure("checkpoints_unavailable", "No checkpoint metadata or checkpoint files were discovered.")
        if any(item.get("status") == "failed" for item in items) and not any(item.get("status") == "inspection_only" for item in items):
            raise _ComponentFailure(
                "checkpoint_incompatible",
                "No checkpoint could be safely converted; see failed checkpoint items.",
                items=items,
            )
        return items, {}

    missing = [
        label
        for label, key in (
            ("model", "model_id"),
            ("model_version", "model_version_id"),
            ("tokenizer", "tokenizer_id"),
            ("pipeline_run", "pipeline_run_id"),
            ("pipeline_artifact", "pipeline_artifact_id"),
            ("historical_training_job", "training_job_id"),
        )
        if not ctx.get(key)
    ]
    if missing:
        raise _ComponentFailure(
            "checkpoint_dependencies_missing",
            "Checkpoint conversion requires real imported model, tokenizer, dataset pipeline, and historical training run references; missing: "
            + ", ".join(missing),
        )
    job = db.get(TrainingJob, ctx["training_job_id"])
    model = db.get(RegisteredModel, ctx["model_id"])
    version = db.get(ModelVersion, ctx["model_version_id"])
    tokenizer = db.get(Tokenizer, ctx["tokenizer_id"])
    pipeline = db.get(DatasetPipelineRun, ctx["pipeline_run_id"])
    pipeline_artifact = db.get(Artifact, ctx["pipeline_artifact_id"])
    dataset_version = db.get(DatasetVersion, ctx["dataset_version_id"])
    if not all([job, model, version, tokenizer, pipeline, pipeline_artifact, dataset_version]):
        raise _ComponentFailure("checkpoint_dependencies_missing", "A dependent imported resource disappeared before checkpoint conversion.")
    assert job is not None and model is not None and version is not None and tokenizer is not None
    assert pipeline is not None and pipeline_artifact is not None and dataset_version is not None
    from app.importer.scanner import SourceAccess as _SourceAccess

    # Re-open the source is handled by caller; use the descriptor info and preview only for
    # metadata, while file staging happens through the artifact store/source in caller scope.
    # ctx carries an active read-only accessor injected by execute_import.
    access: SourceAccess = ctx["_access"]
    descriptors_by_path = {d["descriptor_path"]: d for d in checkpoints.get("descriptors") or []}
    weight_entries = {entry["relative_path"]: entry for entry in (preview.get("weights") or {}).get("weights", [])}
    storage = CheckpointStorage(get_settings().artifact_root)
    created_ids: list[str] = []
    latest_candidate: tuple[int, str] | None = None
    for plan in convertible:
        keys_before = _artifact_keys()
        try:
            with db.begin_nested():
                descriptor = descriptors_by_path.get(plan["descriptor_path"])
                if descriptor is None:
                    raise _ComponentFailure("checkpoint_descriptor_missing", "Checkpoint descriptor metadata is missing.")
                weights_rel = plan.get("weights")
                weight_entry = weight_entries.get(weights_rel) if weights_rel else None
                if not weights_rel or not weight_entry or not weight_entry.get("loadable"):
                    raise _ComponentFailure("checkpoint_weights_unavailable", "Checkpoint has no verified loadable safetensors weights.")
                source_state = None
                tensor_infos_used: dict[str, Any] = {}
                if plan.get("status") == "full_resumable":
                    state_check = inspect_safe_state_files(access, plan.get("state"), plan.get("state_tensors"))
                    if not state_check.get("valid") or not state_check.get("resumable") or not isinstance(state_check.get("state"), dict):
                        raise _ComponentFailure(
                            "checkpoint_state_invalid",
                            "Full checkpoint state failed safe validation: " + " ".join((state_check.get("issues") or [])[:3]),
                            issues=list(state_check.get("issues") or []),
                        )
                    source_state = state_check["state"]
                    tensor_infos_used = state_check.get("tensor_infos") or {}
                checkpoint_id = new_id()
                staging = storage.staging_dir(checkpoint_id)
                model_dst = staging / "model.safetensors"
                tmp_archive: Path | None = None
                try:
                    # Copy source weights safely to staging, verifying checksum matches the scan/import preview.
                    temp_source: Path | None = None
                    try:
                        if access.kind == "directory":
                            src_weights = access._safe_disk_path(weights_rel)
                        else:
                            temp_source = _spool_to_temp(access, weights_rel, access.limits.max_file_bytes)
                            src_weights = temp_source
                        if weight_entry.get("sha256") and CheckpointStorage.file_sha256(src_weights) != weight_entry["sha256"]:
                            raise _ComponentFailure("source_changed", f"Weights '{weights_rel}' changed after the scan; re-scan the source.")
                        shutil.copyfile(src_weights, model_dst)
                    finally:
                        if temp_source is not None:
                            try:
                                temp_source.unlink(missing_ok=True)
                            except OSError:
                                pass
                    weights_bytes_path = model_dst
                    weights_sha = CheckpointStorage.file_sha256(weights_bytes_path)
                    weights_size = weights_bytes_path.stat().st_size
                    from app.importer.weights import parse_safetensors

                    with open(weights_bytes_path, "rb") as handle:
                        header_probe = handle.read(8)
                        if len(header_probe) < 8:
                            raise _ComponentFailure("checkpoint_state_invalid", "Copied model weights are not valid safetensors.")
                        (header_len,) = __import__("struct").unpack("<Q", header_probe)
                        header_probe += handle.read(header_len)
                    try:
                        parse_safetensors(header_probe, data_len=weights_size)
                    except ValueError as exc:
                        raise _ComponentFailure("checkpoint_state_invalid", f"Copied model weights failed safetensors validation: {exc}") from None
                    files: dict[str, CheckpointFileInfo] = {
                        "model.safetensors": CheckpointFileInfo(name="model.safetensors", sha256=weights_sha, size_bytes=weights_size)
                    }
                    checkpoint_type = "full" if plan.get("status") == "full_resumable" else "weights_only"
                    now = utcnow()
                    descriptor_created = _parse_iso(descriptor.get("created_at")) or now
                    manifest_progress: dict[str, Any]
                    manifest_metrics: list[dict[str, Any]] = []
                    if checkpoint_type == "full":
                        assert source_state is not None
                        state_payload = build_genesis_state_payload(
                            source_state,
                            tensor_infos_used,
                            job_id=job.id,
                            config_hash=job.config_hash,
                        )
                        state_bytes = json.dumps(
                            state_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
                        ).encode("utf-8")
                        storage.write_atomic_bytes(staging / "state.json", state_bytes)
                        files["state.json"] = CheckpointFileInfo(
                            name="state.json",
                            sha256=hashlib.sha256(state_bytes).hexdigest(),
                            size_bytes=len(state_bytes),
                        )
                        if plan.get("state_tensors"):
                            state_tensors_path = staging / "state_tensors.safetensors"
                            temp_tensors: Path | None = None
                            try:
                                if access.kind == "directory":
                                    src_tensors = access._safe_disk_path(plan["state_tensors"])
                                else:
                                    temp_tensors = _spool_to_temp(access, plan["state_tensors"], access.limits.max_file_bytes)
                                    src_tensors = temp_tensors
                                shutil.copyfile(src_tensors, state_tensors_path)
                            finally:
                                if temp_tensors is not None:
                                    try:
                                        temp_tensors.unlink(missing_ok=True)
                                    except OSError:
                                        pass
                            tensors_sha = CheckpointStorage.file_sha256(state_tensors_path)
                            tensors_size = state_tensors_path.stat().st_size
                            with open(state_tensors_path, "rb") as handle:
                                tensor_prefix = handle.read(8)
                                if len(tensor_prefix) < 8:
                                    raise _ComponentFailure("checkpoint_state_invalid", "State tensors are not valid safetensors.")
                                (tlen,) = __import__("struct").unpack("<Q", tensor_prefix)
                                tensor_probe = tensor_prefix + handle.read(tlen)
                            try:
                                parse_safetensors(tensor_probe, data_len=tensors_size)
                            except ValueError as exc:
                                raise _ComponentFailure("checkpoint_state_invalid", f"State tensors failed validation: {exc}") from None
                            files["state_tensors.safetensors"] = CheckpointFileInfo(
                                name="state_tensors.safetensors", sha256=tensors_sha, size_bytes=tensors_size
                            )
                        raw_progress = dict(source_state.get("progress") or {})
                        raw_metrics = raw_progress.pop("metrics", [])
                        if isinstance(raw_metrics, list):
                            manifest_metrics = [item for item in raw_metrics if isinstance(item, dict)]
                        manifest_progress = {key: value for key, value in raw_progress.items() if key != "metrics"}
                    else:
                        raw_progress = {}
                        manifest_progress = {
                            "step": descriptor.get("step", 0),
                            "epoch": descriptor.get("epoch", 0),
                            "tokens_processed": descriptor.get("tokens_processed", 0),
                            "train_loss": descriptor.get("train_loss"),
                            "validation_loss": descriptor.get("validation_loss"),
                            "restore_supported": False,
                        }
                    rng_components: dict[str, bool] = {}
                    if checkpoint_type == "full" and isinstance(source_state, dict):
                        rng = source_state.get("rng_state")
                        if isinstance(rng, dict):
                            rng_components = {str(key): value is not None for key, value in rng.items()}
                    manifest = CheckpointManifest(
                        checkpoint_id=checkpoint_id,
                        owner_id=owner_id,
                        project_id=rec.project_id,
                        training_job_id=job.id,
                        model_id=model.id,
                        model_version_id=version.id,
                        checkpoint_type=checkpoint_type,
                        trigger=str(descriptor.get("trigger") or "manual"),
                        resumable=checkpoint_type == "full",
                        step=int(descriptor.get("step") or 0),
                        epoch=int(descriptor.get("epoch") or 0),
                        tokens_processed=int(descriptor.get("tokens_processed") or 0),
                        created_at=descriptor_created,
                        train_loss=descriptor.get("train_loss"),
                        validation_loss=descriptor.get("validation_loss"),
                        best_validation_loss=descriptor.get("best_validation_loss"),
                        config_hash=job.config_hash,
                        strategy=job.strategy,
                        precision=job.precision,
                        device="imported",
                        architecture=ModelConfig.model_validate(version.config).architecture,
                        architecture_config=dict(version.config),
                        training_config=dict(job.training_config or {}),
                        model_snapshot=dict(job.model_snapshot or {}),
                        dataset_snapshot=dict(job.dataset_snapshot or {}),
                        strategy_snapshot=dict(job.strategy_snapshot or {}),
                        dataset_version_id=dataset_version.id,
                        pipeline_run_id=pipeline.id,
                        dataset_artifact_id=pipeline_artifact.id,
                        dataset_artifact_sha256=pipeline_artifact.sha256,
                        tokenizer_id=tokenizer.id,
                        tokenizer_version=tokenizer.version,
                        tokenizer_algorithm=tokenizer.algorithm,
                        tokenizer_vocab_size=int(tokenizer.actual_vocab_size or tokenizer.vocab_size),
                        tokenizer_artifact_sha256=tokenizer.artifact_sha256 or "",
                        progress=manifest_progress,
                        metrics=manifest_metrics,
                        rng_components=rng_components,
                        files=files,
                    )
                    manifest_bytes = manifest.canonical_json().encode("utf-8")
                    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
                    storage.write_atomic_bytes(staging / "manifest.json", manifest_bytes)
                    tmp_dir = Path(get_settings().artifact_root) / "tmp"
                    tmp_dir.mkdir(parents=True, exist_ok=True)
                    tmp_archive = tmp_dir / f".import-{checkpoint_id}.gckpt.tmp"
                    storage.package_directory(staging, tmp_archive)
                    artifact = artifact_service.store_file(
                        db,
                        owner_id,
                        tmp_archive,
                        kind="checkpoint",
                        filename=f"{checkpoint_id}.gckpt",
                        media_type=CHECKPOINT_MEDIA_TYPE,
                    )
                    checkpoint_row = Checkpoint(
                        id=checkpoint_id,
                        owner_id=owner_id,
                        project_id=rec.project_id,
                        training_job_id=job.id,
                        model_id=model.id,
                        model_version_id=version.id,
                        artifact_id=artifact.id,
                        checkpoint_type=checkpoint_type,
                        trigger=str(descriptor.get("trigger") or "manual"),
                        is_latest=False,
                        is_best=bool(descriptor.get("trigger") == "best" and checkpoint_type == "full"),
                        pinned=False,
                        pinned_at=None,
                        step=int(descriptor.get("step") or 0),
                        epoch=int(descriptor.get("epoch") or 0),
                        tokens_processed=int(descriptor.get("tokens_processed") or 0),
                        train_loss=descriptor.get("train_loss"),
                        validation_loss=descriptor.get("validation_loss"),
                        best_validation_loss=descriptor.get("best_validation_loss"),
                        config_hash=job.config_hash,
                        strategy=job.strategy,
                        precision=job.precision,
                        device="imported",
                        resumable=checkpoint_type == "full",
                        format_version=CHECKPOINT_FORMAT_VERSION,
                        contract_version=CHECKPOINT_CONTRACT_VERSION,
                        manifest_hash=manifest_hash,
                        manifest=manifest.model_dump(mode="json"),
                        artifact_sha256=artifact.sha256,
                        artifact_size_bytes=artifact.size_bytes,
                        weights_sha256=weights_sha,
                        weights_size_bytes=weights_size,
                        state_sha256=files["state.json"].sha256 if "state.json" in files else None,
                        state_size_bytes=files["state.json"].size_bytes if "state.json" in files else None,
                        verification_status="pending",
                        last_verified_at=None,
                        verification_error=None,
                        created_at=descriptor_created,
                        updated_at=now,
                    )
                    db.add(checkpoint_row)
                    db.flush()
                    validation = CheckpointValidator().verify_bundle(
                        artifact_service.get_store().path_for(artifact.storage_key),
                        expected_sha256=artifact.sha256,
                        expected_size_bytes=artifact.size_bytes,
                        expected_manifest_hash=manifest_hash,
                        expected_fields={
                            "checkpoint_id": checkpoint_id,
                            "training_job_id": job.id,
                            "checkpoint_type": checkpoint_type,
                            "trigger": manifest.trigger,
                            "step": manifest.step,
                            "epoch": manifest.epoch,
                            "config_hash": job.config_hash,
                            "resumable": manifest.resumable,
                        },
                    )
                    if not validation.ok:
                        raise _ComponentFailure(
                            "checkpoint_verification_failed",
                            "Converted checkpoint failed Genesis M5 verification: " + "; ".join(validation.errors[:3]),
                            issues=validation.errors,
                        )
                    checkpoint_row.verification_status = "verified"
                    checkpoint_row.last_verified_at = now
                    checkpoint_row.verification_error = None
                    db.flush()
                    audit_service.record(
                        db,
                        owner_id=owner_id,
                        actor_id=actor_id,
                        action="checkpoint.imported",
                        resource_type="checkpoint",
                        resource_id=checkpoint_id,
                        summary=(
                            f"Converted imported {checkpoint_type} checkpoint at step {manifest.step} into the native "
                            f"Genesis M5 format ({'resumable full state' if manifest.resumable else 'weights-only, non-resumable'})."
                        ),
                        details={
                            "project_id": rec.project_id,
                            "import_id": rec.id,
                            "training_job_id": job.id,
                            "checkpoint_type": checkpoint_type,
                            "resumable": manifest.resumable,
                            "trigger": manifest.trigger,
                            "step": manifest.step,
                            "epoch": manifest.epoch,
                            "source_descriptor": plan["descriptor_path"],
                            "source_weights": weights_rel,
                            "source_sha256": weight_entry.get("sha256"),
                            "manifest_hash": manifest_hash,
                            "verification_status": "verified",
                        },
                    )
                    warnings = list(plan.get("warnings") or [])
                    _add_resource(
                        db,
                        rec,
                        resource_type="checkpoint",
                        resource_id=checkpoint_id,
                        relative_path=plan["descriptor_path"],
                        source_sha256=descriptor.get("descriptor_sha256"),
                        verification_status="verified",
                        warnings=warnings,
                        details={
                            "checkpoint_type": checkpoint_type,
                            "resumable": manifest.resumable,
                            "step": manifest.step,
                            "epoch": manifest.epoch,
                            "tokens_processed": manifest.tokens_processed,
                            "training_job_id": job.id,
                            "manifest_hash": manifest_hash,
                            "artifact_id": artifact.id,
                            "artifact_sha256": artifact.sha256,
                            "state_components": {
                                "model_weights": True,
                                "optimizer_state": checkpoint_type == "full",
                                "scheduler_state": checkpoint_type == "full",
                                "rng_state": checkpoint_type == "full",
                                "training_config": True,
                                "progress": checkpoint_type == "full",
                            },
                            "missing_state_components": [] if checkpoint_type == "full" else [
                                "optimizer_state", "scheduler_state", "rng_state", "dataset_cursor", "training_progress"
                            ],
                            "source_weights_path": weights_rel,
                            "source_weights_sha256": weight_entry.get("sha256"),
                            "source_state_path": plan.get("state"),
                            "source_state_tensors_path": plan.get("state_tensors"),
                            "converted_from_safe_state": plan.get("status") == "full_resumable",
                            "importer_version": IMPORTER_VERSION,
                        },
                    )
                    _add_resource(
                        db,
                        rec,
                        resource_type="artifact",
                        resource_id=artifact.id,
                        relative_path=weights_rel,
                        source_sha256=weight_entry.get("sha256"),
                        verification_status="verified",
                        warnings=[],
                        details={
                            "artifact_kind": "checkpoint",
                            "filename": artifact.filename,
                            "sha256": artifact.sha256,
                            "generated_from_source": True,
                            "descriptor_path": plan["descriptor_path"],
                        },
                    )
                    created_ids.append(checkpoint_id)
                    items.append(
                        {
                            "component": "checkpoint",
                            "status": "verified",
                            "resource_id": checkpoint_id,
                            "message": (
                                f"Converted '{plan['descriptor_path']}' to native M5 {checkpoint_type} checkpoint at step {manifest.step} "
                                f"({'resumable' if manifest.resumable else 'non-resumable weights-only'}); integrity verified."
                            ),
                            "warnings": warnings,
                            "issues": [],
                        }
                    )
                    if checkpoint_type == "full":
                        candidate = (manifest.step, checkpoint_id)
                        if latest_candidate is None or candidate > latest_candidate:
                            latest_candidate = candidate
                finally:
                    if tmp_archive is not None:
                        try:
                            tmp_archive.unlink(missing_ok=True)
                        except OSError:
                            pass
                    storage.remove_staging(checkpoint_id)
        except _ComponentFailure as exc:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "checkpoint",
                    "status": "failed",
                    "code": exc.code,
                    "resource_id": None,
                    "message": exc.message,
                    "issues": exc.issues,
                    "warnings": [],
                }
            )
        except AppError as exc:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "checkpoint",
                    "status": "failed",
                    "code": exc.code,
                    "resource_id": None,
                    "message": exc.message,
                    "issues": [],
                    "warnings": [],
                }
            )
        except Exception:
            _cleanup_new_artifacts(db, keys_before)
            items.append(
                {
                    "component": "checkpoint",
                    "status": "failed",
                    "code": "checkpoint_conversion_failed",
                    "resource_id": None,
                    "message": "Checkpoint conversion failed while packaging or verifying the native M5 archive.",
                    "issues": [],
                    "warnings": [],
                }
            )
    if latest_candidate is not None:
        row = db.get(Checkpoint, latest_candidate[1])
        if row is not None:
            row.is_latest = True
            db.flush()
    for plan in plans:
        plan_status = plan.get("status")
        if plan_status in ("full_resumable", "weights_only", "weights_only_fallback"):
            continue
        if plan_status == "inspection_only":
            items.append(
                {
                    "component": "checkpoint",
                    "status": "inspection_only",
                    "resource_id": None,
                    "message": "Checkpoint is inspection-only; original file preserved and no conversion attempted.",
                    "warnings": list(plan.get("warnings") or []),
                    "issues": [],
                }
            )
    if not created_ids and not any(item.get("status") == "inspection_only" for item in items):
        first = next((item for item in items if item.get("status") == "failed"), None)
        if first is not None:
            raise _ComponentFailure(first.get("code", "checkpoint_conversion_failed"), first.get("message", "Checkpoint conversion failed."), issues=first.get("issues", []))
    return items, {"checkpoint_ids": created_ids}


def _run_pipeline_stage(
    db: Session,
    owner_id: str,
    actor_id: str,
    rec: SourceImport,
    preview: dict[str, Any],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    candidate = ctx.get("pipeline_candidate")
    training_config = _select_training_config(preview)
    if not candidate or not ctx.get("tokenizer_id") or not ctx.get("model_version_id") or not training_config:
        return {
            "component": "dataset_pipeline",
            "status": "failed",
            "code": "pipeline_dependencies_missing",
            "message": "Dataset pipeline preparation was skipped because the model, tokenizer, dataset, or training config is unavailable.",
            "issues": [],
            "warnings": [],
        }
    model_version = db.get(ModelVersion, ctx["model_version_id"])
    model_config = ModelConfig.model_validate(model_version.config) if model_version is not None else None
    if model_config is None:
        return {
            "component": "dataset_pipeline",
            "status": "failed",
            "code": "pipeline_dependencies_missing",
            "message": "Model configuration is missing for pipeline preparation.",
            "issues": [],
            "warnings": [],
        }
    seq_len = min(int(training_config.sequence_length), int(model_config.context_length), 32)
    seq_len = max(2, seq_len)
    try:
        from app.schemas.dataset_pipeline import DatasetPipelineConfig, DatasetPipelineCreate
        from app.services import dataset_pipeline_service

        payload = DatasetPipelineCreate(
            tokenizer_id=ctx["tokenizer_id"],
            config=DatasetPipelineConfig(
                batch_size=4,
                seed=training_config.seed,
                train_percent=100,
                validation_percent=0,
                test_percent=0,
                duplicate_policy="include",
                normalization="none",
                lowercase=False,
                collapse_whitespace=False,
                empty_policy="skip",
                invalid_policy="skip",
                error_policy="skip",
                shuffle=False,
                shuffle_seed=training_config.seed,
                sequence_length=seq_len,
                truncation="truncate_end",
                padding="none",
                packing=False,
                document_separator="eos",
                add_bos=False,
                add_eos=False,
            ),
        )
        db.commit()  # ensure import rows are visible to the pipeline service's own commit
        response, run_id = dataset_pipeline_service.create_run(
            db,
            owner_id,
            actor_id,
            candidate["dataset_id"],
            candidate["dataset_version_id"],
            payload,
        )
        from app.worker.pipeline_worker import execute_pipeline_run

        execute_pipeline_run(run_id, db.get_bind())
        db.expire_all()
        run = db.get(DatasetPipelineRun, run_id)
        if run is None:
            raise AppError(500, "pipeline_run_missing", "The imported dataset pipeline run disappeared.")
        artifact = db.get(Artifact, run.artifact_id) if run.artifact_id else None
        if run.status != "completed" or artifact is None:
            return {
                "component": "dataset_pipeline",
                "status": "failed",
                "code": run.error_code or "pipeline_failed",
                "resource_id": run_id,
                "message": (
                    "Pipeline preparation for the imported dataset did not complete: "
                    + (run.error_message or f"status {run.status}")
                ),
                "issues": [run.error_message] if run.error_message else [],
                "warnings": [],
                "_run_id": run_id,
                "_artifact_id": None,
            }
        return {
            "component": "dataset_pipeline",
            "status": "verified",
            "resource_id": run_id,
            "message": (
                f"Prepared a real Genesis dataset pipeline artifact for imported dataset '{candidate['identifier']}' "
                f"({run.sequence_count or 0} sequences, {run.total_tokens or 0} tokens, sequence length {seq_len})."
            ),
            "warnings": [],
            "issues": [],
            "_run_id": run_id,
            "_artifact_id": artifact.id,
            "_run_config_hash": run.config_hash,
            "_split_stats": dict(run.split_stats or {}),
        }
    except AppError as exc:
        try:
            db.rollback()
        except Exception:
            pass
        return {
            "component": "dataset_pipeline",
            "status": "failed",
            "code": exc.code,
            "message": exc.message,
            "issues": [],
            "warnings": [],
        }
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return {
            "component": "dataset_pipeline",
            "status": "failed",
            "code": "pipeline_failed",
            "message": "The imported dataset pipeline artifact could not be prepared by the dataset pipeline worker.",
            "issues": [],
            "warnings": [],
        }


def _finalize_report(
    db: Session,
    rec: SourceImport,
    ctx: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    compatibility: dict[str, Any] | None,
    selection: SourceImportSelection,
    started_at: datetime,
) -> SourceImportResponse:
    resources = list(
        db.scalars(
            select(ImportedResource)
            .where(ImportedResource.import_id == rec.id)
            .order_by(ImportedResource.created_at.asc(), ImportedResource.id.asc())
        )
    )
    selected_count = sum(
        1
        for flag in (
            selection.import_architecture,
            selection.import_tokenizer,
            selection.import_datasets,
            selection.import_weights,
            selection.import_checkpoints,
            selection.import_training_history,
        )
        if flag
    )
    failed_items = [item for item in items if item.get("status") == "failed"]
    verified_items = [
        item
        for item in items
        if item.get("component") != "source_scan"
        and item.get("status") in ("verified", "inspection_only", "unverified")
    ]
    if not selected_count or (verified_items and not failed_items):
        status = "completed"
    elif verified_items and failed_items:
        status = "partial"
    elif failed_items or not verified_items:
        status = "failed"
    else:
        status = "completed"
    now = utcnow()
    rec.status = status
    rec.completed_at = now
    rec.updated_at = now
    rec.error_code = None
    rec.error_message = None
    if status == "failed":
        first_failed = failed_items[0] if failed_items else None
        if first_failed is not None:
            rec.error_code = str(first_failed.get("code") or "import_failed")[:64]
            rec.error_message = str(first_failed.get("message") or "Import failed.")[:300]
    report = dict(rec.report or {})
    report.update(
        {
            "importer_version": IMPORTER_VERSION,
            "provider": rec.provider,
            "project_identifier": rec.original_project_identifier,
            "source": report.get("source") or (rec.preview or {}).get("source"),
            "status": status,
            "started_at": _iso(started_at),
            "completed_at": _iso(now),
            "selection": selection.model_dump(mode="json"),
            "items": items,
            "failed_items": failed_items,
            "summary": {
                "selected_components": selected_count,
                "items_total": len(items),
                "items_verified": sum(1 for item in items if item.get("status") == "verified"),
                "items_failed": len(failed_items),
                "items_inspection_only": sum(1 for item in items if item.get("status") == "inspection_only"),
                "items_unverified": sum(1 for item in items if item.get("status") == "unverified"),
                "resources_imported": len(resources),
            },
            "compatibility": compatibility or {},
            "architecture_verification": {
                **((rec.preview or {}).get("architecture") or {}),
            },
            "tokenizer_verification": {
                **((rec.preview or {}).get("tokenizer") or {}),
            },
            "dataset_results": ((rec.preview or {}).get("datasets") or {}),
            "weights_results": ((rec.preview or {}).get("weights") or {}),
            "checkpoint_results": {
                "plans": ((rec.preview or {}).get("checkpoints") or {}).get("plans", []),
                "serialization_files": ((rec.preview or {}).get("checkpoints") or {}).get("serialization_files", []),
            },
            "training_history_results": ((rec.preview or {}).get("training_history") or {}),
            "resources": [_resource_response(row).model_dump(mode="json") for row in resources],
            "verification": {},
            "limitations": [
                "Source files are read-only and never modified, renamed, deleted, or overwritten.",
                "Imported training runs are historical metadata reported by the source; Genesis did not execute or resume them.",
                "Weights-only checkpoints are not resumable; only complete safe full training state with real optimizer/RNG tensors is marked resumable.",
                "PyTorch ZIP checkpoints are structurally inspected without unpickling; automatic conversion requires safetensors weights.",
            ],
        }
    )
    # Verify imported artifacts as part of stage 7; source unchanged verification runs in the verify endpoint.
    try:
        verification = _verify_import_resources(db, rec, include_source=False, commit=False)
    except Exception:
        verification = {"ok": False, "checked": 0, "failed": 0, "items": [], "error": "Verification could not complete."}
    report["verification"] = verification
    report["stages"] = [
        {"stage": "select_source", "status": "completed", "detail": f"source directory id {rec.source_directory_id}"},
        {"stage": "scan_files", "status": "completed", "detail": f"{len(rec.inventory or [])} files inventoried"},
        {"stage": "inspect_compatibility", "status": "completed", "detail": "architecture, tokenizer, datasets, weights, checkpoints and history inspected"},
        {"stage": "preview_import", "status": "completed", "detail": "preview stored at scan time"},
        {"stage": "confirm_import", "status": "completed", "detail": "explicit confirmation recorded"},
        {"stage": "execute_import", "status": "completed" if verified_items else "failed", "detail": f"{len(verified_items)} component item(s) succeeded; {len(failed_items)} failed"},
        {"stage": "verify_artifacts", "status": "completed" if verification.get("ok") else "failed", "detail": f"{verification.get('checked', 0)} resource(s) verified; {verification.get('failed', 0)} failed"},
        {"stage": "register_resources", "status": "completed" if resources else "failed", "detail": f"{len(resources)} provenance link(s) registered"},
        {"stage": "final_report", "status": "completed", "detail": f"import finished with status {status}"},
    ]
    rec.report = report
    rec.warnings = list(dict.fromkeys([*list(rec.warnings or []), *report.get("warnings", [])]))
    db.flush()
    return _response(rec)


def execute_source_import(
    db: Session,
    owner_id: str,
    actor_id: str,
    import_id: str,
    payload: SourceImportExecuteRequest,
) -> SourceImportResponse:
    if payload.confirm is not True:
        raise AppError(
            status_code=422,
            code="import_confirmation_required",
            message="Explicit confirmation (confirm=true) is required before importing from the source.",
            fields=[field_error("confirm", "Set confirm to true after reviewing the preview and compatibility report.")],
        )
    rec = _require_import(db, owner_id, import_id)
    if rec.status != "scanned":
        raise AppError(
            status_code=409,
            code="import_not_executable",
            message=f"This import record is '{rec.status}' and cannot be executed again. Start a new scan to import again.",
        )
    project = _owned_project(db, owner_id, rec.project_id)
    selection = payload.selection
    started_at = utcnow()
    try:
        access = SourceAccess.open(rec.source_dir)
    except AppError as exc:
        raise AppError(status_code=422, code=exc.code, message=exc.message) from None
    with access:
        unchanged, problems = _verify_source_unchanged(rec, access)
        if not unchanged:
            raise AppError(
                status_code=409,
                code="source_changed",
                message="The source changed after the scan. Re-scan before importing; no existing import state was modified.",
                fields=[field_error("source_path", "; ".join(problems[:3]))],
            )
        preview = dict(rec.preview or {})
        now = utcnow()
        rec.status = "importing"
        rec.selection = selection.model_dump(mode="json")
        rec.updated_at = now
        rec.report = {
            "importer_version": IMPORTER_VERSION,
            "provider": rec.provider,
            "project_identifier": rec.original_project_identifier,
            "source": preview.get("source"),
            "status": "importing",
            "started_at": _iso(started_at),
            "selection": selection.model_dump(mode="json"),
            "items": [],
            "resources": [],
            "stages": [{"stage": "scan_verify", "status": "verified", "detail": "source files still match scan checksums"}],
        }
        rec.warnings = list(preview.get("warnings") or [])
        db.commit()
        db.refresh(rec)
        ctx: dict[str, Any] = {"_access": access}
        items: list[dict[str, Any]] = [
            {
                "component": "source_scan",
                "status": "verified",
                "resource_id": rec.id,
                "message": (
                    f"Source unchanged since scan: {len(rec.inventory or [])} inventoried files matched SHA-256; "
                    "source was opened read-only."
                ),
                "issues": [],
                "warnings": [],
            }
        ]

        def run_component(label: str, fn: Callable[[], tuple[list[dict[str, Any]], dict[str, Any]]]) -> None:
            nonlocal rec
            keys_before = _artifact_keys()
            try:
                with db.begin_nested():
                    new_items, updates = fn()
                ctx.update(updates)
                items.extend(new_items)
            except _ComponentFailure as exc:
                _cleanup_new_artifacts(db, keys_before)
                if exc.items:
                    items.extend(exc.items)
                else:
                    items.append(
                        {
                            "component": label,
                            "status": "failed",
                            "code": exc.code,
                            "message": exc.message,
                            "issues": exc.issues,
                            "warnings": [],
                        }
                    )
            except AppError as exc:
                _cleanup_new_artifacts(db, keys_before)
                items.append(
                    {
                        "component": label,
                        "status": "failed",
                        "code": exc.code,
                        "message": exc.message,
                        "issues": [],
                        "warnings": [],
                    }
                )
            except Exception as exc:
                logger.exception("Import component '%s' failed unexpectedly", label)
                _cleanup_new_artifacts(db, keys_before)
                items.append(
                    {
                        "component": label,
                        "status": "failed",
                        "code": f"{label}_import_failed",
                        "message": "The component could not be imported because of an unexpected validation, storage, or database error.",
                        "issues": [],
                        "warnings": [],
                    }
                )

        # Independent base components.
        if selection.import_tokenizer:
            run_component(
                "tokenizer",
                lambda: _component_tokenizer(db, owner_id, actor_id, rec, project, access, preview, selection),
            )
        else:
            items.append({"component": "tokenizer", "status": "not_selected", "message": "Tokenizer import was not selected.", "issues": [], "warnings": []})
        if selection.import_architecture:
            run_component(
                "architecture",
                lambda: _component_architecture(db, owner_id, actor_id, rec, project, access, preview, selection, ctx),
            )
        else:
            items.append({"component": "architecture", "status": "not_selected", "message": "Architecture/model import was not selected.", "issues": [], "warnings": []})
        if selection.import_datasets:
            run_component(
                "datasets",
                lambda: _component_datasets(db, owner_id, actor_id, rec, project, access, preview, selection),
            )
        else:
            items.append({"component": "datasets", "status": "not_selected", "message": "Dataset import was not selected.", "issues": [], "warnings": []})
        if selection.import_weights:
            run_component(
                "weights",
                lambda: _component_weights(db, owner_id, actor_id, rec, project, access, preview, selection),
            )
        else:
            items.append({"component": "weights", "status": "not_selected", "message": "Weight artifact import was not selected.", "issues": [], "warnings": []})

        # Commit base resources before existing pipeline services (which commit internally).
        rec.report = {
            **dict(rec.report or {}),
            "status": "importing",
            "items": items,
        }
        rec.updated_at = utcnow()
        db.commit()
        db.expire_all()
        rec = _require_import(db, owner_id, import_id)
        project = _owned_project(db, owner_id, rec.project_id)

        preview_plans = list((preview.get("checkpoints") or {}).get("plans") or [])
        has_convertible_checkpoints = any(
            plan.get("status") in ("full_resumable", "weights_only", "weights_only_fallback")
            for plan in preview_plans
        )
        need_pipeline = bool(
            (selection.import_training_history and (preview.get("training_history") or {}).get("available"))
            or (selection.import_checkpoints and has_convertible_checkpoints)
        )
        candidate_for_ctx = ctx.get("pipeline_candidate") or {}
        if candidate_for_ctx:
            ctx["dataset_version_id"] = candidate_for_ctx.get("dataset_version_id")
            ctx["dataset_id"] = candidate_for_ctx.get("dataset_id")
        if need_pipeline:
            pipeline_item = _run_pipeline_stage(db, owner_id, actor_id, rec, preview, ctx)
            run_id = pipeline_item.pop("_run_id", None)
            artifact_id = pipeline_item.pop("_artifact_id", None)
            pipeline_item.pop("_run_config_hash", None)
            pipeline_item.pop("_split_stats", None)
            items.append(pipeline_item)
            if pipeline_item.get("status") == "verified" and run_id and artifact_id:
                ctx["pipeline_run_id"] = run_id
                ctx["pipeline_artifact_id"] = artifact_id
                # Register provenance for the generated pipeline run and artifact.
                from app.models.dataset_pipeline import DatasetPipelineRun as _Run

                run_obj = db.get(_Run, run_id)
                artifact_obj = db.get(Artifact, artifact_id)
                if run_obj is not None and artifact_obj is not None:
                    _add_resource(
                        db,
                        rec,
                        resource_type="pipeline_run",
                        resource_id=run_id,
                        relative_path=(ctx.get("pipeline_candidate") or {}).get("identifier", "dataset"),
                        source_sha256=artifact_obj.sha256,
                        verification_status="verified",
                        details={
                            "dataset_version_id": run_obj.dataset_version_id,
                            "tokenizer_id": run_obj.tokenizer_id,
                            "artifact_id": artifact_obj.id,
                            "artifact_sha256": artifact_obj.sha256,
                            "sequence_count": run_obj.sequence_count,
                            "total_tokens": run_obj.total_tokens,
                            "sequence_length": run_obj.sequence_length,
                            "generated_by_genesis": True,
                        },
                    )
                    _add_resource(
                        db,
                        rec,
                        resource_type="artifact",
                        resource_id=artifact_obj.id,
                        relative_path=(ctx.get("pipeline_candidate") or {}).get("identifier", "dataset"),
                        source_sha256=artifact_obj.sha256,
                        verification_status="verified",
                        details={
                            "artifact_kind": "dataset_pipeline",
                            "filename": artifact_obj.filename,
                            "sha256": artifact_obj.sha256,
                            "generated_by_genesis": True,
                        },
                    )
                    audit_service.record(
                        db,
                        owner_id=owner_id,
                        actor_id=actor_id,
                        action="dataset.pipeline_import_prepared",
                        resource_type="dataset_pipeline",
                        resource_id=run_id,
                        summary=f"Prepared pipeline run {run_id} for imported dataset during import {rec.id}.",
                        details={"import_id": rec.id, "artifact_sha256": artifact_obj.sha256, "sequence_count": run_obj.sequence_count},
                    )
            rec = _require_import(db, owner_id, import_id)
        db.commit()
        db.expire_all()
        rec = _require_import(db, owner_id, import_id)
        project = _owned_project(db, owner_id, rec.project_id)

        if selection.import_training_history:
            run_component(
                "training_history",
                lambda: _component_training_history(db, owner_id, actor_id, rec, project, preview, ctx),
            )
        else:
            items.append({"component": "training_history", "status": "not_selected", "message": "Training history import was not selected.", "issues": [], "warnings": []})
        if selection.import_checkpoints:
            run_component(
                "checkpoints",
                lambda: _component_checkpoints(db, owner_id, actor_id, rec, preview, ctx),
            )
        else:
            items.append({"component": "checkpoints", "status": "not_selected", "message": "Checkpoint import was not selected.", "issues": [], "warnings": []})

        # Final status/report and commit.
        db.expire_all()
        rec = _require_import(db, owner_id, import_id)
        response = _finalize_report(
            db,
            rec,
            ctx,
            items,
            compatibility={
                "components": {key: {k: value for k, value in comp.items() if k in ("available", "status", "compatibility", "importable", "issues", "warnings")} for key, comp in (preview.get("components") or {}).items()},
                "overall_warnings": list(preview.get("warnings") or []),
            },
            selection=selection,
            started_at=started_at,
        )
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action=f"import.{response.status}",
            resource_type="source_import",
            resource_id=rec.id,
            summary=(
                f"Source import '{rec.source_label}' finished with status {response.status}: "
                f"{response.report.get('summary', {}).get('resources_imported', 0)} provenance resources, "
                f"{response.report.get('summary', {}).get('items_failed', 0)} failed items."
            ),
            details={
                "project_id": project.id,
                "provider": rec.provider,
                "original_project_identifier": rec.original_project_identifier,
                "status": response.status,
                "summary": response.report.get("summary"),
                "selection": selection.model_dump(mode="json"),
                "source_preserved": True,
            },
        )
        db.commit()
        db.refresh(rec)
        return _response(rec)


def _verify_import_resources(
    db: Session,
    rec: SourceImport,
    *,
    include_source: bool,
    access: SourceAccess | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    now = utcnow()
    resources = list(
        db.scalars(
            select(ImportedResource)
            .where(ImportedResource.import_id == rec.id)
            .order_by(ImportedResource.created_at.asc(), ImportedResource.id.asc())
        )
    )
    store = artifact_service.get_store()
    results: list[dict[str, Any]] = []
    failed = 0

    def check_artifact_file(artifact: Artifact | None, expected_sha: str | None = None) -> list[str]:
        errors: list[str] = []
        if artifact is None or artifact.owner_id != rec.owner_id:
            return ["Artifact metadata is missing."]
        try:
            path = store.path_for(artifact.storage_key)
        except ValueError:
            return ["Artifact storage key is invalid."]
        if not path.is_file():
            return ["Artifact file is missing from storage."]
        size = path.stat().st_size
        if size != artifact.size_bytes:
            errors.append("Artifact size does not match its metadata.")
        digest = CheckpointStorage.file_sha256(path)
        if digest != artifact.sha256:
            errors.append("Artifact SHA-256 does not match its metadata.")
        if expected_sha and digest != expected_sha:
            errors.append("Artifact SHA-256 does not match the resource checksum.")
        return errors

    for resource in resources:
        errors: list[str] = []
        status_before = resource.verification_status
        new_status = status_before
        try:
            if resource.resource_type == "artifact":
                artifact = db.scalar(
                    select(Artifact).where(Artifact.id == resource.resource_id, Artifact.owner_id == rec.owner_id)
                )
                errors = check_artifact_file(artifact, resource.source_sha256 if artifact is not None and artifact.kind in ("dataset_source", "tokenizer") else None)
                new_status = "verified" if not errors else "failed"
            elif resource.resource_type == "tokenizer":
                tokenizer = db.scalar(
                    select(Tokenizer).where(Tokenizer.id == resource.resource_id, Tokenizer.owner_id == rec.owner_id)
                )
                if tokenizer is None:
                    errors = ["Tokenizer row is missing."]
                else:
                    artifact = db.scalar(select(Artifact).where(Artifact.id == tokenizer.artifact_id, Artifact.owner_id == rec.owner_id))
                    errors = check_artifact_file(artifact, tokenizer.artifact_sha256)
                new_status = "verified" if not errors else "failed"
            elif resource.resource_type == "dataset_version":
                dv = db.get(DatasetVersion, resource.resource_id)
                if dv is None:
                    errors = ["Dataset version row is missing."]
                else:
                    artifact = db.scalar(select(Artifact).where(Artifact.id == dv.source_artifact_id, Artifact.owner_id == rec.owner_id))
                    errors = check_artifact_file(artifact, dv.sha256)
                new_status = "verified" if not errors else "failed"
            elif resource.resource_type == "checkpoint":
                cp = db.scalar(select(Checkpoint).where(Checkpoint.id == resource.resource_id, Checkpoint.owner_id == rec.owner_id))
                if cp is None:
                    errors = ["Checkpoint row is missing."]
                else:
                    artifact = db.scalar(select(Artifact).where(Artifact.id == cp.artifact_id, Artifact.owner_id == rec.owner_id))
                    if artifact is None:
                        errors = ["Checkpoint artifact metadata is missing."]
                    else:
                        validation = CheckpointValidator().verify_bundle(
                            store.path_for(artifact.storage_key),
                            expected_sha256=artifact.sha256,
                            expected_size_bytes=artifact.size_bytes,
                            expected_manifest_hash=cp.manifest_hash,
                            expected_fields={
                                "checkpoint_id": cp.id,
                                "training_job_id": cp.training_job_id,
                                "checkpoint_type": cp.checkpoint_type,
                                "trigger": cp.trigger,
                                "step": cp.step,
                                "epoch": cp.epoch,
                                "config_hash": cp.config_hash,
                                "resumable": cp.resumable,
                            },
                        )
                        errors = list(validation.errors)
                        cp.verification_status = "verified" if validation.ok else "failed"
                        cp.last_verified_at = now
                        cp.verification_error = None if validation.ok else "; ".join(validation.errors)[:300]
                        cp.updated_at = now
                new_status = "verified" if not errors else "failed"
            elif resource.resource_type == "model":
                model = db.scalar(select(RegisteredModel).where(RegisteredModel.id == resource.resource_id, RegisteredModel.owner_id == rec.owner_id))
                if model is None:
                    errors = ["Model row is missing."]
                new_status = status_before if not errors else "failed"
            elif resource.resource_type == "model_version":
                version = db.scalar(
                    select(ModelVersion)
                    .join(RegisteredModel, RegisteredModel.id == ModelVersion.model_id)
                    .where(ModelVersion.id == resource.resource_id, RegisteredModel.owner_id == rec.owner_id)
                )
                if version is None:
                    errors = ["Model version row is missing."]
                new_status = status_before if not errors else "failed"
            elif resource.resource_type == "training_job":
                job = db.scalar(select(TrainingJob).where(TrainingJob.id == resource.resource_id, TrainingJob.owner_id == rec.owner_id))
                if job is None:
                    errors = ["Training job row is missing."]
                new_status = status_before if not errors else "failed"
            elif resource.resource_type == "dataset":
                ds = db.scalar(select(Dataset).where(Dataset.id == resource.resource_id, Dataset.owner_id == rec.owner_id))
                if ds is None:
                    errors = ["Dataset row is missing."]
                new_status = status_before if not errors else "failed"
            elif resource.resource_type == "pipeline_run":
                run = db.scalar(select(DatasetPipelineRun).where(DatasetPipelineRun.id == resource.resource_id, DatasetPipelineRun.owner_id == rec.owner_id))
                if run is None:
                    errors = ["Pipeline run row is missing."]
                elif run.artifact_id:
                    artifact = db.scalar(select(Artifact).where(Artifact.id == run.artifact_id, Artifact.owner_id == rec.owner_id))
                    errors = check_artifact_file(artifact, run.artifact_sha256)
                new_status = "verified" if not errors else "failed"
        except Exception:
            errors = ["Integrity verification raised an error for this resource."]
            new_status = "failed"
        resource.verification_status = new_status
        details = dict(resource.details or {})
        details["last_verified_at"] = _iso(now)
        if errors:
            details["verification_errors"] = errors
        else:
            details.pop("verification_errors", None)
        resource.details = details
        if errors:
            failed += 1
        results.append(
            {
                "resource_type": resource.resource_type,
                "resource_id": resource.resource_id,
                "source_relative_path": resource.source_relative_path,
                "status": "failed" if errors else "verified",
                "errors": errors,
            }
        )
    source_unchanged: bool | None = None
    source_errors: list[str] = []
    if include_source:
        try:
            if access is not None:
                source_unchanged, source_errors = _verify_source_unchanged(rec, access)
            else:
                with SourceAccess.open(rec.source_dir) as opened:
                    source_unchanged, source_errors = _verify_source_unchanged(rec, opened)
        except AppError as exc:
            source_unchanged = None
            source_errors = [exc.message]
        if source_unchanged is False:
            failed += 1
            results.append(
                {
                    "resource_type": "source",
                    "resource_id": rec.id,
                    "source_relative_path": rec.source_label,
                    "status": "failed",
                    "errors": source_errors[:10],
                }
            )
    verification = {
        "verified_at": _iso(now),
        "ok": failed == 0,
        "checked": len(resources),
        "failed": failed,
        "items": results,
        "source_unchanged": source_unchanged,
        "source_errors": source_errors,
    }
    return verification


def verify_source_import(
    db: Session, owner_id: str, actor_id: str, import_id: str
) -> SourceImportResponse:
    rec = _require_import(db, owner_id, import_id)
    if rec.status == "scanned":
        raise AppError(
            status_code=422,
            code="import_not_executed",
            message="This scan has not been imported yet; execute the confirmed import before verifying artifacts.",
        )
    verification = _verify_import_resources(db, rec, include_source=True)
    resource_rows = list(
        db.scalars(
            select(ImportedResource).where(ImportedResource.import_id == rec.id).order_by(ImportedResource.created_at.asc())
        )
    )
    report = dict(rec.report or {})
    report["verification"] = verification
    report["resources"] = [_resource_response(row).model_dump(mode="json") for row in resource_rows]
    stages = list(report.get("stages") or [])
    for stage in stages:
        if stage.get("stage") == "verify_artifacts":
            stage["status"] = "completed" if verification.get("ok") else "failed"
            stage["detail"] = (
                f"Re-verified {verification.get('checked', 0)} resource(s); {verification.get('failed', 0)} failed; "
                f"source_unchanged={verification.get('source_unchanged')}"
            )
    report["stages"] = stages
    rec.report = report
    rec.updated_at = utcnow()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="import.verified" if verification.get("ok") else "import.verification_failed",
        resource_type="source_import",
        resource_id=rec.id,
        summary=(
            f"Verified import '{rec.source_label}': {verification.get('checked', 0)} resources checked, "
            f"{verification.get('failed', 0)} failed, source_unchanged={verification.get('source_unchanged')}."
        ),
        details={"import_id": rec.id, "failed": verification.get("failed"), "checked": verification.get("checked"), "source_unchanged": verification.get("source_unchanged")},
    )
    db.commit()
    db.refresh(rec)
    return _response(rec)


def list_resources(
    db: Session,
    owner_id: str,
    *,
    import_id: str | None = None,
    project_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> ImportedResourceListResponse:
    conditions = [ImportedResource.owner_id == owner_id]
    if import_id:
        conditions.append(ImportedResource.import_id == import_id)
    if project_id:
        conditions.append(ImportedResource.project_id == project_id)
    if resource_type:
        conditions.append(ImportedResource.resource_type == resource_type)
    if resource_id:
        conditions.append(ImportedResource.resource_id == resource_id)
    total = db.scalar(select(func.count(ImportedResource.id)).where(*conditions)) or 0
    rows = list(
        db.scalars(
            select(ImportedResource)
            .where(*conditions)
            .order_by(ImportedResource.created_at.desc(), ImportedResource.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return ImportedResourceListResponse(
        items=[_resource_response(row) for row in rows], total=total, limit=limit, offset=offset
    )


def resume_imported_checkpoint(
    db: Session,
    owner_id: str,
    actor_id: str,
    import_id: str,
    *,
    checkpoint_id: str,
    mode: str,
) -> TrainingJobResponse:
    rec = _require_import(db, owner_id, import_id)
    link = db.scalar(
        select(ImportedResource).where(
            ImportedResource.import_id == rec.id,
            ImportedResource.owner_id == owner_id,
            ImportedResource.resource_type == "checkpoint",
            ImportedResource.resource_id == checkpoint_id,
        )
    )
    if link is None:
        raise AppError(status_code=404, code="imported_checkpoint_not_found", message="Imported checkpoint not found for this import.")
    checkpoint = db.scalar(
        select(Checkpoint).where(Checkpoint.id == checkpoint_id, Checkpoint.owner_id == owner_id)
    )
    if checkpoint is None:
        raise AppError(status_code=404, code="checkpoint_not_found", message="Checkpoint not found.")
    if mode == "full" and (checkpoint.checkpoint_type != "full" or not checkpoint.resumable):
        raise AppError(
            status_code=409,
            code="checkpoint_not_resumable",
            message="This imported checkpoint is weights-only and cannot resume training. Use weights_only mode for compatible loading.",
        )
    return checkpoint_service.resume_checkpoint(
        db, owner_id, actor_id, checkpoint_id, CheckpointResumeRequest(mode=mode)
    )


def unexus_project_view(
    db: Session,
    owner_id: str,
    project_id: str,
    *,
    provider: str | None = None,
) -> UnexusProjectResponse:
    project = _owned_project(db, owner_id, project_id)
    imports = list(
        db.scalars(
            select(SourceImport)
            .where(
                SourceImport.owner_id == owner_id,
                SourceImport.project_id == project.id,
                *( [SourceImport.provider == provider] if provider else [] ),
            )
            .order_by(SourceImport.created_at.desc(), SourceImport.id.desc())
        )
    )
    import_ids = [row.id for row in imports]
    resources = (
        list(
            db.scalars(
                select(ImportedResource)
                .where(
                    ImportedResource.owner_id == owner_id,
                    ImportedResource.project_id == project.id,
                    ImportedResource.import_id.in_(import_ids) if import_ids else False,
                )
                .order_by(ImportedResource.created_at.desc(), ImportedResource.id.desc())
            )
        )
        if import_ids
        else []
    )
    latest = imports[0] if imports else None
    preview = dict(latest.preview or {}) if latest is not None else {}
    models: list[dict[str, Any]] = []
    tokenizers: list[dict[str, Any]] = []
    datasets: list[dict[str, Any]] = []
    weights: list[dict[str, Any]] = []
    checkpoints: list[dict[str, Any]] = []
    training_history: list[dict[str, Any]] = []
    provenance: list[dict[str, Any]] = [_resource_response(row).model_dump(mode="json") for row in resources]
    seen_models: set[str] = set()
    seen_tokenizers: set[str] = set()
    seen_datasets: set[str] = set()
    seen_jobs: set[str] = set()
    seen_checkpoints: set[str] = set()
    for res in resources:
        if res.resource_type == "model" and res.resource_id not in seen_models:
            seen_models.add(res.resource_id)
            model = db.scalar(select(RegisteredModel).where(RegisteredModel.id == res.resource_id, RegisteredModel.owner_id == owner_id))
            if model is None:
                continue
            versions = list(
                db.scalars(
                    select(ModelVersion).where(ModelVersion.model_id == model.id).order_by(ModelVersion.created_at.desc())
                )
            )
            models.append(
                {
                    "id": model.id,
                    "name": model.name,
                    "identifier": model.identifier,
                    "series": model.series,
                    "description": model.description,
                    "status": model.status,
                    "created_at": _iso(model.created_at),
                    "versions": [
                        {
                            "id": version.id,
                            "version": version.version,
                            "param_count": version.param_count,
                            "param_breakdown": version.param_breakdown,
                            "config": version.config,
                            "tokenizer_id": version.tokenizer_id,
                            "created_at": _iso(version.created_at),
                        }
                        for version in versions
                    ],
                    "provenance": _resource_response(res).model_dump(mode="json"),
                }
            )
        elif res.resource_type == "tokenizer" and res.resource_id not in seen_tokenizers:
            seen_tokenizers.add(res.resource_id)
            tok = db.scalar(select(Tokenizer).where(Tokenizer.id == res.resource_id, Tokenizer.owner_id == owner_id))
            if tok is not None:
                tokenizers.append(
                    {
                        "id": tok.id,
                        "name": tok.name,
                        "identifier": tok.identifier,
                        "version": tok.version,
                        "status": tok.status,
                        "algorithm": tok.algorithm,
                        "vocab_size": tok.vocab_size,
                        "actual_vocab_size": tok.actual_vocab_size,
                        "special_tokens": tok.special_tokens,
                        "normalization": tok.normalization,
                        "pre_tokenization": tok.pre_tokenization,
                        "decoder": tok.decoder,
                        "artifact_sha256": tok.artifact_sha256,
                        "source": tok.source,
                        "source_provenance": tok.source_provenance,
                        "provenance": _resource_response(res).model_dump(mode="json"),
                    }
                )
        elif res.resource_type == "dataset" and res.resource_id not in seen_datasets:
            seen_datasets.add(res.resource_id)
            ds = db.scalar(select(Dataset).where(Dataset.id == res.resource_id, Dataset.owner_id == owner_id))
            if ds is None:
                continue
            versions = list(
                db.scalars(
                    select(DatasetVersion)
                    .where(DatasetVersion.dataset_id == ds.id)
                    .order_by(DatasetVersion.created_at.desc())
                )
            )
            datasets.append(
                {
                    "id": ds.id,
                    "name": ds.name,
                    "identifier": ds.identifier,
                    "description": ds.description,
                    "status": ds.status,
                    "versions": [
                        {
                            "id": version.id,
                            "version": version.version,
                            "format": version.format,
                            "record_count": version.record_count,
                            "duplicate_count": version.duplicate_count,
                            "malformed_count": version.malformed_count,
                            "empty_count": version.empty_count,
                            "char_count": version.char_count,
                            "sha256": version.sha256,
                            "split_manifest": version.split_manifest,
                            "issues": version.issues,
                            "created_at": _iso(version.created_at),
                        }
                        for version in versions
                    ],
                    "provenance": _resource_response(res).model_dump(mode="json"),
                }
            )
        elif res.resource_type == "artifact":
            artifact = db.scalar(select(Artifact).where(Artifact.id == res.resource_id, Artifact.owner_id == owner_id))
            if artifact is None:
                continue
            details = dict(res.details or {})
            if details.get("artifact_kind") == "weights":
                weights.append(
                    {
                        "artifact_id": artifact.id,
                        "filename": artifact.filename,
                        "sha256": artifact.sha256,
                        "size_bytes": artifact.size_bytes,
                        "loadable": bool(details.get("loadable")),
                        "tensor_count": details.get("tensor_count"),
                        "parameter_count": details.get("parameter_count"),
                        "validation": details.get("tensor_validation"),
                        "verification_status": res.verification_status,
                        "provenance": _resource_response(res).model_dump(mode="json"),
                    }
                )
        elif res.resource_type == "checkpoint" and res.resource_id not in seen_checkpoints:
            seen_checkpoints.add(res.resource_id)
            cp = db.scalar(select(Checkpoint).where(Checkpoint.id == res.resource_id, Checkpoint.owner_id == owner_id))
            if cp is None:
                continue
            checkpoints.append(
                {
                    "id": cp.id,
                    "training_job_id": cp.training_job_id,
                    "model_id": cp.model_id,
                    "model_version_id": cp.model_version_id,
                    "checkpoint_type": cp.checkpoint_type,
                    "trigger": cp.trigger,
                    "resumable": cp.resumable,
                    "is_latest": cp.is_latest,
                    "is_best": cp.is_best,
                    "step": cp.step,
                    "epoch": cp.epoch,
                    "tokens_processed": cp.tokens_processed,
                    "train_loss": cp.train_loss,
                    "validation_loss": cp.validation_loss,
                    "best_validation_loss": cp.best_validation_loss,
                    "verification_status": cp.verification_status,
                    "last_verified_at": _iso(cp.last_verified_at),
                    "artifact_id": cp.artifact_id,
                    "artifact_sha256": cp.artifact_sha256,
                    "manifest_hash": cp.manifest_hash,
                    "created_at": _iso(cp.created_at),
                    "provenance": _resource_response(res).model_dump(mode="json"),
                }
            )
        elif res.resource_type == "training_job" and res.resource_id not in seen_jobs:
            seen_jobs.add(res.resource_id)
            job = db.scalar(select(TrainingJob).where(TrainingJob.id == res.resource_id, TrainingJob.owner_id == owner_id))
            if job is None:
                continue
            metrics = list(
                db.scalars(
                    select(TrainingMetric)
                    .where(TrainingMetric.training_job_id == job.id)
                    .order_by(TrainingMetric.step.asc(), TrainingMetric.id.asc())
                )
            )
            training_history.append(
                {
                    "id": job.id,
                    "job_id": job.job_id,
                    "status": job.status,
                    "execution_origin": "imported_historical",
                    "genesis_executed": False,
                    "resumed": False,
                    "metrics_origin": "source_reported",
                    "strategy": job.strategy,
                    "optimizer": job.optimizer,
                    "lr_schedule": job.lr_schedule,
                    "precision": job.precision,
                    "current_step": job.current_step,
                    "current_epoch": job.current_epoch,
                    "max_steps": job.max_steps,
                    "tokens_processed": job.tokens_processed,
                    "train_loss": job.train_loss,
                    "validation_loss": job.validation_loss,
                    "throughput_tokens_per_second": job.throughput_tokens_per_second,
                    "sequence_length": job.sequence_length,
                    "micro_batch_size": job.micro_batch_size,
                    "gradient_accumulation_steps": job.gradient_accumulation_steps,
                    "started_at": _iso(job.started_at),
                    "finished_at": _iso(job.finished_at),
                    "created_at": _iso(job.created_at),
                    "result_metadata": job.result_metadata,
                    "reproducibility": job.reproducibility,
                    "metrics": [
                        {
                            "kind": metric.kind,
                            "step": metric.step,
                            "epoch": metric.epoch,
                            "loss": metric.loss,
                            "learning_rate": metric.learning_rate,
                            "grad_norm": metric.grad_norm,
                            "tokens_processed": metric.tokens_processed,
                            "tokens_per_second": metric.tokens_per_second,
                            "created_at": _iso(metric.created_at),
                            "origin": "source_reported",
                        }
                        for metric in metrics
                    ],
                    "validation_metrics": [
                        {
                            "step": metric.step,
                            "epoch": metric.epoch,
                            "loss": metric.loss,
                            "created_at": _iso(metric.created_at),
                            "origin": "source_reported",
                        }
                        for metric in metrics
                        if metric.kind == "validation"
                    ],
                    "provenance": _resource_response(res).model_dump(mode="json"),
                }
            )
    verification_counts: dict[str, int] = {}
    for res in resources:
        verification_counts[res.verification_status] = verification_counts.get(res.verification_status, 0) + 1
    warnings: list[str] = []
    for row in imports:
        for warning in row.warnings or []:
            if warning not in warnings:
                warnings.append(warning)
    for res in resources:
        for warning in res.warnings or []:
            if warning not in warnings:
                warnings.append(warning)
    source_info = dict(preview.get("source") or {})
    if latest is not None:
        source_info.update(
            {
                "configured_source_dir": latest.source_dir,
                "source_label": latest.source_label,
                "source_directory_id": latest.source_directory_id,
                "last_scan_at": _iso(latest.created_at),
                "read_only": True,
            }
        )
    limitations = [
        "uNexus files are only imported from an explicitly scanned, read-only source; no files are fabricated or reconstructed.",
        "Historical training metrics are source-reported and are not presented as Genesis-executed or Genesis-recalculated metrics.",
        "Weights-only checkpoints and checkpoints lacking safe optimizer/RNG tensor state are not resumable.",
        "Real ON-U-001 source artifacts must be placed in an authorized source directory; if absent, import remains pending.",
    ]
    if latest is not None and latest.provider == UNEXUS_PROVIDER:
        limitations.append("ON-U-001 documented profile values are reference metadata only and never replace source values.")
    return UnexusProjectResponse(
        project_id=project.id,
        project_name=project.name,
        project_identifier=project.identifier,
        source=source_info,
        imports=[_response(row) for row in imports],
        resources=[_resource_response(row) for row in resources],
        models=models,
        tokenizers=tokenizers,
        datasets=datasets,
        weights=weights,
        checkpoints=checkpoints,
        training_history=training_history,
        validation_metrics={
            "origin": "source_reported",
            "jobs": [
                {
                    "training_job_id": entry["id"],
                    "validation_loss": entry["validation_loss"],
                    "points": entry["validation_metrics"],
                }
                for entry in training_history
            ],
        },
        provenance=provenance,
        verification={
            "status_counts": verification_counts,
            "latest_verification": (latest.report or {}).get("verification") if latest is not None else None,
        },
        compatibility_warnings=warnings,
        architecture=preview.get("architecture"),
        tokenizer=preview.get("tokenizer"),
        limitations=limitations,
    )

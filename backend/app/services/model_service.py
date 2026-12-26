from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.tokenizer import Tokenizer
from app.schemas.model import (
    ModelConfig,
    ModelTokenizerReference,
    ModelCreate,
    ModelDetailResponse,
    ModelExportResponse,
    ModelImportRequest,
    ModelListResponse,
    ModelSummary,
    ModelUpdate,
    ModelVersionCreate,
    ModelVersionResponse,
    ModelVersionSummary,
)
from app.schemas.tokenizer import ModelTokenizerLinkRequest
from app.services import audit_service, tokenizer_service
from app.services.model_params import estimate_parameters

MAX_PAGE_SIZE = 100


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _identifier_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="model_identifier_taken",
        message="A model with this identifier already exists in the project.",
        fields=[field_error("identifier", "This identifier is already in use in the project.")],
    )


def _version_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="model_version_taken",
        message="This model already has a version with this label.",
        fields=[field_error("version", "This version label is already in use.")],
    )


def _archived_error() -> AppError:
    return AppError(
        status_code=409,
        code="model_archived",
        message="This model is archived. Restore it before adding a version.",
    )


def _owned_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def _get_model_row(db: Session, owner_id: str, model_id: str) -> tuple[RegisteredModel, str]:
    row = db.execute(
        select(RegisteredModel, Project.name)
        .join(Project, Project.id == RegisteredModel.project_id)
        .where(
            RegisteredModel.id == model_id,
            RegisteredModel.owner_id == owner_id,
            Project.owner_id == owner_id,
        )
    ).first()
    if row is None:
        raise AppError(status_code=404, code="model_not_found", message="Model not found.")
    return row[0], row[1]


def _version_response(db: Session, version: ModelVersion) -> ModelVersionResponse:
    tokenizer_ref: ModelTokenizerReference | None = None
    if version.tokenizer_id:
        tokenizer = db.get(Tokenizer, version.tokenizer_id)
        if tokenizer is not None:
            tokenizer_ref = ModelTokenizerReference(
                id=tokenizer.id,
                name=tokenizer.name,
                identifier=tokenizer.identifier,
                version=tokenizer.version,
                algorithm=tokenizer.algorithm,
                vocab_size=tokenizer.vocab_size,
                actual_vocab_size=tokenizer.actual_vocab_size,
                artifact_sha256=tokenizer.artifact_sha256,
            )
    return ModelVersionResponse(
        id=version.id,
        model_id=version.model_id,
        version=version.version,
        config=ModelConfig.model_validate(version.config),
        param_count=version.param_count,
        param_breakdown=version.param_breakdown,
        tokenizer_id=version.tokenizer_id,
        tokenizer=tokenizer_ref,
        created_at=version.created_at,
    )


def _summary(model: RegisteredModel, project_name: str, versions: list[ModelVersion]) -> ModelSummary:
    latest = versions[0] if versions else None
    return ModelSummary(
        id=model.id,
        project_id=model.project_id,
        project_name=project_name,
        name=model.name,
        identifier=model.identifier,
        series=model.series,
        description=model.description,
        status=model.status,
        version_count=len(versions),
        latest_version=(
            ModelVersionSummary(
                id=latest.id,
                version=latest.version,
                param_count=latest.param_count,
                created_at=latest.created_at,
            )
            if latest is not None
            else None
        ),
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def list_models(
    db: Session,
    owner_id: str,
    *,
    project_id: str | None = None,
    search: str | None = None,
    series: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ModelListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [RegisteredModel.owner_id == owner_id, Project.owner_id == owner_id]
    if project_id:
        conditions.append(RegisteredModel.project_id == project_id)
    if series:
        conditions.append(RegisteredModel.series == series)
    if status:
        conditions.append(RegisteredModel.status == status)
    if search:
        term = search.strip()
        if term:
            pattern = f"%{_escape_like(term)}%"
            conditions.append(
                RegisteredModel.name.ilike(pattern, escape="\\")
                | RegisteredModel.identifier.ilike(pattern, escape="\\")
                | RegisteredModel.description.ilike(pattern, escape="\\")
            )

    base = select(RegisteredModel, Project.name).join(Project, Project.id == RegisteredModel.project_id)
    total = (
        db.scalar(
            select(func.count(RegisteredModel.id))
            .select_from(RegisteredModel)
            .join(Project, Project.id == RegisteredModel.project_id)
            .where(*conditions)
        )
        or 0
    )
    rows = db.execute(
        base.where(*conditions)
        .order_by(RegisteredModel.updated_at.desc(), RegisteredModel.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    model_ids = [model.id for model, _ in rows]
    versions_by_model: dict[str, list[ModelVersion]] = {model_id: [] for model_id in model_ids}
    if model_ids:
        versions = db.scalars(
            select(ModelVersion)
            .where(ModelVersion.model_id.in_(model_ids))
            .order_by(ModelVersion.created_at.desc(), ModelVersion.version.desc())
        ).all()
        for version in versions:
            versions_by_model[version.model_id].append(version)

    items = [_summary(model, project_name, versions_by_model[model.id]) for model, project_name in rows]
    return ModelListResponse(items=items, total=total, limit=limit, offset=offset)


def _build_detail(db: Session, model: RegisteredModel, project_name: str) -> ModelDetailResponse:
    versions = list(
        db.scalars(
            select(ModelVersion)
            .where(ModelVersion.model_id == model.id)
            .order_by(ModelVersion.created_at.desc(), ModelVersion.version.desc())
        )
    )
    base = _summary(model, project_name, versions)
    return ModelDetailResponse(**base.model_dump(), versions=[_version_response(db, v) for v in versions])


def get_model(db: Session, owner_id: str, model_id: str) -> ModelDetailResponse:
    model, project_name = _get_model_row(db, owner_id, model_id)
    return _build_detail(db, model, project_name)


def create_model(
    db: Session, owner_id: str, actor_id: str, payload: ModelCreate
) -> ModelDetailResponse:
    project = _owned_project(db, owner_id, payload.project_id)
    duplicate = db.scalar(
        select(RegisteredModel.id).where(
            RegisteredModel.project_id == project.id,
            RegisteredModel.identifier == payload.identifier,
        )
    )
    if duplicate is not None:
        raise _identifier_taken_error()

    now = utcnow()
    model_id = new_id()
    model = RegisteredModel(
        id=model_id,
        owner_id=owner_id,
        project_id=project.id,
        name=payload.name,
        identifier=payload.identifier,
        series=payload.series,
        description=payload.description,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(model)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="model.created",
        resource_type="model",
        resource_id=model_id,
        summary=f"Created model {model.name} ({model.series}-Series) in project {project.name}.",
        details={"project_id": project.id, "identifier": model.identifier, "series": model.series},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _identifier_taken_error() from None
    db.refresh(model)
    return _build_detail(db, model, project.name)


def update_model(
    db: Session, owner_id: str, actor_id: str, model_id: str, payload: ModelUpdate
) -> ModelDetailResponse:
    model, project_name = _get_model_row(db, owner_id, model_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    changed = False
    previous_status = model.status
    for field, value in changes.items():
        if getattr(model, field) != value:
            setattr(model, field, value)
            changed = True
    if changed:
        model.updated_at = utcnow()
        if model.status != previous_status:
            action = "model.archived" if model.status == "archived" else "model.restored"
            summary = (
                f"Archived model {model.name}." if model.status == "archived" else f"Restored model {model.name}."
            )
        else:
            action = "model.updated"
            summary = f"Updated model {model.name}."
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action=action,
            resource_type="model",
            resource_id=model.id,
            summary=summary,
            details={"project_id": model.project_id, "changed_fields": sorted(changes)},
        )
        db.commit()
        db.refresh(model)
    return _build_detail(db, model, project_name)


def delete_model(db: Session, owner_id: str, actor_id: str, model_id: str) -> None:
    model, project_name = _get_model_row(db, owner_id, model_id)
    name = model.name
    identifier = model.identifier
    version_count = (
        db.scalar(select(func.count(ModelVersion.id)).where(ModelVersion.model_id == model.id)) or 0
    )
    from app.models.checkpoint import Checkpoint
    from app.models.job import Job
    from app.models.training import TrainingJob

    mirror_job_ids = list(
        db.scalars(
            select(TrainingJob.job_id).where(
                TrainingJob.model_id == model.id, TrainingJob.owner_id == owner_id
            )
        )
    )
    checkpoint_artifact_ids = list(
        db.scalars(
            select(Checkpoint.artifact_id).where(
                Checkpoint.model_id == model.id,
                Checkpoint.owner_id == owner_id,
            )
        )
    )
    db.delete(model)
    db.flush()
    if mirror_job_ids:
        db.query(Job).filter(Job.id.in_(mirror_job_ids)).delete(synchronize_session=False)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="model.deleted",
        resource_type="model",
        resource_id=model_id,
        summary=f"Deleted model {name} and {version_count} version(s).",
        details={"project_id": model.project_id, "identifier": identifier, "versions": version_count},
    )
    db.commit()
    if checkpoint_artifact_ids:
        from app.services import artifact_service

        artifact_service.cleanup_unreferenced(db, owner_id, checkpoint_artifact_ids)


def create_version(
    db: Session, owner_id: str, actor_id: str, model_id: str, payload: ModelVersionCreate
) -> ModelVersionResponse:
    model, project_name = _get_model_row(db, owner_id, model_id)
    if model.status == "archived":
        raise _archived_error()
    duplicate = db.scalar(
        select(ModelVersion.id).where(
            ModelVersion.model_id == model.id, ModelVersion.version == payload.version
        )
    )
    if duplicate is not None:
        raise _version_taken_error()

    breakdown = estimate_parameters(payload.config)
    linked_tokenizer = (
        tokenizer_service.validate_model_tokenizer(
            db, owner_id, model.project_id, payload.tokenizer_id, payload.config
        )
        if payload.tokenizer_id
        else None
    )
    version_id = new_id()
    version = ModelVersion(
        id=version_id,
        model_id=model.id,
        version=payload.version,
        config=payload.config.model_dump(mode="json"),
        param_count=breakdown.total,
        param_breakdown=breakdown.model_dump(),
        tokenizer_id=linked_tokenizer.id if linked_tokenizer is not None else None,
        created_at=utcnow(),
    )
    model.updated_at = version.created_at
    db.add(version)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="model.version_created",
        resource_type="model_version",
        resource_id=version_id,
        summary=f"Registered {model.name} version {version.version} with {breakdown.total:,} parameters.",
        details={
            "model_id": model.id,
            "project_id": model.project_id,
            "version": version.version,
            "param_count": breakdown.total,
            "tokenizer_id": version.tokenizer_id,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _version_taken_error() from None
    db.refresh(version)
    return _version_response(db, version)


def get_version(db: Session, owner_id: str, model_id: str, version_id: str) -> tuple[RegisteredModel, ModelVersion, str]:
    model, project_name = _get_model_row(db, owner_id, model_id)
    version = db.scalar(
        select(ModelVersion).where(ModelVersion.id == version_id, ModelVersion.model_id == model.id)
    )
    if version is None:
        raise AppError(status_code=404, code="model_version_not_found", message="Model version not found.")
    return model, version, project_name


def export_version(
    db: Session, owner_id: str, model_id: str, version_id: str
) -> ModelExportResponse:
    model, version, _ = get_version(db, owner_id, model_id, version_id)
    return ModelExportResponse(
        name=model.name,
        identifier=model.identifier,
        series=model.series,
        description=model.description,
        version=version.version,
        config=ModelConfig.model_validate(version.config),
    )


def import_model(
    db: Session, owner_id: str, actor_id: str, payload: ModelImportRequest
) -> ModelDetailResponse:
    """Create a model and its first version from a Genesis model configuration."""

    project = _owned_project(db, owner_id, payload.project_id)
    duplicate = db.scalar(
        select(RegisteredModel.id).where(
            RegisteredModel.project_id == project.id,
            RegisteredModel.identifier == payload.identifier,
        )
    )
    if duplicate is not None:
        raise _identifier_taken_error()

    breakdown = estimate_parameters(payload.config)
    linked_tokenizer = (
        tokenizer_service.validate_model_tokenizer(
            db, owner_id, project.id, payload.tokenizer_id, payload.config
        )
        if payload.tokenizer_id
        else None
    )
    now = utcnow()
    model_id = new_id()
    version_id = new_id()
    model = RegisteredModel(
        id=model_id,
        owner_id=owner_id,
        project_id=project.id,
        name=payload.name,
        identifier=payload.identifier,
        series=payload.series,
        description=payload.description,
        status="active",
        created_at=now,
        updated_at=now,
    )
    version = ModelVersion(
        id=version_id,
        model_id=model_id,
        version=payload.version,
        config=payload.config.model_dump(mode="json"),
        param_count=breakdown.total,
        param_breakdown=breakdown.model_dump(),
        tokenizer_id=linked_tokenizer.id if linked_tokenizer is not None else None,
        created_at=now,
    )
    db.add(model)
    db.add(version)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="model.imported",
        resource_type="model",
        resource_id=model_id,
        summary=(
            f"Imported model {model.name} version {version.version} "
            f"({breakdown.total:,} parameters) into project {project.name}."
        ),
        details={
            "project_id": project.id,
            "identifier": model.identifier,
            "series": model.series,
            "version": version.version,
            "param_count": breakdown.total,
            "version_id": version_id,
            "tokenizer_id": version.tokenizer_id,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _identifier_taken_error() from None
    db.refresh(model)
    return _build_detail(db, model, project.name)


def link_version_tokenizer(
    db: Session,
    owner_id: str,
    actor_id: str,
    model_id: str,
    version_id: str,
    payload: ModelTokenizerLinkRequest,
) -> ModelVersionResponse:
    """Link, replace, or unlink a tokenizer only with explicit replacement confirmation."""

    model, version, _ = get_version(db, owner_id, model_id, version_id)
    previous_id = version.tokenizer_id
    new_id_value = payload.tokenizer_id
    if previous_id == new_id_value:
        return _version_response(db, version)
    if previous_id is not None and not payload.confirm_replace:
        raise AppError(
            status_code=409,
            code="tokenizer_replace_confirmation_required",
            message=(
                "This model version already has a tokenizer version. Changing or removing it can make "
                "existing model weights incompatible. Repeat with confirm_replace=true to confirm the change."
            ),
            fields=[
                field_error(
                    "confirm_replace",
                    "Explicit confirmation is required before changing the tokenizer of an existing model version.",
                )
            ],
        )
    linked = None
    if new_id_value is not None:
        linked = tokenizer_service.validate_model_tokenizer(
            db, owner_id, model.project_id, new_id_value, ModelConfig.model_validate(version.config)
        )
    version.tokenizer_id = linked.id if linked is not None else None
    model.updated_at = utcnow()
    if new_id_value is None:
        action = "model.tokenizer_unlinked"
        summary = f"Removed the tokenizer link from {model.name} version {version.version} with confirmation."
    elif previous_id is None:
        action = "model.tokenizer_linked"
        summary = (
            f"Linked tokenizer {linked.name} {linked.version} to {model.name} version {version.version}."
        )
    else:
        action = "model.tokenizer_replaced"
        summary = (
            f"Changed the tokenizer of {model.name} version {version.version} with confirmation; "
            "existing weights may be incompatible."
        )
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action=action,
        resource_type="model_version",
        resource_id=version.id,
        summary=summary,
        details={
            "model_id": model.id,
            "project_id": model.project_id,
            "version": version.version,
            "previous_tokenizer_id": previous_id,
            "tokenizer_id": version.tokenizer_id,
            "weights_compatibility_warning": previous_id is not None,
        },
    )
    db.commit()
    db.refresh(version)
    return _version_response(db, version)

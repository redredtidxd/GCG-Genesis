from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.dataset import Dataset, DatasetVersion
from app.models.project import Project
from app.models.tokenizer import Tokenizer
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.services import artifact_service, audit_service

MAX_PAGE_SIZE = 100


def _identifier_taken_error() -> AppError:
    return AppError(
        status_code=409,
        code="project_identifier_taken",
        message="A project with this identifier already exists. Choose a different identifier.",
        fields=[field_error("identifier", "This identifier is already in use.")],
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _base_conditions(owner_id: str, search: str | None, status: str | None) -> list:
    conditions = [Project.owner_id == owner_id]
    if search:
        term = search.strip()
        if term:
            pattern = f"%{_escape_like(term)}%"
            conditions.append(
                Project.name.ilike(pattern, escape="\\")
                | Project.identifier.ilike(pattern, escape="\\")
                | Project.description.ilike(pattern, escape="\\")
            )
    if status is not None:
        conditions.append(Project.status == status)
    return conditions


def list_projects(
    db: Session,
    owner_id: str,
    *,
    search: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Project], int]:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = _base_conditions(owner_id, search, status)

    total = db.scalar(select(func.count(Project.id)).where(*conditions)) or 0
    items = list(
        db.scalars(
            select(Project)
            .where(*conditions)
            .order_by(Project.updated_at.desc(), Project.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def count_projects(db: Session, owner_id: str) -> tuple[int, int]:
    total = db.scalar(select(func.count(Project.id)).where(Project.owner_id == owner_id)) or 0
    active = (
        db.scalar(
            select(func.count(Project.id)).where(
                Project.owner_id == owner_id, Project.status == "active"
            )
        )
        or 0
    )
    return total, active


def get_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def create_project(
    db: Session, owner_id: str, payload: ProjectCreate, *, actor_id: str | None = None
) -> Project:
    if db.scalar(select(Project.id).where(Project.identifier == payload.identifier)) is not None:
        raise _identifier_taken_error()

    now = utcnow()
    project_id = new_id()
    project = Project(
        id=project_id,
        owner_id=owner_id,
        name=payload.name,
        identifier=payload.identifier,
        description=payload.description,
        objective=payload.objective,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id or owner_id,
        action="project.created",
        resource_type="project",
        resource_id=project_id,
        summary=f"Created project {project.name} ({project.identifier}).",
        details={"identifier": project.identifier, "objective": project.objective},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _identifier_taken_error() from None
    db.refresh(project)
    return project


def update_project(
    db: Session,
    owner_id: str,
    project_id: str,
    payload: ProjectUpdate,
    *,
    actor_id: str | None = None,
) -> Project:
    project = get_project(db, owner_id, project_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    changed = False
    previous_status = project.status
    for field_name, value in changes.items():
        if getattr(project, field_name) != value:
            setattr(project, field_name, value)
            changed = True
    if changed:
        project.updated_at = utcnow()
        if project.status != previous_status:
            if project.status == "archived":
                action = "project.archived"
                summary = f"Archived project {project.name}."
            else:
                action = "project.restored"
                summary = f"Restored project {project.name}."
        else:
            action = "project.updated"
            summary = f"Updated project {project.name}."
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id or owner_id,
            action=action,
            resource_type="project",
            resource_id=project.id,
            summary=summary,
            details={"identifier": project.identifier, "changed_fields": sorted(changes)},
        )
        db.commit()
        db.refresh(project)
    return project


def delete_project(
    db: Session, owner_id: str, project_id: str, *, actor_id: str | None = None
) -> None:
    project = get_project(db, owner_id, project_id)
    name = project.name
    identifier = project.identifier
    artifact_ids = list(
        db.scalars(
            select(DatasetVersion.source_artifact_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(Dataset.project_id == project.id, Dataset.owner_id == owner_id)
        )
    )
    tokenizer_artifact_ids = list(
        db.scalars(
            select(Tokenizer.artifact_id).where(
                Tokenizer.project_id == project.id,
                Tokenizer.owner_id == owner_id,
                Tokenizer.artifact_id.is_not(None),
            )
        )
    )
    artifact_ids.extend(tokenizer_artifact_ids)
    from app.models.dataset_pipeline import DatasetPipelineRun

    pipeline_artifact_ids = list(
        db.scalars(
            select(DatasetPipelineRun.artifact_id).where(
                DatasetPipelineRun.project_id == project.id,
                DatasetPipelineRun.owner_id == owner_id,
                DatasetPipelineRun.artifact_id.is_not(None),
            )
        )
    )
    pipeline_run_ids = list(
        db.scalars(
            select(DatasetPipelineRun.id).where(
                DatasetPipelineRun.project_id == project.id,
                DatasetPipelineRun.owner_id == owner_id,
            )
        )
    )
    artifact_ids.extend(pipeline_artifact_ids)
    from app.models.checkpoint import Checkpoint

    checkpoint_artifact_ids = list(
        db.scalars(
            select(Checkpoint.artifact_id).where(
                Checkpoint.project_id == project.id,
                Checkpoint.owner_id == owner_id,
            )
        )
    )
    artifact_ids.extend(checkpoint_artifact_ids)
    db.delete(project)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id or owner_id,
        action="project.deleted",
        resource_type="project",
        resource_id=project_id,
        summary=f"Deleted project {name} and its models, datasets, and jobs.",
        details={"identifier": identifier, "artifacts_checked": len(set(artifact_ids))},
    )
    db.commit()
    artifact_service.cleanup_unreferenced(db, owner_id, artifact_ids)
    artifact_service.remove_pipeline_staging(pipeline_run_ids)

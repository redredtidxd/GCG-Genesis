from fastapi import APIRouter, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.project import (
    ProjectCreate,
    ProjectListResponse,
    ProjectObjective,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)
from app.services import project_service

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("", response_model=ProjectListResponse, summary="List projects in the workspace")
def list_projects(
    auth: CurrentAuth,
    db: DbSession,
    search: str | None = Query(default=None, max_length=100, description="Match name, identifier, or description."),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProjectListResponse:
    items, total = project_service.list_projects(
        db,
        auth.user.id,
        search=search,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return ProjectListResponse(
        items=[ProjectResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project",
    responses={409: {"description": "The identifier is already in use."}},
)
def create_project(payload: ProjectCreate, auth: CsrfAuth, db: DbSession) -> ProjectResponse:
    project = project_service.create_project(db, auth.user.id, payload, actor_id=auth.user.id)
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse, summary="Read one project")
def get_project(project_id: str, auth: CurrentAuth, db: DbSession) -> ProjectResponse:
    project = project_service.get_project(db, auth.user.id, project_id)
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse, summary="Update a project")
def update_project(
    project_id: str, payload: ProjectUpdate, auth: CsrfAuth, db: DbSession
) -> ProjectResponse:
    project = project_service.update_project(
        db, auth.user.id, project_id, payload, actor_id=auth.user.id
    )
    return ProjectResponse.model_validate(project)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a project",
)
def delete_project(project_id: str, auth: CsrfAuth, db: DbSession) -> None:
    project_service.delete_project(db, auth.user.id, project_id, actor_id=auth.user.id)

from fastapi import APIRouter, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.initialization import ModelInitializationListResponse
from app.schemas.model import (
    ModelCreate,
    ModelDetailResponse,
    ModelExportResponse,
    ModelImportRequest,
    ModelListResponse,
    ModelSeries,
    ModelStatus,
    ModelUpdate,
    ModelVersionCreate,
    ModelVersionResponse,
)
from app.schemas.tokenizer import ModelTokenizerLinkRequest
from app.services import initialization_service, model_service

router = APIRouter(prefix="/models", tags=["Model Studio"])


@router.get("", response_model=ModelListResponse, summary="List registered models")
def list_models(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=100, description="Match name, identifier, or description."),
    series: ModelSeries | None = Query(default=None),
    status_filter: ModelStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ModelListResponse:
    return model_service.list_models(
        db,
        auth.user.id,
        project_id=project_id,
        search=search,
        series=series,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ModelDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a model",
)
def create_model(payload: ModelCreate, auth: CsrfAuth, db: DbSession) -> ModelDetailResponse:
    return model_service.create_model(db, auth.user.id, auth.user.id, payload)


@router.post(
    "/import",
    response_model=ModelDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a model configuration as a new model and version",
)
def import_model(payload: ModelImportRequest, auth: CsrfAuth, db: DbSession) -> ModelDetailResponse:
    return model_service.import_model(db, auth.user.id, auth.user.id, payload)


@router.get("/{model_id}", response_model=ModelDetailResponse, summary="Read a model and its versions")
def get_model(model_id: str, auth: CurrentAuth, db: DbSession) -> ModelDetailResponse:
    return model_service.get_model(db, auth.user.id, model_id)


@router.patch("/{model_id}", response_model=ModelDetailResponse, summary="Update, archive, or restore a model")
def update_model(
    model_id: str, payload: ModelUpdate, auth: CsrfAuth, db: DbSession
) -> ModelDetailResponse:
    return model_service.update_model(db, auth.user.id, auth.user.id, model_id, payload)


@router.delete(
    "/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a model and its versions",
)
def delete_model(model_id: str, auth: CsrfAuth, db: DbSession) -> None:
    model_service.delete_model(db, auth.user.id, auth.user.id, model_id)


@router.post(
    "/{model_id}/versions",
    response_model=ModelVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an immutable model version",
)
def create_version(
    model_id: str, payload: ModelVersionCreate, auth: CsrfAuth, db: DbSession
) -> ModelVersionResponse:
    return model_service.create_version(db, auth.user.id, auth.user.id, model_id, payload)


@router.get(
    "/{model_id}/versions/{version_id}/export",
    response_model=ModelExportResponse,
    summary="Export a model version configuration as JSON",
)
def export_version(
    model_id: str, version_id: str, auth: CurrentAuth, db: DbSession
) -> ModelExportResponse:
    return model_service.export_version(db, auth.user.id, model_id, version_id)


@router.post(
    "/{model_id}/versions/{version_id}/tokenizer",
    response_model=ModelVersionResponse,
    summary="Link or replace the tokenizer version for a model version with confirmation",
)
def link_version_tokenizer(
    model_id: str,
    version_id: str,
    payload: ModelTokenizerLinkRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> ModelVersionResponse:
    return model_service.link_version_tokenizer(
        db, auth.user.id, auth.user.id, model_id, version_id, payload
    )


@router.get(
    "/{model_id}/versions/{version_id}/initializations",
    response_model=ModelInitializationListResponse,
    summary="List recorded model initialization provenance",
)
def list_initializations(
    model_id: str, version_id: str, auth: CurrentAuth, db: DbSession
) -> ModelInitializationListResponse:
    return initialization_service.list_initializations(
        db, auth.user.id, model_id, version_id
    )

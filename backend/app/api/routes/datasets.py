from typing import Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, UploadFile, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.dataset import (
    DatasetCreate,
    DatasetDetailResponse,
    DatasetListResponse,
    DatasetRecordListResponse,
    DatasetSplitRequest,
    DatasetStatus,
    DatasetUpdate,
    DatasetVersionResponse,
)
from app.schemas.tokenizer import (
    DatasetTokenizationCreate,
    DatasetTokenizationListResponse,
    DatasetTokenizationResponse,
)
from app.services import dataset_service, dataset_tokenization_service
from app.services.tokenizer_tasks import execute_dataset_tokenization

router = APIRouter(prefix="/datasets", tags=["Dataset Manager"])

UPLOAD_CHUNK = 1024 * 1024


async def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_bytes
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await file.read(UPLOAD_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise AppError(
                    status_code=413,
                    code="payload_too_large",
                    message="The uploaded file is too large.",
                )
            chunks.append(chunk)
    finally:
        await file.close()
    return b"".join(chunks)


@router.get("", response_model=DatasetListResponse, summary="List datasets")
def list_datasets(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=100, description="Match name, identifier, or description."),
    status_filter: DatasetStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DatasetListResponse:
    return dataset_service.list_datasets(
        db,
        auth.user.id,
        project_id=project_id,
        search=search,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=DatasetDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a dataset collection",
)
def create_dataset(payload: DatasetCreate, auth: CsrfAuth, db: DbSession) -> DatasetDetailResponse:
    return dataset_service.create_dataset(db, auth.user.id, auth.user.id, payload)


@router.get("/{dataset_id}", response_model=DatasetDetailResponse, summary="Read a dataset and its versions")
def get_dataset(dataset_id: str, auth: CurrentAuth, db: DbSession) -> DatasetDetailResponse:
    return dataset_service.get_dataset(db, auth.user.id, dataset_id)


@router.patch(
    "/{dataset_id}",
    response_model=DatasetDetailResponse,
    summary="Update, archive, or restore a dataset",
)
def update_dataset(
    dataset_id: str, payload: DatasetUpdate, auth: CsrfAuth, db: DbSession
) -> DatasetDetailResponse:
    return dataset_service.update_dataset(db, auth.user.id, auth.user.id, dataset_id, payload)


@router.delete(
    "/{dataset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a dataset, its versions, and unreferenced source files",
)
def delete_dataset(dataset_id: str, auth: CsrfAuth, db: DbSession) -> None:
    dataset_service.delete_dataset(db, auth.user.id, auth.user.id, dataset_id)


@router.post(
    "/{dataset_id}/versions/import",
    response_model=DatasetVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a TXT, JSONL, CSV, or JSON file as an immutable dataset version",
    responses={
        413: {"description": "File exceeds the upload or storage limit."},
        422: {"description": "The file contains no valid records or cannot be parsed."},
    },
)
async def import_version(
    dataset_id: str,
    auth: CsrfAuth,
    db: DbSession,
    file: UploadFile = File(..., description="UTF-8 text file: .txt, .jsonl, .csv, or .json"),
    version: str = Form(...),
    text_field: str | None = Form(default=None),
    notes: str | None = Form(default=None),
) -> DatasetVersionResponse:
    data = await _read_upload(file)
    return dataset_service.import_version(
        db,
        auth.user.id,
        auth.user.id,
        dataset_id,
        filename=file.filename,
        data=data,
        version=version,
        text_field=text_field,
        notes=notes,
    )


@router.get(
    "/{dataset_id}/versions/{version_id}/records",
    response_model=DatasetRecordListResponse,
    summary="Inspect parsed dataset records",
)
def list_records(
    dataset_id: str,
    version_id: str,
    auth: CurrentAuth,
    db: DbSession,
    split: Literal["train", "validation", "test"] | None = Query(default=None),
    duplicate: Literal["all", "only", "exclude"] = Query(default="all"),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DatasetRecordListResponse:
    return dataset_service.list_records(
        db,
        auth.user.id,
        dataset_id,
        version_id,
        split=split,
        duplicate=duplicate,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{dataset_id}/versions/{version_id}/split",
    response_model=DatasetVersionResponse,
    summary="Create a reproducible train, validation, and test split",
)
def create_split(
    dataset_id: str,
    version_id: str,
    payload: DatasetSplitRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> DatasetVersionResponse:
    return dataset_service.create_split(
        db, auth.user.id, auth.user.id, dataset_id, version_id, payload
    )


@router.get(
    "/{dataset_id}/versions/{version_id}/tokenizations",
    response_model=DatasetTokenizationListResponse,
    summary="List real tokenization runs for a dataset version",
)
def list_tokenizations(
    dataset_id: str,
    version_id: str,
    auth: CurrentAuth,
    db: DbSession,
) -> DatasetTokenizationListResponse:
    return dataset_tokenization_service.list_tokenizations(
        db, auth.user.id, dataset_id, version_id
    )


@router.post(
    "/{dataset_id}/versions/{version_id}/tokenizations",
    response_model=DatasetTokenizationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue real token counting with a tokenizer version",
)
def create_tokenization(
    dataset_id: str,
    version_id: str,
    payload: DatasetTokenizationCreate,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> DatasetTokenizationResponse:
    response, job_id = dataset_tokenization_service.create_tokenization(
        db, auth.user.id, auth.user.id, dataset_id, version_id, payload
    )
    background.add_task(execute_dataset_tokenization, response.id, job_id, db.get_bind())
    return response

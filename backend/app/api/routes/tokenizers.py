from typing import Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Response, UploadFile, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.tokenizer import (
    TokenizerCapabilitiesResponse,
    TokenizerDetailResponse,
    TokenizerInspectRequest,
    TokenizerInspectResponse,
    TokenizerListResponse,
    TokenizerResponse,
    TokenizerTrainRequest,
    UnexusCompatibilityResponse,
    UnexusImportRequest,
)
from app.services import tokenizer_service
from app.services.tokenizer_tasks import execute_tokenizer_training

router = APIRouter(prefix="/tokenizers", tags=["Tokenizer Manager"])
UPLOAD_CHUNK = 256 * 1024


async def _read_tokenizer_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_tokenizer_file_bytes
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
                    message="The tokenizer file is too large.",
                )
            chunks.append(chunk)
    finally:
        await file.close()
    return b"".join(chunks)


@router.get("", response_model=TokenizerListResponse, summary="List tokenizer versions")
def list_tokenizers(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=100),
    algorithm: Literal["bpe", "wordpiece", "unigram"] | None = Query(default=None),
    status_filter: Literal["queued", "training", "ready", "failed"] | None = Query(
        default=None, alias="status"
    ),
    source: Literal["trained", "imported"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TokenizerListResponse:
    return tokenizer_service.list_tokenizers(
        db,
        auth.user.id,
        project_id=project_id,
        search=search,
        algorithm=algorithm,
        status=status_filter,
        source=source,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/capabilities",
    response_model=TokenizerCapabilitiesResponse,
    summary="Describe supported tokenizer algorithms and settings",
)
def tokenizer_capabilities(auth: CurrentAuth) -> TokenizerCapabilitiesResponse:
    return tokenizer_service.capabilities()


@router.post(
    "",
    response_model=TokenizerResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue real tokenizer training",
)
def train_tokenizer(
    payload: TokenizerTrainRequest,
    background: BackgroundTasks,
    auth: CsrfAuth,
    db: DbSession,
) -> TokenizerResponse:
    response, job_id = tokenizer_service.queue_training(db, auth.user.id, auth.user.id, payload)
    background.add_task(execute_tokenizer_training, response.id, job_id, db.get_bind())
    return response


@router.post(
    "/import",
    response_model=TokenizerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a Hugging Face tokenizer.json unchanged",
)
async def import_tokenizer(
    auth: CsrfAuth,
    db: DbSession,
    file: UploadFile = File(..., description="Hugging Face tokenizer.json"),
    project_id: str = Form(...),
    name: str = Form(...),
    identifier: str = Form(...),
    version: str = Form(default="v0.1"),
    notes: str = Form(default=""),
) -> TokenizerResponse:
    data = await _read_tokenizer_upload(file)
    return tokenizer_service.import_tokenizer(
        db,
        auth.user.id,
        auth.user.id,
        project_id=project_id,
        name=name,
        identifier=identifier,
        version=version,
        notes=notes,
        filename=file.filename,
        data=data,
    )


@router.get(
    "/unexus/compatibility",
    response_model=UnexusCompatibilityResponse,
    summary="Inspect authorized read-only uNexus v0.1 tokenizer sources",
)
def unexus_compatibility(auth: CurrentAuth) -> UnexusCompatibilityResponse:
    return tokenizer_service.unexus_compatibility()


@router.post(
    "/import/unexus",
    response_model=TokenizerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a verified uNexus v0.1 tokenizer from the authorized source",
)
def import_unexus_tokenizer(
    payload: UnexusImportRequest, auth: CsrfAuth, db: DbSession
) -> TokenizerResponse:
    return tokenizer_service.import_unexus_tokenizer(
        db,
        auth.user.id,
        auth.user.id,
        project_id=payload.project_id,
        name=payload.name,
        identifier=payload.identifier,
        version=payload.version,
    )


@router.get(
    "/{tokenizer_id}",
    response_model=TokenizerDetailResponse,
    summary="Read tokenizer metadata, history, associations, and checksum status",
)
def get_tokenizer(tokenizer_id: str, auth: CurrentAuth, db: DbSession) -> TokenizerDetailResponse:
    return tokenizer_service.get_tokenizer(db, auth.user.id, tokenizer_id)


@router.post(
    "/{tokenizer_id}/inspect",
    response_model=TokenizerInspectResponse,
    summary="Encode and decode sample text with the real tokenizer",
)
def inspect_tokenizer(
    tokenizer_id: str,
    payload: TokenizerInspectRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> TokenizerInspectResponse:
    return tokenizer_service.inspect_tokenizer(db, auth.user.id, tokenizer_id, payload)


@router.get(
    "/{tokenizer_id}/export",
    summary="Export the verified tokenizer.json artifact",
    responses={200: {"content": {"application/json": {}}}},
)
def export_tokenizer(tokenizer_id: str, auth: CurrentAuth, db: DbSession) -> Response:
    exported = tokenizer_service.export_tokenizer(db, auth.user.id, auth.user.id, tokenizer_id)
    return Response(
        content=exported.data,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{exported.filename}"',
            "X-Content-SHA256": exported.sha256,
        },
    )


@router.delete(
    "/{tokenizer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced tokenizer version after explicit confirmation",
)
def delete_tokenizer(
    tokenizer_id: str,
    auth: CsrfAuth,
    db: DbSession,
    confirm: bool = Query(default=False),
) -> None:
    tokenizer_service.delete_tokenizer(
        db, auth.user.id, auth.user.id, tokenizer_id, confirm=confirm
    )

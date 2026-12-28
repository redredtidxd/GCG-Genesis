from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse

from app.api.deps import DbSession, DriveAuth, DriveCsrfAuth
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import Permission, role_has_permission
from app.schemas.google_drive import (
    DriveConnectResponse,
    DriveFileListResponse,
    DriveImportListResponse,
    DriveImportRequest,
    DriveImportResponse,
    DriveStatusResponse,
)
from app.services import auth_service, google_drive_service

router = APIRouter(prefix="/integrations/google-drive", tags=["Google Drive"])


def _frontend_redirect(query: str) -> RedirectResponse:
    settings = get_settings()
    base = settings.public_app_url.rstrip("/")
    return RedirectResponse(url=f"{base}/google-drive?{query}", status_code=302)


@router.get(
    "/status",
    response_model=DriveStatusResponse,
    summary="Read Google Drive connection status and OAuth configuration state",
)
def read_drive_status(auth: DriveAuth, db: DbSession) -> DriveStatusResponse:
    return google_drive_service.get_status(db, auth.user.id)


@router.post(
    "/connect",
    response_model=DriveConnectResponse,
    summary="Create a Google OAuth 2.0 authorization URL with read-only Drive scope and PKCE",
)
def start_drive_connection(auth: DriveCsrfAuth, db: DbSession) -> DriveConnectResponse:
    return google_drive_service.build_authorization_url(db, auth.user.id)


@router.get(
    "/callback",
    include_in_schema=False,
    summary="Complete the Google OAuth 2.0 authorization code flow",
)
def drive_callback(
    request: Request,
    db: DbSession,
    code: str | None = Query(default=None, max_length=2048),
    state: str | None = Query(default=None, max_length=512),
    error: str | None = Query(default=None, max_length=128),
):
    settings = get_settings()
    if error:
        return _frontend_redirect(f"drive_error={error}")
    raw_token = request.cookies.get(settings.session_cookie_name)
    resolved = auth_service.resolve_session(db, raw_token) if raw_token else None
    if resolved is None:
        return _frontend_redirect("drive_error=session_expired")
    user, _session = resolved
    if not role_has_permission(user.role, Permission.INTEGRATIONS_DRIVE):
        return _frontend_redirect("drive_error=permission_denied")
    if not code or not state:
        return _frontend_redirect("drive_error=missing_code")
    try:
        google_drive_service.complete_authorization(db, user.id, code, state)
    except AppError as exc:
        return _frontend_redirect(f"drive_error={exc.code}")
    return _frontend_redirect("connected=1")


@router.post(
    "/disconnect",
    response_model=DriveStatusResponse,
    summary="Disconnect the Google account, revoke tokens, and remove stored credentials",
)
def disconnect_drive(auth: DriveCsrfAuth, db: DbSession) -> DriveStatusResponse:
    return google_drive_service.disconnect(db, auth.user.id)


@router.get(
    "/files",
    response_model=DriveFileListResponse,
    summary="Browse folders, search files, and read model formats with import status",
)
def list_drive_files(
    auth: DriveAuth,
    db: DbSession,
    folder_id: str | None = Query(default=None, max_length=255),
    search: str | None = Query(default=None, max_length=120),
    kind: str | None = Query(default=None, max_length=24),
    page_token: str | None = Query(default=None, max_length=1024),
) -> DriveFileListResponse:
    return google_drive_service.list_files(
        db,
        auth.user.id,
        folder_id=folder_id,
        search=search,
        kind=kind,
        page_token=page_token,
    )


@router.get(
    "/imports",
    response_model=DriveImportListResponse,
    summary="List files imported from Google Drive and their Genesis resources",
)
def list_drive_imports(
    auth: DriveAuth,
    db: DbSession,
    limit: int = Query(default=100, ge=1, le=200),
) -> DriveImportListResponse:
    return google_drive_service.list_imports(db, auth.user.id, limit=limit)


@router.post(
    "/import",
    response_model=DriveImportResponse,
    summary="Download a selected Drive model file into Genesis storage or import a model config",
)
def import_drive_file(
    payload: DriveImportRequest, auth: DriveCsrfAuth, db: DbSession
) -> DriveImportResponse:
    return google_drive_service.import_file(db, auth.user.id, auth.user.id, payload)

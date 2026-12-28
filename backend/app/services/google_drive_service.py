"""Google Drive integration with OAuth 2.0 and read-only Drive scope.

The integration stores OAuth tokens encrypted at rest (Fernet key derived from
GENESIS_INTEGRATION_ENCRYPTION_KEY). OAuth state values are stored only as
SHA-256 hashes, expire after 10 minutes, and bind a PKCE verifier to one account.

Google only accepts HTTPS redirect URIs for non-localhost hosts. On a plain
HTTP IP deployment the status endpoint reports this clearly; the OAuth flow
works once Genesis is reached through HTTPS (for example with a domain) or
http://localhost during local development.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError, field_error
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.google_drive import (
    GoogleDriveConnection,
    GoogleDriveImport,
    GoogleDriveOAuthState,
)
from app.schemas.google_drive import (
    DriveConnectResponse,
    DriveFileItem,
    DriveFileListResponse,
    DriveImportListResponse,
    DriveImportRequest,
    DriveImportResponse,
    DriveStatusResponse,
)
from app.schemas.model import ModelImportRequest
from app.services import audit_service, dataset_service, model_service

logger = logging.getLogger("genesis.google_drive")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_API_URL = "https://www.googleapis.com/drive/v3"
# Read-only Drive access is the only scope requested. The connected account email is
# read from Drive's about endpoint with this same scope (no openid/email scopes).
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
FOLDER_MIME = "application/vnd.google-apps.folder"
STATE_TTL_MINUTES = 10

WEIGHT_EXTENSIONS = {
    "safetensors",
    "bin",
    "pt",
    "pth",
    "gguf",
    "onnx",
}
CONFIG_JSON_NAMES = {
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "vocab.json",
    "config.json",
    "generation_config.json",
}
DATASET_EXTENSIONS = {"jsonl", "ndjson", "csv", "txt"}
SUPPORTED_FORMATS = sorted(WEIGHT_EXTENSIONS | {"json"} | DATASET_EXTENSIONS)
IMPORTABLE_EXTENSIONS = WEIGHT_EXTENSIONS | {"json"} | DATASET_EXTENSIONS

# Kept as a separate symbol so tests and the API can assert the read-only scope.
OAUTH_SCOPE = DRIVE_SCOPE


def _fernet(settings: Settings) -> Fernet:
    raw = settings.integration_encryption_key.strip()
    if not raw:
        raise AppError(
            status_code=503,
            code="encryption_key_missing",
            message=(
                "Token encryption is not configured. Set GENESIS_INTEGRATION_ENCRYPTION_KEY "
                "in the server environment file."
            ),
        )
    key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
    return Fernet(key)


def _encrypt(settings: Settings, value: str) -> str:
    return _fernet(settings).encrypt(value.encode("utf-8")).decode("ascii")


def _decrypt(settings: Settings, value: str) -> str:
    try:
        return _fernet(settings).decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        raise AppError(
            status_code=409,
            code="drive_reconnect_required",
            message="Stored Google Drive credentials cannot be read. Disconnect and connect again.",
        ) from None


def redirect_uri_for(settings: Settings) -> str:
    if settings.google_drive_redirect_uri.strip():
        return settings.google_drive_redirect_uri.strip()
    prefix = settings.api_prefix.rstrip("/")
    return f"{settings.public_app_url.rstrip('/')}{prefix}/integrations/google-drive/callback"


def _redirect_is_https_or_local(uri: str) -> bool:
    parsed = urlparse(uri)
    if parsed.scheme == "https":
        return True
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}


def missing_config(settings: Settings) -> list[str]:
    missing: list[str] = []
    if not settings.google_oauth_client_id.strip():
        missing.append("GENESIS_GOOGLE_OAUTH_CLIENT_ID")
    if not settings.google_oauth_client_secret.strip():
        missing.append("GENESIS_GOOGLE_OAUTH_CLIENT_SECRET")
    if not settings.integration_encryption_key.strip():
        missing.append("GENESIS_INTEGRATION_ENCRYPTION_KEY")
    return missing


def _connection(db: Session, owner_id: str) -> GoogleDriveConnection | None:
    return db.scalar(
        select(GoogleDriveConnection).where(GoogleDriveConnection.owner_id == owner_id)
    )


def get_status(db: Session, owner_id: str) -> DriveStatusResponse:
    settings = get_settings()
    missing = missing_config(settings)
    uri = redirect_uri_for(settings)
    https_ok = _redirect_is_https_or_local(uri)
    connection = _connection(db, owner_id)
    hint: str | None = None
    if missing:
        hint = (
            "Configure Google OAuth credentials and an encryption key in the server "
            "environment file, then restart genesis-api."
        )
    elif not https_ok:
        hint = (
            "Google OAuth requires an HTTPS callback URL (HTTP is only accepted for "
            "localhost). Connect a domain with TLS and set GENESIS_GOOGLE_DRIVE_REDIRECT_URI "
            "or GENESIS_PUBLIC_APP_URL to the HTTPS address."
        )
    return DriveStatusResponse(
        configured=not missing,
        connected=connection is not None,
        account_email=connection.google_email if connection else None,
        scope=connection.scope if connection else None,
        scope_requested=DRIVE_SCOPE,
        redirect_uri=uri,
        redirect_uri_https=https_ok,
        https_required=not https_ok,
        missing_config=missing,
        hint=hint,
        connected_at=connection.created_at if connection else None,
    )


def _pkce_pair() -> tuple[str, str]:
    import secrets

    verifier = secrets.token_urlsafe(64)[:128]
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(db: Session, owner_id: str) -> DriveConnectResponse:
    settings = get_settings()
    missing = missing_config(settings)
    if missing:
        raise AppError(
            status_code=503,
            code="drive_not_configured",
            message="Google Drive is not configured. Missing: " + ", ".join(missing) + ".",
        )
    uri = redirect_uri_for(settings)
    if not _redirect_is_https_or_local(uri):
        raise AppError(
            status_code=503,
            code="drive_https_required",
            message=(
                "Google OAuth requires an HTTPS callback URL for non-localhost hosts. "
                "Configure a domain with TLS first."
            ),
            fields=[field_error("redirect_uri", uri)],
        )

    state = new_id() + new_id()
    verifier, challenge = _pkce_pair()
    now = utcnow()
    db.add(
        GoogleDriveOAuthState(
            id=new_id(),
            owner_id=owner_id,
            state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
            code_verifier_encrypted=_encrypt(settings, verifier),
            redirect_uri=uri,
            created_at=now,
            expires_at=now + timedelta(minutes=STATE_TTL_MINUTES),
        )
    )
    db.commit()

    params = {
        "client_id": settings.google_oauth_client_id.strip(),
        "redirect_uri": uri,
        "response_type": "code",
        "scope": DRIVE_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return DriveConnectResponse(
        authorization_url=f"{GOOGLE_AUTH_URL}?{urlencode(params)}",
        expires_in_minutes=STATE_TTL_MINUTES,
        scope=DRIVE_SCOPE,
    )


def _exchange_code(
    settings: Settings, code: str, redirect_uri: str, code_verifier: str
) -> dict[str, Any]:
    try:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_oauth_client_id.strip(),
                "client_secret": settings.google_oauth_client_secret.strip(),
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
            timeout=20.0,
        )
    except httpx.HTTPError:
        raise AppError(
            status_code=502,
            code="drive_token_exchange_failed",
            message="Could not reach Google to complete authorization. Try again.",
        ) from None
    if response.status_code >= 400:
        raise AppError(
            status_code=400,
            code="drive_token_exchange_failed",
            message="Google rejected the authorization code. Try connecting again.",
        )
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _refresh_access_token(settings: Settings, refresh_token: str) -> dict[str, Any]:
    try:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_oauth_client_id.strip(),
                "client_secret": settings.google_oauth_client_secret.strip(),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=20.0,
        )
    except httpx.HTTPError:
        raise AppError(
            status_code=502,
            code="drive_refresh_unavailable",
            message="Could not reach Google to renew Google Drive access. Try again later.",
        ) from None
    if response.status_code >= 400:
        if response.status_code >= 500:
            raise AppError(
                status_code=502,
                code="drive_refresh_unavailable",
                message="Google Drive token renewal is temporarily unavailable. Try again later.",
            )
        raise AppError(
            status_code=409,
            code="drive_reconnect_required",
            message="Google Drive authorization expired or was revoked. Disconnect and connect the account again.",
        )
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _fetch_userinfo(access_token: str) -> dict[str, Any]:
    """Read the connected account email for display using the Drive read-only scope."""

    try:
        response = httpx.get(
            f"{DRIVE_API_URL}/about",
            params={"fields": "user(emailAddress,displayName)"},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15.0,
        )
        if response.status_code < 400:
            payload = response.json()
            if isinstance(payload, dict):
                user = payload.get("user")
                if isinstance(user, dict) and user.get("emailAddress"):
                    return {
                        "email": str(user["emailAddress"]),
                        "name": str(user.get("displayName") or ""),
                    }
    except (httpx.HTTPError, ValueError):
        pass
    return {}


def complete_authorization(db: Session, owner_id: str, code: str, state: str) -> GoogleDriveConnection:
    settings = get_settings()
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    record = db.scalar(
        select(GoogleDriveOAuthState).where(
            GoogleDriveOAuthState.state_hash == state_hash,
            GoogleDriveOAuthState.owner_id == owner_id,
        )
    )
    now = utcnow()
    if record is None or record.used_at is not None or record.expires_at <= now:
        raise AppError(
            status_code=400,
            code="invalid_oauth_state",
            message="The Google Drive connection request is invalid or expired. Try again.",
        )
    record.used_at = now
    db.flush()
    verifier = _decrypt(settings, record.code_verifier_encrypted)
    token = _exchange_code(settings, code, record.redirect_uri, verifier)
    access_token = str(token.get("access_token") or "")
    if not access_token:
        raise AppError(
            status_code=400,
            code="drive_token_exchange_failed",
            message="Google did not return an access token. Try connecting again.",
        )
    refresh_token = str(token.get("refresh_token") or "")
    expires_in = int(token.get("expires_in") or 3600)
    scope = str(token.get("scope") or DRIVE_SCOPE)
    userinfo = _fetch_userinfo(access_token)
    email = str(userinfo.get("email") or "").strip() or None

    connection = _connection(db, owner_id)
    if connection is None:
        connection = GoogleDriveConnection(id=new_id(), owner_id=owner_id)
        db.add(connection)
    connection.google_email = email
    connection.access_token_encrypted = _encrypt(settings, access_token)
    if refresh_token:
        connection.refresh_token_encrypted = _encrypt(settings, refresh_token)
    connection.token_expires_at = now + timedelta(seconds=max(60, expires_in))
    connection.scope = scope[:255]
    connection.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=owner_id,
        action="google_drive.connected",
        resource_type="integration",
        resource_id="google-drive",
        summary=f"Connected Google Drive account{f' {email}' if email else ''} with read-only Drive scope.",
        details={"scope": DRIVE_SCOPE},
    )
    db.commit()
    db.refresh(connection)
    return connection


def _revoke_token(token: str) -> None:
    try:
        httpx.post(GOOGLE_REVOKE_URL, data={"token": token}, timeout=10.0)
    except httpx.HTTPError:
        pass


def disconnect(db: Session, owner_id: str) -> DriveStatusResponse:
    settings = get_settings()
    connection = _connection(db, owner_id)
    if connection is not None:
        try:
            _revoke_token(_decrypt(settings, connection.access_token_encrypted))
        except AppError:
            pass
        if connection.refresh_token_encrypted:
            try:
                _revoke_token(_decrypt(settings, connection.refresh_token_encrypted))
            except AppError:
                pass
        db.delete(connection)
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=owner_id,
            action="google_drive.disconnected",
            resource_type="integration",
            resource_id="google-drive",
            summary="Disconnected the Google Drive account and revoked stored tokens.",
            details={},
        )
        db.commit()
    return get_status(db, owner_id)


def _access_token(db: Session, owner_id: str) -> tuple[str, GoogleDriveConnection]:
    settings = get_settings()
    connection = _connection(db, owner_id)
    if connection is None:
        raise AppError(
            status_code=409,
            code="drive_not_connected",
            message="Connect a Google Drive account first.",
        )
    now = utcnow()
    expires = connection.token_expires_at
    if expires is not None:
        compare_now = now if expires.tzinfo is not None else now.replace(tzinfo=None)
        if expires <= compare_now + timedelta(seconds=60):
            if not connection.refresh_token_encrypted:
                _clear_expired_connection(db, owner_id, connection)
                raise AppError(
                    status_code=409,
                    code="drive_reconnect_required",
                    message="Google Drive authorization expired. Disconnect and connect again.",
                )
            try:
                refreshed = _refresh_access_token(
                    settings, _decrypt(settings, connection.refresh_token_encrypted)
                )
            except AppError as exc:
                if exc.code == "drive_reconnect_required":
                    _clear_expired_connection(db, owner_id, connection)
                raise
            token = str(refreshed.get("access_token") or "")
            if not token:
                _clear_expired_connection(db, owner_id, connection)
                raise AppError(
                    status_code=409,
                    code="drive_reconnect_required",
                    message="Google Drive authorization could not be refreshed. Connect again.",
                )
            connection.access_token_encrypted = _encrypt(settings, token)
            if refreshed.get("refresh_token"):
                connection.refresh_token_encrypted = _encrypt(
                    settings, str(refreshed["refresh_token"])
                )
            connection.token_expires_at = utcnow() + timedelta(
                seconds=int(refreshed.get("expires_in") or 3600)
            )
            connection.updated_at = utcnow()
            db.commit()
    return _decrypt(settings, connection.access_token_encrypted), connection


def _clear_expired_connection(
    db: Session, owner_id: str, connection: GoogleDriveConnection
) -> None:
    """Remove an unusable connection so the UI reports it as disconnected."""

    db.delete(connection)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=owner_id,
        action="google_drive.reconnect_required",
        resource_type="integration",
        resource_id="google-drive",
        summary="Google Drive authorization expired or was revoked; stored tokens were removed.",
        details={},
    )
    db.commit()


def _escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def detect_model_format(name: str, mime_type: str = "") -> tuple[str, str]:
    """Classify a Drive item into a UI kind and a concrete file format."""

    if mime_type == FOLDER_MIME:
        return "folder", "folder"
    filename = (name or "").strip().lower()
    if filename in CONFIG_JSON_NAMES or "tokenizer" in filename:
        return ("tokenizer" if "tokenizer" in filename or filename == "vocab.json" else "config"), "json"
    if filename.endswith(".json"):
        return "config", "json"
    suffix = Path(filename).suffix.lstrip(".")
    if suffix in WEIGHT_EXTENSIONS:
        return "model", suffix
    if suffix in DATASET_EXTENSIONS:
        return "dataset", suffix
    if suffix in {"md", "yaml", "yml"}:
        return "other", suffix or "file"
    return "other", suffix or "file"


def _drive_list_request(
    access_token: str,
    *,
    query: str,
    page_token: str | None,
    page_size: int = 100,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": query,
        "pageSize": str(page_size),
        "fields": (
            "nextPageToken, files(id,name,mimeType,size,modifiedTime,parents,"
            "md5Checksum,trashed)"
        ),
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
        "orderBy": "folder,name",
    }
    if page_token:
        params["pageToken"] = page_token
    try:
        response = httpx.get(
            f"{DRIVE_API_URL}/files",
            params=params,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=25.0,
        )
    except httpx.HTTPError:
        raise AppError(
            status_code=502,
            code="drive_request_failed",
            message="Could not reach Google Drive. Try again later.",
        ) from None
    return _drive_json(response)


def _drive_json(response: httpx.Response) -> dict[str, Any]:
    if response.status_code == 401:
        raise AppError(
            status_code=409,
            code="drive_reconnect_required",
            message="Google Drive authorization is no longer valid. Reconnect the account.",
        )
    if response.status_code >= 400:
        raise AppError(
            status_code=502,
            code="drive_request_failed",
            message="Google Drive did not accept the request. Try again later.",
        )
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _drive_get_file(access_token: str, file_id: str) -> dict[str, Any]:
    try:
        response = httpx.get(
            f"{DRIVE_API_URL}/files/{quote(file_id, safe='')}",
            params={
                "fields": "id,name,mimeType,size,modifiedTime,md5Checksum,trashed,parents",
                "supportsAllDrives": "true",
            },
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=25.0,
        )
    except httpx.HTTPError:
        raise AppError(
            status_code=502,
            code="drive_request_failed",
            message="Could not reach Google Drive. Try again later.",
        ) from None
    return _drive_json(response)


def _latest_imports(db: Session, owner_id: str) -> dict[str, GoogleDriveImport]:
    rows = list(
        db.scalars(
            select(GoogleDriveImport)
            .where(GoogleDriveImport.owner_id == owner_id)
            .order_by(GoogleDriveImport.created_at.asc(), GoogleDriveImport.id.asc())
        )
    )
    latest: dict[str, GoogleDriveImport] = {}
    for row in rows:
        latest[row.drive_file_id] = row
    return latest


def list_files(
    db: Session,
    owner_id: str,
    *,
    folder_id: str | None = None,
    search: str | None = None,
    kind: str | None = None,
    page_token: str | None = None,
) -> DriveFileListResponse:
    token, _connection_row = _access_token(db, owner_id)
    term = (search or "").strip()
    parts = ["trashed = false"]
    if term:
        parts.append(f"name contains '{_escape_drive_query(term)}'")
    else:
        parent = (folder_id or "root").strip()
        parts.append(f"'{_escape_drive_query(parent)}' in parents")
    query = " and ".join(parts)
    payload = _drive_list_request(token, query=query, page_token=page_token)
    latest = _latest_imports(db, owner_id)
    items: list[DriveFileItem] = []
    for raw in payload.get("files", []) or []:
        if not isinstance(raw, dict) or raw.get("trashed"):
            continue
        name = str(raw.get("name") or "Untitled")
        mime = str(raw.get("mimeType") or "")
        item_kind, item_format = detect_model_format(name, mime)
        if kind and kind != "all":
            if kind == "folder" and item_kind != "folder":
                continue
            if kind == "model" and item_kind != "model":
                continue
            if kind == "tokenizer" and item_kind != "tokenizer":
                continue
            if kind == "config" and item_kind != "config":
                continue
            if kind == "dataset" and item_kind != "dataset":
                continue
        file_id = str(raw.get("id") or "")
        if not file_id:
            continue
        size_raw = raw.get("size")
        try:
            size_bytes = int(size_raw) if size_raw is not None else None
        except (TypeError, ValueError):
            size_bytes = None
        record = latest.get(file_id)
        import_status = record.status if record is not None else "not_imported"
        items.append(
            DriveFileItem(
                id=file_id,
                name=name[:255],
                kind=item_kind,  # type: ignore[arg-type]
                format=item_format,
                mime_type=mime[:128],
                size_bytes=size_bytes,
                modified_time=raw.get("modifiedTime"),
                is_folder=item_kind == "folder",
                import_status=import_status,  # type: ignore[arg-type]
                import_id=record.id if record else None,
                imported_resource_type=record.resource_type if record else None,
                imported_resource_id=record.resource_id if record else None,
            )
        )
    return DriveFileListResponse(
        items=items,
        folder_id=None if term else (folder_id or "root"),
        next_page_token=payload.get("nextPageToken"),
        supported_formats=SUPPORTED_FORMATS,
        total=len(items),
    )


def _download_drive_file(
    access_token: str, file_id: str, target: Path, max_bytes: int
) -> int:
    total = 0
    try:
        with httpx.stream(
            "GET",
            f"{DRIVE_API_URL}/files/{quote(file_id, safe='')}",
            params={"alt": "media", "supportsAllDrives": "true"},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=60.0,
            follow_redirects=True,
        ) as response:
            if response.status_code == 401:
                raise AppError(
                    status_code=409,
                    code="drive_reconnect_required",
                    message="Google Drive authorization is no longer valid. Reconnect the account.",
                )
            if response.status_code >= 400:
                raise AppError(
                    status_code=502,
                    code="drive_download_failed",
                    message="Google Drive did not allow the file download. Check the selected file.",
                )
            with open(target, "wb") as handle:
                for chunk in response.iter_bytes(1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise AppError(
                            status_code=413,
                            code="drive_file_too_large",
                            message=(
                                "The selected Drive file exceeds the configured import limit "
                                f"of {max_bytes} bytes."
                            ),
                        )
                    handle.write(chunk)
    except httpx.HTTPError:
        raise AppError(
            status_code=502,
            code="drive_download_failed",
            message="Could not download the file from Google Drive. Try again later.",
        ) from None
    return total


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(name or "file")).strip("._")
    return (cleaned or "file")[:200]


def _import_response(row: GoogleDriveImport) -> DriveImportResponse:
    return DriveImportResponse(
        id=row.id,
        drive_file_id=row.drive_file_id,
        file_name=row.file_name,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        model_format=row.model_format,
        status=row.status,  # type: ignore[arg-type]
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        artifact_sha256=row.artifact_sha256,
        message=row.message,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_imports(db: Session, owner_id: str, *, limit: int = 100) -> DriveImportListResponse:
    rows = list(
        db.scalars(
            select(GoogleDriveImport)
            .where(GoogleDriveImport.owner_id == owner_id)
            .order_by(GoogleDriveImport.created_at.desc())
            .limit(max(1, min(limit, 200)))
        )
    )
    return DriveImportListResponse(
        items=[_import_response(row) for row in rows], total=len(rows)
    )


def _record_failure(
    db: Session,
    owner_id: str,
    *,
    file_id: str,
    file_name: str,
    mime_type: str,
    size_bytes: int | None,
    model_format: str,
    message: str,
) -> None:
    now = utcnow()
    db.rollback()
    db.add(
        GoogleDriveImport(
            id=new_id(),
            owner_id=owner_id,
            drive_file_id=file_id[:255],
            file_name=_sanitize_filename(file_name)[:255],
            mime_type=mime_type[:128],
            size_bytes=size_bytes,
            model_format=model_format[:24],
            status="failed",
            message=message[:300],
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()


def import_file(
    db: Session, owner_id: str, actor_id: str, payload: DriveImportRequest
) -> DriveImportResponse:
    settings = get_settings()
    token, _connection_row = _access_token(db, owner_id)
    file_id = payload.file_id.strip()

    latest = _latest_imports(db, owner_id).get(file_id)
    if latest is not None and latest.status == "imported":
        return _import_response(latest)

    meta = _drive_get_file(token, file_id)
    name = str(meta.get("name") or "file")
    mime = str(meta.get("mimeType") or "")
    if meta.get("trashed"):
        raise AppError(status_code=404, code="drive_file_not_found", message="Drive file not found.")
    if mime == FOLDER_MIME:
        raise AppError(
            status_code=422,
            code="drive_folder_not_importable",
            message="Select a file, not a folder.",
        )
    size_meta_raw = meta.get("size")
    try:
        size_meta = int(size_meta_raw) if size_meta_raw is not None else None
    except (TypeError, ValueError):
        size_meta = None
    if size_meta is not None and size_meta > settings.google_drive_max_import_bytes:
        raise AppError(
            status_code=413,
            code="drive_file_too_large",
            message="The selected Drive file exceeds the configured import limit.",
        )
    item_kind, item_format = detect_model_format(name, mime)
    extension = Path(name).suffix.lower().lstrip(".")
    if extension not in IMPORTABLE_EXTENSIONS:
        _record_failure(
            db,
            owner_id,
            file_id=file_id,
            file_name=name,
            mime_type=mime,
            size_bytes=size_meta,
            model_format=item_format,
            message=f"Unsupported file extension: {extension or 'none'}",
        )
        raise AppError(
            status_code=422,
            code="drive_unsupported_format",
            message=(
                "Unsupported file. Supported model and dataset extensions: "
                + ", ".join("." + ext for ext in sorted(IMPORTABLE_EXTENSIONS))
                + "."
            ),
        )
    if item_kind == "dataset" and not payload.dataset_id:
        raise AppError(
            status_code=422,
            code="drive_dataset_required",
            message="Select a target dataset to import this dataset file.",
            fields=[field_error("dataset_id", "Target dataset is required for dataset files.")],
        )

    temp_dir = Path(tempfile.mkdtemp(prefix="genesis-drive-"))
    temp_path = temp_dir / _sanitize_filename(name)
    try:
        try:
            downloaded = _download_drive_file(
                token, file_id, temp_path, settings.google_drive_max_import_bytes
            )
            if item_kind == "dataset":
                assert payload.dataset_id is not None
                if downloaded > settings.max_upload_bytes:
                    raise AppError(
                        status_code=413,
                        code="drive_file_too_large",
                        message="The selected dataset file exceeds the dataset import limit.",
                    )
                data = temp_path.read_bytes()
                version_label = (
                    payload.dataset_version
                    or payload.version
                    or "v0.1"
                )
                created_version = dataset_service.import_version(
                    db,
                    owner_id,
                    actor_id,
                    payload.dataset_id,
                    filename=name,
                    data=data,
                    version=version_label,
                    text_field=payload.text_field,
                    notes=payload.notes or f"Imported from Google Drive file {file_id}.",
                )
                now = utcnow()
                record = GoogleDriveImport(
                    id=new_id(),
                    owner_id=owner_id,
                    drive_file_id=file_id[:255],
                    file_name=_sanitize_filename(name)[:255],
                    mime_type=mime[:128],
                    size_bytes=downloaded,
                    model_format=(created_version.format or item_format)[:24],
                    status="imported",
                    resource_type="dataset",
                    resource_id=created_version.id,
                    artifact_sha256=created_version.sha256,
                    message=(
                        f"Imported dataset version {created_version.version} "
                        f"({created_version.record_count} records) from Google Drive."
                    )[:300],
                    created_at=now,
                    updated_at=now,
                )
                db.add(record)
                audit_service.record(
                    db,
                    owner_id=owner_id,
                    actor_id=actor_id,
                    action="google_drive.dataset_imported",
                    resource_type="dataset_version",
                    resource_id=created_version.id,
                    summary=f"Imported dataset version {created_version.version} from Google Drive file {name}.",
                    details={
                        "drive_file_id": file_id,
                        "dataset_id": payload.dataset_id,
                        "format": created_version.format,
                        "record_count": created_version.record_count,
                        "sha256": created_version.sha256,
                    },
                )
                db.commit()
                db.refresh(record)
                return _import_response(record)
            sha256, storage_key, size = ArtifactStore(settings.artifact_root).write_file(temp_path)
            resource_type: str | None = None
            resource_id: str | None = None

            artifact = db.scalar(
                select(Artifact).where(
                    Artifact.owner_id == owner_id, Artifact.sha256 == sha256
                )
            )
            if artifact is None:
                artifact = Artifact(
                    id=new_id(),
                    owner_id=owner_id,
                    sha256=sha256,
                    size_bytes=size,
                    media_type=(mime or mimetypes.guess_type(name)[0] or "application/octet-stream")[:128],
                    filename=_sanitize_filename(name)[:255],
                    kind="model_config" if extension == "json" else "other",
                    storage_key=storage_key,
                    created_at=utcnow(),
                )
                db.add(artifact)
                db.flush()

            model_note = ""
            if extension == "json" and size <= 5_000_000:
                try:
                    data = json.loads(temp_path.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    data = None
                if isinstance(data, dict) and data.get("format") == "genesis.model.v1":
                    if not payload.project_id:
                        raise AppError(
                            status_code=422,
                            code="drive_project_required",
                            message=(
                                "Select a project to import a Genesis model config as a model."
                            ),
                            fields=[field_error("project_id", "Project is required for model configs.")],
                        )
                    stem = _sanitize_filename(Path(name).stem).lower().replace("_", "-")[:60] or "drive-model"
                    try:
                        import_request = ModelImportRequest(
                            project_id=payload.project_id,
                            name=(payload.model_name or data.get("name") or name[:80]).strip(),
                            identifier=(
                                payload.model_identifier
                                or data.get("identifier")
                                or stem
                            ).strip(),
                            series=(payload.model_series or data.get("series") or "U"),
                            description=(payload.description or data.get("description") or "")[:500],
                            version=(payload.version or data.get("version") or "v0.1"),
                            config=data.get("config"),
                        )
                    except ValidationError as exc:
                        raise AppError(
                            status_code=422,
                            code="invalid_model_config",
                            message="The JSON file is not a valid Genesis model export.",
                        ) from exc
                    created = model_service.import_model(db, owner_id, actor_id, import_request)
                    resource_type = "model"
                    resource_id = created.id
                    model_note = f" Model {created.identifier} {created.latest_version.version if created.latest_version else ''} created.".strip()
                else:
                    model_note = " Stored as an artifact."
            else:
                model_note = " Stored as an artifact."

            now = utcnow()
            record = GoogleDriveImport(
                id=new_id(),
                owner_id=owner_id,
                drive_file_id=file_id[:255],
                file_name=_sanitize_filename(name)[:255],
                mime_type=mime[:128],
                size_bytes=size,
                model_format=(item_format or extension)[:24],
                status="imported",
                resource_type=resource_type or "artifact",
                resource_id=resource_id or artifact.id,
                artifact_sha256=sha256,
                message=(
                    f"Imported {item_kind} file ({downloaded} bytes) from Google Drive."
                    + model_note
                )[:300],
                created_at=now,
                updated_at=now,
            )
            db.add(record)
            audit_service.record(
                db,
                owner_id=owner_id,
                actor_id=actor_id,
                action="google_drive.file_imported",
                resource_type=resource_type or "artifact",
                resource_id=resource_id or artifact.id,
                summary=f"Imported {name} from Google Drive.",
                details={
                    "drive_file_id": file_id,
                    "format": item_format,
                    "size_bytes": size,
                    "sha256": sha256,
                },
            )
            db.commit()
            db.refresh(record)
            return _import_response(record)
        except AppError as exc:
            _record_failure(
                db,
                owner_id,
                file_id=file_id,
                file_name=name,
                mime_type=mime,
                size_bytes=size_meta,
                model_format=item_format,
                message=exc.message,
            )
            logger.warning("drive_import_failed code=%s file_id=%s", exc.code, file_id)
            raise
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            temp_dir.rmdir()
        except OSError:
            pass

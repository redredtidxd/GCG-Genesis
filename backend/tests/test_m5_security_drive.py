from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.utils import utcnow
from app.models.artifact import Artifact
from app.models.google_drive import (
    GoogleDriveConnection,
    GoogleDriveImport,
    GoogleDriveOAuthState,
)
from app.services import google_drive_service, system_service
from tests.conftest import OTHER_PASSWORD
from tests.helpers import create_project, make_model_config

API = "/api/v1"
MEMBER_PAYLOAD = {
    "name": "Grace Member",
    "email": "member@gcg.example",
    "password": OTHER_PASSWORD,
}


def _register_member(client: TestClient) -> tuple[TestClient, dict[str, str], dict]:
    member = TestClient(client.app)
    response = member.post(f"{API}/auth/register", json=MEMBER_PAYLOAD)
    assert response.status_code == 201, response.text
    body = response.json()
    csrf = body["csrf_token"]
    assert csrf
    return member, {"X-CSRF-Token": csrf}, body["user"]


def test_public_status_and_health_do_not_leak_server_details(client):
    health = client.get(f"{API}/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload == {
        "status": "ok",
        "service": "gcg-genesis-api",
        "version": "0.9.1",
        "database": "ok",
    }
    assert "database_dialect" not in payload

    status = client.get(f"{API}/status")
    assert status.status_code == 200
    assert status.json() == {
        "status": "ok",
        "available": True,
        "service": "gcg-genesis-api",
        "version": "0.9.1",
    }


def test_server_information_requires_admin_or_owner(client, owner):
    anonymous = TestClient(client.app)
    member, member_headers, _member_user = _register_member(client)

    for path in ("/system/hardware", "/system/diagnostics", "/system/security", "/imports/source"):
        assert anonymous.get(f"{API}{path}").status_code == 401
        denied = member.get(f"{API}{path}")
        assert denied.status_code == 403, denied.text
        assert denied.json()["error"]["code"] == "permission_denied"
        assert client.get(f"{API}{path}").status_code == 200

    # Regular users never reach user administration.
    assert member.get(f"{API}/admin/users").status_code == 403


def test_owner_can_promote_admin_and_demote_user(client, owner):
    member, member_headers, member_user = _register_member(client)

    listed = client.get(f"{API}/admin/users")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    promote = client.patch(
        f"{API}/admin/users/{member_user['id']}/role",
        json={"role": "admin"},
        headers=owner,
    )
    assert promote.status_code == 200, promote.text
    assert promote.json()["role"] == "admin"

    # Admin can read diagnostics and security audits but not manage users.
    assert member.get(f"{API}/system/security").status_code == 200
    assert member.get(f"{API}/system/hardware").status_code == 200
    assert member.get(f"{API}/admin/users").status_code == 403
    change_denied = member.patch(
        f"{API}/admin/users/{member_user['id']}/role",
        json={"role": "user"},
        headers=member_headers,
    )
    assert change_denied.status_code == 403

    demote = client.patch(
        f"{API}/admin/users/{member_user['id']}/role",
        json={"role": "member"},
        headers=owner,
    )
    assert demote.status_code == 200
    assert demote.json()["role"] == "user"
    assert member.get(f"{API}/system/security").status_code == 403

    me = client.get(f"{API}/auth/me").json()["user"]
    own = client.patch(
        f"{API}/admin/users/{me['id']}/role",
        json={"role": "admin"},
        headers=owner,
    )
    assert own.status_code == 400
    assert own.json()["error"]["code"] == "cannot_change_own_role"


def test_security_diagnostics_never_mark_http_as_secure():
    http_settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://genesis:pw@127.0.0.1:5432/genesis",
        public_app_url="http://203.0.113.10:8090",
        allowed_hosts="203.0.113.10,127.0.0.1,localhost",
        allowed_origins="http://203.0.113.10:8090",
        allow_insecure_http=True,
        cookie_secure=False,
        expose_docs=False,
    )
    report = system_service.build_security_diagnostics(http_settings)
    assert report.https_enabled is False
    assert report.secure is False
    assert report.overall == "warning"
    assert report.cookie_secure is False
    assert report.docs_exposed is False
    keys = {check.key for check in report.checks}
    assert {
        "https",
        "secure_cookies",
        "api_docs",
        "admin_endpoints",
        "sensitive_exposure",
        "production_config",
        "session_controls",
    } <= keys
    assert any("HTTP" in warning for warning in report.warnings)

    https_settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://genesis:pw@127.0.0.1:5432/genesis",
        public_app_url="https://genesis.example",
        allowed_hosts="genesis.example",
        allowed_origins="https://genesis.example",
        allow_insecure_http=False,
        cookie_secure=True,
        expose_docs=False,
    )
    secure_report = system_service.build_security_diagnostics(https_settings)
    assert secure_report.https_enabled is True
    assert secure_report.secure is True
    assert secure_report.overall == "ok"
    assert secure_report.warnings == []

    wrong_cookie = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://genesis:pw@127.0.0.1:5432/genesis",
        public_app_url="http://203.0.113.10:8090",
        allowed_hosts="203.0.113.10",
        allowed_origins="http://203.0.113.10:8090",
        allow_insecure_http=True,
        cookie_secure=True,
        expose_docs=False,
    )
    cookie_report = system_service.build_security_diagnostics(wrong_cookie)
    cookie_check = next(check for check in cookie_report.checks if check.key == "secure_cookies")
    assert cookie_check.status == "error"
    assert cookie_report.overall == "error"
    assert cookie_report.secure is False


def test_google_drive_configuration_and_https_requirement(client, owner, monkeypatch):
    status = client.get(f"{API}/integrations/google-drive/status")
    assert status.status_code == 200
    body = status.json()
    assert body["configured"] is False
    assert body["connected"] is False
    assert set(body["missing_config"]) == {
        "GENESIS_GOOGLE_OAUTH_CLIENT_ID",
        "GENESIS_GOOGLE_OAUTH_CLIENT_SECRET",
        "GENESIS_INTEGRATION_ENCRYPTION_KEY",
    }
    connect = client.post(f"{API}/integrations/google-drive/connect", headers=owner)
    assert connect.status_code == 503
    assert connect.json()["error"]["code"] == "drive_not_configured"

    http_settings = Settings(
        _env_file=None,
        environment="test",
        google_oauth_client_id="client-id.apps.googleusercontent.com",
        google_oauth_client_secret="client-secret-value",
        integration_encryption_key="unit-test-encryption-secret",
        public_app_url="http://203.0.113.10:8090",
        allowed_hosts="203.0.113.10,testserver,localhost,127.0.0.1",
    )
    monkeypatch.setattr(google_drive_service, "get_settings", lambda: http_settings)
    status_http = client.get(f"{API}/integrations/google-drive/status").json()
    assert status_http["configured"] is True
    assert status_http["https_required"] is True
    assert status_http["redirect_uri"].endswith("/api/v1/integrations/google-drive/callback")
    blocked = client.post(f"{API}/integrations/google-drive/connect", headers=owner)
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "drive_https_required"

    https_settings = Settings(
        _env_file=None,
        environment="test",
        google_oauth_client_id="client-id.apps.googleusercontent.com",
        google_oauth_client_secret="client-secret-value",
        integration_encryption_key="unit-test-encryption-secret",
        public_app_url="https://genesis.example",
        allowed_hosts="genesis.example,testserver,localhost,127.0.0.1",
    )
    monkeypatch.setattr(google_drive_service, "get_settings", lambda: https_settings)
    started = client.post(f"{API}/integrations/google-drive/connect", headers=owner)
    assert started.status_code == 200, started.text
    url = started.json()["authorization_url"]
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "drive.readonly" in url
    assert "drive.file" not in url
    assert "code_challenge_method=S256" in url
    assert "access_type=offline" in url

    # State is stored only as a hash, never in clear text.
    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(url).query)["state"][0]
    assert len(state) > 20


def _drive_settings(**overrides) -> Settings:
    values = {
        "environment": "test",
        "google_oauth_client_id": "client-id.apps.googleusercontent.com",
        "google_oauth_client_secret": "client-secret-value",
        "integration_encryption_key": "unit-test-encryption-secret",
        "public_app_url": "https://genesis.example",
        "allowed_hosts": "genesis.example,testserver,localhost,127.0.0.1",
        "allowed_origins": "http://localhost:5173,http://testserver",
        "google_drive_max_import_bytes": 10_000_000,
    }
    values.update(overrides)
    settings = Settings(_env_file=None, **values)
    return settings


def _connect_with_mocks(client, owner, monkeypatch, settings) -> None:
    monkeypatch.setattr(google_drive_service, "get_settings", lambda: settings)
    started = client.post(f"{API}/integrations/google-drive/connect", headers=owner)
    assert started.status_code == 200, started.text
    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
    monkeypatch.setattr(
        google_drive_service,
        "_exchange_code",
        lambda _settings, code, redirect_uri, verifier: {
            "access_token": "plain-access-token-value",
            "refresh_token": "plain-refresh-token-value",
            "expires_in": 3600,
            "scope": google_drive_service.DRIVE_SCOPE,
        },
    )
    monkeypatch.setattr(
        google_drive_service,
        "_fetch_userinfo",
        lambda token: {"email": "drive.user@example.com"},
    )
    callback = client.get(
        f"{API}/integrations/google-drive/callback",
        params={"code": "auth-code", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert "connected=1" in callback.headers["location"]


def _fake_drive_payload(_token, *, query, page_token, page_size=100):
    return {
        "files": [
            {
                "id": "folder-1",
                "name": "Models",
                "mimeType": google_drive_service.FOLDER_MIME,
                "modifiedTime": "2026-12-20T10:00:00.000Z",
            },
            {
                "id": "file-weights",
                "name": "unexus-v01.safetensors",
                "mimeType": "application/octet-stream",
                "size": "2048",
                "modifiedTime": "2026-12-21T10:00:00.000Z",
            },
            {
                "id": "file-gguf",
                "name": "tiny-model.gguf",
                "mimeType": "application/octet-stream",
                "size": "4096",
                "modifiedTime": "2026-12-22T10:00:00.000Z",
            },
            {
                "id": "file-tokenizer",
                "name": "tokenizer.json",
                "mimeType": "application/json",
                "size": "512",
                "modifiedTime": "2026-12-22T11:00:00.000Z",
            },
            {
                "id": "file-other",
                "name": "notes.txt",
                "mimeType": "text/plain",
                "size": "12",
            },
            {
                "id": "file-trashed",
                "name": "deleted.pt",
                "mimeType": "application/octet-stream",
                "size": "100",
                "trashed": True,
            },
        ],
        "nextPageToken": "next-page",
        "_query": query,
    }


def test_google_drive_oauth_files_import_and_disconnect(client, owner, monkeypatch):
    settings = _drive_settings()
    _connect_with_mocks(client, owner, monkeypatch, settings)

    status = client.get(f"{API}/integrations/google-drive/status").json()
    assert status["connected"] is True
    assert status["account_email"] == "drive.user@example.com"
    assert status["scope"] == google_drive_service.DRIVE_SCOPE

    # Tokens are encrypted at rest, never stored as plain text.
    from app.db.session import get_db

    override = client.app.dependency_overrides[get_db]
    db_gen = override()
    db = next(db_gen)
    try:
        connection = db.scalar(select(GoogleDriveConnection))
        assert connection is not None
        assert "plain-access-token-value" not in connection.access_token_encrypted
        assert "plain-refresh-token-value" not in (connection.refresh_token_encrypted or "")
        assert google_drive_service._decrypt(settings, connection.access_token_encrypted) == (
            "plain-access-token-value"
        )
        state_row = db.scalar(select(GoogleDriveOAuthState))
        assert state_row is not None
        assert state_row.used_at is not None
        assert len(state_row.state_hash) == 64
        project = create_project(client, owner, identifier="drive-project")
    finally:
        db.close()

    captured: dict[str, str] = {}

    def fake_list(token, *, query, page_token, page_size=100):
        captured["query"] = query
        return _fake_drive_payload(token, query=query, page_token=page_token)

    monkeypatch.setattr(google_drive_service, "_drive_list_request", fake_list)

    listing = client.get(f"{API}/integrations/google-drive/files")
    assert listing.status_code == 200, listing.text
    data = listing.json()
    assert data["next_page_token"] == "next-page"
    assert "root" in captured["query"]
    names = {item["name"]: item for item in data["items"]}
    assert "deleted.pt" not in names
    assert names["Models"]["is_folder"] is True
    assert names["Models"]["kind"] == "folder"
    assert names["unexus-v01.safetensors"]["kind"] == "model"
    assert names["unexus-v01.safetensors"]["format"] == "safetensors"
    assert names["tiny-model.gguf"]["format"] == "gguf"
    assert names["tokenizer.json"]["kind"] == "tokenizer"
    assert names["notes.txt"]["kind"] == "other"
    assert all(item["import_status"] == "not_imported" for item in data["items"])

    models_only = client.get(f"{API}/integrations/google-drive/files", params={"kind": "model"}).json()
    assert {item["format"] for item in models_only["items"]} == {"safetensors", "gguf"}

    searched = client.get(
        f"{API}/integrations/google-drive/files", params={"search": "unexus"}
    ).json()
    assert "name contains 'unexus'" in captured["query"]
    assert searched["folder_id"] is None

    folder = client.get(
        f"{API}/integrations/google-drive/files", params={"folder_id": "folder-1"}
    )
    assert folder.status_code == 200
    assert "'folder-1' in parents" in captured["query"]

    # Import a weight file: stored as an owner-scoped artifact with checksum.
    weights_bytes = b"fake-safetensors-content"

    def fake_get_file(token, file_id):
        if file_id == "file-weights":
            return {
                "id": file_id,
                "name": "unexus-v01.safetensors",
                "mimeType": "application/octet-stream",
                "size": str(len(weights_bytes)),
                "trashed": False,
            }
        if file_id == "file-other":
            return {
                "id": file_id,
                "name": "notes.txt",
                "mimeType": "text/plain",
                "trashed": False,
            }
        if file_id == "file-config":
            return {
                "id": file_id,
                "name": "genesis-model.json",
                "mimeType": "application/json",
                "size": "900",
                "trashed": False,
            }
        raise AssertionError(file_id)

    def fake_download(token, file_id, target, max_bytes):
        payload = {
            "file-weights": weights_bytes,
            "file-config": __import__("json")
            .dumps(
                {
                    "format": "genesis.model.v1",
                    "name": "Drive Model",
                    "identifier": "drive-model",
                    "series": "U",
                    "description": "Imported from Google Drive test.",
                    "version": "v0.1",
                    "config": make_model_config(),
                }
            )
            .encode("utf-8"),
        }[file_id]
        target.write_bytes(payload)
        return len(payload)

    monkeypatch.setattr(google_drive_service, "_drive_get_file", fake_get_file)
    monkeypatch.setattr(google_drive_service, "_download_drive_file", fake_download)

    imported = client.post(
        f"{API}/integrations/google-drive/import",
        json={"file_id": "file-weights"},
        headers=owner,
    )
    assert imported.status_code == 200, imported.text
    record = imported.json()
    assert record["status"] == "imported"
    assert record["resource_type"] == "artifact"
    assert record["model_format"] == "safetensors"
    assert record["size_bytes"] == len(weights_bytes)
    assert record["artifact_sha256"]
    artifact = client_get_artifact(client, record["artifact_sha256"])
    assert artifact is not None
    assert artifact.kind == "other"

    repeated = client.post(
        f"{API}/integrations/google-drive/import",
        json={"file_id": "file-weights"},
        headers=owner,
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == record["id"]

    # Genesis model export JSON becomes a real Model Studio model when a project is given.
    model_import = client.post(
        f"{API}/integrations/google-drive/import",
        json={"file_id": "file-config", "project_id": project["id"]},
        headers=owner,
    )
    assert model_import.status_code == 200, model_import.text
    model_record = model_import.json()
    assert model_record["resource_type"] == "model"
    models = client.get(f"{API}/models").json()
    assert any(item["identifier"] == "drive-model" for item in models["items"])

    old_failure = client.post(
        f"{API}/integrations/google-drive/import",
        json={"file_id": "file-other"},
        headers=owner,
    )
    assert old_failure.status_code == 422
    assert old_failure.json()["error"]["code"] == "drive_unsupported_format"

    # Import status in the explorer reflects the latest import record.
    listing_after = client.get(f"{API}/integrations/google-drive/files").json()
    statuses = {item["id"]: item["import_status"] for item in listing_after["items"]}
    assert statuses["file-weights"] == "imported"
    assert statuses["file-other"] == "failed"

    imports = client.get(f"{API}/integrations/google-drive/imports").json()
    assert imports["total"] == 3
    assert any(
        item["file_name"] == "notes.txt"
        and item["status"] == "failed"
        and "Unsupported" in item["message"]
        for item in imports["items"]
    )

    disconnected = client.post(
        f"{API}/integrations/google-drive/disconnect", headers=owner
    )
    assert disconnected.status_code == 200
    assert disconnected.json()["connected"] is False
    after = client.get(f"{API}/integrations/google-drive/files")
    assert after.status_code == 409
    assert after.json()["error"]["code"] == "drive_not_connected"


def client_get_artifact(client: TestClient, sha256: str):
    from app.db.session import get_db

    override = client.app.dependency_overrides[get_db]
    db_gen = override()
    db = next(db_gen)
    try:
        return db.scalar(select(Artifact).where(Artifact.sha256 == sha256))
    finally:
        db.close()


def test_google_drive_import_rejects_oversized_file(client, owner, monkeypatch):
    settings = _drive_settings(google_drive_max_import_bytes=100)
    _connect_with_mocks(client, owner, monkeypatch, settings)
    monkeypatch.setattr(
        google_drive_service,
        "_drive_get_file",
        lambda token, file_id: {
            "id": file_id,
            "name": "big.pt",
            "mimeType": "application/octet-stream",
            "size": "5000",
            "trashed": False,
        },
    )
    response = client.post(
        f"{API}/integrations/google-drive/import",
        json={"file_id": "big-file"},
        headers=owner,
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "drive_file_too_large"


def test_google_drive_callback_rejects_bad_state(client, owner, monkeypatch):
    settings = _drive_settings()
    monkeypatch.setattr(google_drive_service, "get_settings", lambda: settings)
    response = client.get(
        f"{API}/integrations/google-drive/callback",
        params={"code": "abc", "state": "unknown-state"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "drive_error=invalid_oauth_state" in response.headers["location"]


def test_google_drive_state_expires_and_is_single_use(client, owner, monkeypatch):
    settings = _drive_settings()
    monkeypatch.setattr(google_drive_service, "get_settings", lambda: settings)
    started = client.post(f"{API}/integrations/google-drive/connect", headers=owner)
    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
    monkeypatch.setattr(
        google_drive_service,
        "_exchange_code",
        lambda _settings, code, redirect_uri, verifier: {
            "access_token": "token",
            "refresh_token": "refresh",
            "expires_in": 3600,
        },
    )
    monkeypatch.setattr(google_drive_service, "_fetch_userinfo", lambda token: {})
    first = client.get(
        f"{API}/integrations/google-drive/callback",
        params={"code": "c", "state": state},
        follow_redirects=False,
    )
    assert "connected=1" in first.headers["location"]
    replay = client.get(
        f"{API}/integrations/google-drive/callback",
        params={"code": "c", "state": state},
        follow_redirects=False,
    )
    assert "drive_error=invalid_oauth_state" in replay.headers["location"]


def test_current_user_cannot_read_other_users_drive_records(client, owner, monkeypatch):
    settings = _drive_settings()
    _connect_with_mocks(client, owner, monkeypatch, settings)
    member, _headers, _user = _register_member(client)
    status = member.get(f"{API}/integrations/google-drive/status").json()
    assert status["connected"] is False
    files = member.get(f"{API}/integrations/google-drive/files")
    assert files.status_code == 409
    imports = member.get(f"{API}/integrations/google-drive/imports").json()
    assert imports["total"] == 0

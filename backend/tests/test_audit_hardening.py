"""Security hardening tests: hardware privacy, path restrictions, WS origins, isolation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from tests._m7_fixture import build_fixture
from tests.conftest import OTHER_PASSWORD
from tests.helpers import API, create_model, create_project

MEMBER_PAYLOAD = {
    "name": "Grace Member",
    "email": "member-audit@gcg.example",
    "password": OTHER_PASSWORD,
}


def _register_member(client: TestClient) -> tuple[TestClient, dict[str, str], dict]:
    member = TestClient(client.app)
    response = member.post(f"{API}/auth/register", json=MEMBER_PAYLOAD)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["csrf_token"]
    return member, {"X-CSRF-Token": body["csrf_token"]}, body["user"]


def test_regular_user_training_capabilities_hide_host_hardware(client, owner):
    member, _headers, _user = _register_member(client)

    member_caps = member.get(f"{API}/training/capabilities")
    assert member_caps.status_code == 200, member_caps.text
    data = member_caps.json()
    # The static catalog stays available, but host hardware/runtime is not disclosed.
    assert data["strategies"]
    assert data["precisions"]
    assert data["hardware"] is None
    assert data["torch_installed"] is None
    assert data["cuda_available"] is None
    assert any("restricted" in note.lower() for note in data["notes"])
    serialized = member_caps.text.lower()
    for forbidden in ("hostname", "cuda_version", "torch_version", "devices"):
        assert forbidden not in serialized

    owner_caps = client.get(f"{API}/training/capabilities")
    assert owner_caps.status_code == 200, owner_caps.text
    owner_data = owner_caps.json()
    assert owner_data["hardware"] is not None
    assert "devices" in owner_data["hardware"]
    assert owner_data["hardware"]["torch_installed"] is True


def test_source_scan_rejects_arbitrary_paths_for_regular_users(
    client, owner, tmp_path, monkeypatch
):
    root = tmp_path / "authorized-source"
    build_fixture(root)
    settings = get_settings()
    monkeypatch.setattr(settings, "unexus_source_dir", "")

    member, headers, _user = _register_member(client)
    member_project = create_project(member, headers, identifier="member-import")

    denied = member.post(
        f"{API}/imports/scan",
        json={"project_id": member_project["id"], "source_path": str(root)},
        headers=headers,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "source_path_not_allowed"

    # Operators can still scan an explicit path before a source root is configured.
    owner_project = create_project(client, owner, identifier="owner-import")
    allowed = client.post(
        f"{API}/imports/scan",
        json={"project_id": owner_project["id"], "source_path": str(root)},
        headers=owner,
    )
    assert allowed.status_code == 201, allowed.text

    # A regular user may use the configured authorized root.
    monkeypatch.setattr(settings, "unexus_source_dir", str(root))
    configured = member.post(
        f"{API}/imports/scan",
        json={"project_id": member_project["id"]},
        headers=headers,
    )
    assert configured.status_code == 201, configured.text

    # Once a root is configured, supplied paths must stay inside it, even for operators.
    outside = tmp_path / "outside-source"
    outside.mkdir()
    (outside / "notes.txt").write_text("not genesis data", encoding="utf-8")
    escape = client.post(
        f"{API}/imports/scan",
        json={"project_id": owner_project["id"], "source_path": str(outside)},
        headers=owner,
    )
    assert escape.status_code == 403, escape.text
    assert escape.json()["error"]["code"] == "source_path_not_allowed"


def test_websocket_rejects_cross_site_origin(client, owner):
    ws_path = f"{API}/ws/events"

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(ws_path, headers={"Origin": "https://evil.example"}):
            pass
    assert exc.value.code == 4403

    with client.websocket_connect(ws_path, headers={"Origin": "http://localhost:5173"}) as ws:
        first = ws.receive_json()
        assert first["type"] == "connected"


def test_cross_account_resources_and_audit_are_isolated(client, owner):
    project = create_project(client, owner, identifier="private-project")
    model = create_model(client, owner, project["id"], identifier="private-model")
    member, member_headers, _user = _register_member(client)

    assert member.get(f"{API}/projects/{project['id']}", headers=member_headers).status_code == 404
    assert member.get(f"{API}/models/{model['id']}", headers=member_headers).status_code == 404
    assert member.delete(f"{API}/projects/{project['id']}", headers=member_headers).status_code == 404
    assert member.patch(
        f"{API}/projects/{project['id']}",
        json={"name": "Hijacked"},
        headers=member_headers,
    ).status_code == 404

    # Lists are owner-scoped.
    assert member.get(f"{API}/projects", headers=member_headers).json()["total"] == 0
    assert member.get(f"{API}/models", headers=member_headers).json()["total"] == 0

    owner_audit = client.get(f"{API}/audit", headers=owner).json()
    assert any(item["resource_type"] == "project" for item in owner_audit["items"])
    member_audit = member.get(f"{API}/audit", headers=member_headers).json()
    # The member only sees its own registration event, never the owner's project activity.
    assert all(item["resource_type"] != "project" for item in member_audit["items"])
    assert all(item["resource_id"] == _user["id"] for item in member_audit["items"])

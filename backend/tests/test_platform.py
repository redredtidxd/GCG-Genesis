import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.middleware import BodyLimitMiddleware
from app.main import create_app
from tests.helpers import (
    API,
    create_dataset,
    create_model,
    create_model_version,
    create_project,
    upload_version,
)


def test_audit_log_records_resource_changes_and_paginates(client, owner):
    with TestClient(client.app) as anonymous:
        assert anonymous.get(f"{API}/audit").status_code == 401
        assert anonymous.get(f"{API}/resources").status_code == 401
        assert anonymous.get(f"{API}/jobs").status_code == 401

    project = create_project(client, owner, name="Audit Project", identifier="audit-project")
    client.patch(
        f"{API}/projects/{project['id']}",
        json={"name": "Audit Project Renamed", "description": "Updated."},
        headers=owner,
    )
    model = create_model(client, owner, project["id"], name="Audit Model", identifier="audit-model")
    version = create_model_version(client, owner, model["id"])
    dataset = create_dataset(client, owner, project["id"], name="Audit Data", identifier="audit-data")
    imported = upload_version(client, owner, dataset["id"], version="v0.1").json()
    client.post(
        f"{API}/datasets/{dataset['id']}/versions/{imported['id']}/split",
        json={"seed": 3, "train_percent": 80, "validation_percent": 10, "test_percent": 10},
        headers=owner,
    )
    client.delete(f"{API}/datasets/{dataset['id']}", headers=owner)
    client.delete(f"{API}/models/{model['id']}", headers=owner)

    audit = client.get(f"{API}/audit?limit=100").json()
    assert audit["total"] == 9
    actions = {item["action"] for item in audit["items"]}
    assert {
        "project.created",
        "project.updated",
        "model.created",
        "model.version_created",
        "dataset.created",
        "dataset.version_imported",
        "dataset.split_created",
        "dataset.deleted",
        "model.deleted",
    } <= actions
    first = audit["items"][0]
    assert first["actor_name"] == "Ada Lovelace"
    assert first["actor_id"]
    assert first["created_at"].endswith("Z")
    assert "summary" in first and first["summary"]

    # Deleted resources stay in the history; their resource IDs are still recorded.
    deleted_events = [item for item in audit["items"] if item["action"] == "model.deleted"]
    assert deleted_events and deleted_events[0]["resource_id"] == model["id"]
    version_event = [item for item in audit["items"] if item["action"] == "model.version_created"][0]
    assert version_event["resource_type"] == "model_version"
    assert version_event["resource_id"] == version["id"]

    model_events = client.get(f"{API}/audit?resource_type=model").json()
    assert all(item["resource_type"] == "model" for item in model_events["items"])
    assert {item["action"] for item in model_events["items"]} == {
        "model.created",
        "model.deleted",
    }

    page = client.get(f"{API}/audit?limit=2&offset=1").json()
    assert page["total"] == audit["total"]
    assert len(page["items"]) == 2
    assert page["items"][0]["id"] == audit["items"][1]["id"]
    assert client.get(f"{API}/audit?limit=0").status_code == 422
    assert client.get(f"{API}/audit?limit=101").status_code == 422


def test_resources_reflect_models_datasets_and_limits(client, owner):
    empty = client.get(f"{API}/resources").json()
    assert empty["storage"]["used_bytes"] == 0
    assert empty["storage"]["artifacts"] == 0
    assert empty["storage"]["kinds"] == {}
    assert empty["counts"] == {
        "models": 0,
        "model_versions": 0,
        "datasets": 0,
        "dataset_versions": 0,
        "dataset_records": 0,
        "jobs_total": 0,
        "jobs_active": 0,
    }
    assert empty["limits"]["max_storage_bytes"] == empty["storage"]["limit_bytes"]
    assert empty["limits"]["max_upload_bytes"] > 0
    assert empty["limits"]["max_dataset_records"] > 0

    project = create_project(client, owner)
    model = create_model(client, owner, project["id"])
    create_model_version(client, owner, model["id"], version="v0.1")
    create_model_version(client, owner, model["id"], version="v0.2")
    dataset = create_dataset(client, owner, project["id"])
    version = upload_version(client, owner, dataset["id"], content="one\ntwo\n", version="v0.1").json()

    summary = client.get(f"{API}/resources").json()
    assert summary["counts"]["models"] == 1
    assert summary["counts"]["model_versions"] == 2
    assert summary["counts"]["datasets"] == 1
    assert summary["counts"]["dataset_versions"] == 1
    assert summary["counts"]["dataset_records"] == 2
    assert summary["counts"]["jobs_total"] == 1
    assert summary["counts"]["jobs_active"] == 0
    assert summary["storage"]["used_bytes"] == version["byte_size"]
    assert summary["storage"]["artifacts"] == 1
    assert summary["storage"]["kinds"] == {"dataset_source": version["byte_size"]}


def test_jobs_record_completed_and_failed_imports(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"])

    ok = upload_version(client, owner, dataset["id"], content="alpha\nbeta\n", version="v0.1")
    assert ok.status_code == 201
    bad = upload_version(client, owner, dataset["id"], content="", version="v0.2")
    assert bad.status_code == 422

    jobs = client.get(f"{API}/jobs").json()
    assert jobs["total"] == 2
    states = {item["state"] for item in jobs["items"]}
    assert states == {"completed", "failed"}
    completed = client.get(f"{API}/jobs?state=completed").json()["items"][0]
    assert completed["project_name"] == project["name"]
    assert completed["kind"] == "dataset.import"
    assert completed["result"]["record_count"] == 2
    assert completed["result"]["dataset_version_id"] == ok.json()["id"]
    assert completed["error_code"] is None
    failed = client.get(f"{API}/jobs?state=failed").json()["items"][0]
    assert failed["error_code"] == "validation_error"
    assert failed["result"] is None

    fetched = client.get(f"{API}/jobs/{completed['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == completed["id"]
    assert client.get(f"{API}/jobs/{failed['id']}").json()["error_message"]
    assert client.get(f"{API}/jobs/does-not-exist").status_code == 404
    assert client.get(f"{API}/jobs?state=unknown").status_code == 422
    assert client.get(f"{API}/jobs?limit=1&offset=1").json()["total"] == 2


def test_overview_counts_real_models_datasets_and_storage(client, owner):
    project = create_project(client, owner, identifier="overview-models", name="Overview Models")
    model = create_model(client, owner, project["id"])
    create_model_version(client, owner, model["id"])
    dataset = create_dataset(client, owner, project["id"], name="Overview Data", identifier="overview-data")
    upload_version(client, owner, dataset["id"], content="overview text\n", version="v0.1")

    body = client.get(f"{API}/overview").json()
    assert body["counts"]["projects_total"] == 1
    assert body["counts"]["models_total"] == 1
    assert body["counts"]["datasets_total"] == 1
    assert body["counts"]["storage_bytes"] == len("overview text\n")
    assert body["counts"]["active_jobs"] == 0
    assert body["active_jobs"] == []
    assert body["compute_environments"] == []
    assert body["gpu_resources"] == []
    assert body["recent_experiments"] == []
    assert body["recent_checkpoints"] == []


def test_production_settings_hide_docs_unless_explicit_and_guard_limits():
    pg_url = "postgresql+psycopg://genesis:test@127.0.0.1:5432/genesis"
    production = Settings(
        environment="production",
        database_url=pg_url,
        cookie_secure=True,
        _env_file=None,
    )
    assert production.expose_docs is False

    explicit = Settings(
        environment="production",
        database_url=pg_url,
        cookie_secure=True,
        expose_docs=True,
        _env_file=None,
    )
    assert explicit.expose_docs is True

    # Production always requires PostgreSQL and an explicit HTTP/IP opt-in.
    with pytest.raises(ValidationError):
        Settings(environment="production", cookie_secure=True, _env_file=None)
    with pytest.raises(ValidationError):
        Settings(environment="production", database_url=pg_url, cookie_secure=False, _env_file=None)
    http_ip = Settings(
        environment="production",
        database_url=pg_url,
        cookie_secure=False,
        allow_insecure_http=True,
        _env_file=None,
    )
    assert http_ip.allow_insecure_http is True
    assert http_ip.expose_docs is False
    with pytest.raises(ValidationError):
        Settings(
            environment="test",
            max_upload_bytes=200,
            max_storage_bytes=100,
            _env_file=None,
        )
    with pytest.raises(ValidationError):
        Settings(environment="test", allowed_origins="*", _env_file=None)


def test_built_frontend_is_served_with_spa_fallback_and_safe_api_404(tmp_path):
    frontend = tmp_path / "dist"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text("<html><body>Genesis UI</body></html>", encoding="utf-8")
    (frontend / "assets" / "app.js").write_text("console.log('genesis');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")

    settings = Settings(
        environment="test",
        database_url="sqlite://",
        auto_migrate=False,
        frontend_dir=str(frontend),
        _env_file=None,
    )
    with TestClient(create_app(settings)) as web:
        root = web.get("/")
        assert root.status_code == 200
        assert "Genesis UI" in root.text
        csp = root.headers["content-security-policy"]
        assert "script-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert root.headers["x-content-type-options"] == "nosniff"
        assert root.headers["x-frame-options"] == "DENY"

        asset = web.get("/assets/app.js")
        assert asset.status_code == 200
        assert "genesis" in asset.text

        # Client-side route gets index.html; unknown API paths stay JSON 404.
        spa = web.get("/projects/example")
        assert spa.status_code == 200
        assert "Genesis UI" in spa.text
        missing = web.get(f"{API}/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        # Path traversal must never serve files outside the frontend directory.
        escaped = web.get("/%2e%2e/secret.txt")
        assert escaped.status_code in (200, 404)
        assert "do not serve" not in escaped.text


def test_body_limit_middleware_limits_streamed_bodies():
    async def inner_app(scope, receive, send):
        while True:
            message = await receive()
            if message["type"] != "http.request" or not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = BodyLimitMiddleware(
        inner_app,
        default_limit=10,
        upload_limit=100,
        upload_path_pattern=r"^/api/v1/datasets/[^/]+/versions/import$",
    )

    async def run(path: str, chunks: list[bytes], method: str = "POST") -> list[dict]:
        messages: list[dict] = []
        queue = [{"type": "http.request", "body": chunk, "more_body": True} for chunk in chunks]

        async def receive():
            if queue:
                return queue.pop(0)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [],
            "query_string": b"",
        }
        await middleware(scope, receive, send)
        return messages

    too_large = asyncio.run(run("/api/v1/auth/login", [b"123456", b"789012"]))
    assert too_large[0]["status"] == 413
    assert b"payload_too_large" in too_large[1]["body"]

    upload_ok = asyncio.run(run("/api/v1/datasets/abc/versions/import", [b"x" * 60, b"y" * 30]))
    assert upload_ok[0]["status"] == 200

    upload_large = asyncio.run(run("/api/v1/datasets/abc/versions/import", [b"x" * 60, b"y" * 60]))
    assert upload_large[0]["status"] == 413

    get_large = asyncio.run(run("/api/v1/auth/login", [b"x" * 50], method="GET"))
    assert get_large[0]["status"] == 200

from fastapi.testclient import TestClient

from app.core.utils import new_id, utcnow
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.user import User
from app.schemas.model import ModelConfig
from app.services.model_params import estimate_parameters
from tests.helpers import API, create_model, create_model_version, create_project, make_model_config


def test_parameter_estimate_matches_direct_calculation():
    # Values calculated by hand from the documented formula.
    base = ModelConfig.model_validate(make_model_config())
    assert estimate_parameters(base).model_dump() == {
        "embedding": 6400,
        "attention": 32768,
        "feed_forward": 49152,
        "norm": 320,
        "output_head": 0,
        "total": 88640,
    }

    full = ModelConfig.model_validate(
        make_model_config(
            tie_embeddings=False,
            bias=True,
            norm="layernorm",
            activation="gelu",
            positional_encoding="learned",
        )
    )
    result = estimate_parameters(full)
    assert (
        result.embedding,
        result.attention,
        result.feed_forward,
        result.norm,
        result.output_head,
        result.total,
    ) == (8448, 33280, 33152, 640, 6400, 81920)

    gqa = ModelConfig.model_validate(make_model_config(num_kv_heads=2, activation="gelu"))
    assert estimate_parameters(gqa).total == 64064

    mqa = ModelConfig.model_validate(make_model_config(num_kv_heads=1))
    assert estimate_parameters(mqa).total == 76352


def test_model_config_validation_messages():
    cases = [
        ({"attention_heads": 5}, "config.attention_heads"),
        ({"num_layers": 0}, "config.num_layers"),
        ({"feed_forward_size": 4}, "config.feed_forward_size"),
        ({"context_length": 0}, "config.context_length"),
        ({"vocab_size": 50, "tokenizer": {"vocab_size": 60}}, "config.tokenizer"),
        ({"num_kv_heads": 3}, "config.num_kv_heads"),
        ({"architecture": "encoder_only"}, "config.architecture"),
        ({"unknown_field": 1}, "config.unknown_field"),
    ]
    for overrides, expected_field in cases:
        try:
            ModelConfig.model_validate(make_model_config(**overrides))
        except Exception as exc:  # pydantic ValidationError
            locations = [".".join(str(part) for part in error["loc"]) for error in exc.errors()]
            expected = expected_field.removeprefix("config.")
            assert expected in locations, (overrides, locations)
        else:
            raise AssertionError(f"Expected validation to fail for {overrides}")


def test_model_and_version_lifecycle(client, owner, project_payload):
    project = create_project(client, owner, identifier="unexus", name="uNexus")
    model = create_model(client, owner, project["id"], identifier="unexus-core")
    assert model["series"] == "U"
    assert model["project_name"] == "uNexus"
    assert model["status"] == "active"
    assert model["version_count"] == 0
    assert model["latest_version"] is None

    duplicate = client.post(
        f"{API}/models",
        json={
            "project_id": project["id"],
            "name": "Another",
            "identifier": "unexus-core",
            "series": "D",
            "description": "",
        },
        headers=owner,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "model_identifier_taken"
    assert duplicate.json()["error"]["fields"][0]["field"] == "identifier"

    version = create_model_version(client, owner, model["id"])
    assert version["version"] == "v0.1"
    assert version["param_count"] == 88640
    assert version["param_breakdown"]["total"] == 88640
    assert version["config"]["tokenizer"] == {"kind": "bpe", "vocab_size": 100}
    assert version["created_at"].endswith("Z")

    duplicate_version = client.post(
        f"{API}/models/{model['id']}/versions",
        json={"version": "v0.1", "config": make_model_config()},
        headers=owner,
    )
    assert duplicate_version.status_code == 409
    assert duplicate_version.json()["error"]["code"] == "model_version_taken"

    detail = client.get(f"{API}/models/{model['id']}").json()
    assert detail["version_count"] == 1
    assert detail["latest_version"]["id"] == version["id"]
    assert detail["latest_version"]["param_count"] == 88640
    assert detail["versions"][0]["id"] == version["id"]

    # Invalid configurations report the nested field.
    bad_cases = [
        (make_model_config(attention_heads=5), "config.attention_heads"),
        (make_model_config(num_layers=0), "config.num_layers"),
        (make_model_config(vocab_size=50, tokenizer={"vocab_size": 60}), "config.tokenizer"),
        (make_model_config(num_kv_heads=3), "config.num_kv_heads"),
        (make_model_config(architecture="encoder_only"), "config.architecture"),
        (make_model_config(extra_term=1), "config.extra_term"),
    ]
    for config, expected_field in bad_cases:
        response = client.post(
            f"{API}/models/{model['id']}/versions",
            json={"version": "v0.2", "config": config},
            headers=owner,
        )
        assert response.status_code == 422, config
        fields = {item["field"] for item in response.json()["error"]["fields"]}
        assert expected_field in fields, (expected_field, fields)

    archived = client.patch(
        f"{API}/models/{model['id']}", json={"status": "archived"}, headers=owner
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    blocked = client.post(
        f"{API}/models/{model['id']}/versions",
        json={"version": "v0.2", "config": make_model_config()},
        headers=owner,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "model_archived"

    restored = client.patch(
        f"{API}/models/{model['id']}", json={"status": "active", "name": "uNexus Core"}, headers=owner
    )
    assert restored.status_code == 200
    assert restored.json()["name"] == "uNexus Core"
    assert restored.json()["status"] == "active"

    deleted = client.delete(f"{API}/models/{model['id']}", headers=owner)
    assert deleted.status_code == 204
    assert client.get(f"{API}/models/{model['id']}").status_code == 404
    assert client.get(f"{API}/models/{model['id']}/versions/{version['id']}/export").status_code == 404


def test_model_routes_require_auth_and_csrf(client, owner, project_payload):
    project = create_project(client, owner)
    model = create_model(client, owner, project["id"])

    with TestClient(client.app) as anonymous:
        assert anonymous.get(f"{API}/models").status_code == 401
        assert anonymous.get(f"{API}/models/{model['id']}").status_code == 401
        assert (
            anonymous.post(
                f"{API}/models",
                json={"project_id": project["id"], "name": "X Model", "identifier": "x-model", "series": "U", "description": ""},
                headers=owner,
            ).status_code
            == 401
        )

    assert (
        client.post(
            f"{API}/models",
            json={"project_id": project["id"], "name": "X Model", "identifier": "x-model", "series": "U", "description": ""},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/models/{model['id']}/versions",
            json={"version": "v0.1", "config": make_model_config()},
        ).status_code
        == 403
    )


def test_model_list_filters_search_and_pagination(client, owner):
    first = create_project(client, owner, name="Alpha Project", identifier="alpha-project")
    second = create_project(client, owner, name="Beta Project", identifier="beta-project")
    first_model = create_model(client, owner, first["id"], name="uNexus One", identifier="unexus-one", series="U")
    second_model = create_model(client, owner, first["id"], name="Dedalus Small", identifier="dedalus-small", series="D")
    create_model(client, owner, second["id"], name="Nyx Base", identifier="nyx-base", series="N")
    create_model_version(client, owner, first_model["id"])
    client.patch(f"{API}/models/{first_model['id']}", json={"status": "archived"}, headers=owner)

    assert client.get(f"{API}/models").json()["total"] == 3
    by_project = client.get(f"{API}/models?project_id={first['id']}").json()
    assert by_project["total"] == 2
    assert {item["identifier"] for item in by_project["items"]} == {"unexus-one", "dedalus-small"}

    assert client.get(f"{API}/models?series=D").json()["items"][0]["id"] == second_model["id"]
    archived = client.get(f"{API}/models?status=archived").json()
    assert archived["total"] == 1
    assert archived["items"][0]["id"] == first_model["id"]

    search = client.get(f"{API}/models?search=NYX").json()
    assert search["total"] == 1
    assert search["items"][0]["identifier"] == "nyx-base"

    page = client.get(f"{API}/models?limit=1&offset=1").json()
    assert page["total"] == 3
    assert len(page["items"]) == 1

    assert client.get(f"{API}/models?series=Z").status_code == 422
    assert client.get(f"{API}/models?status=deleted").status_code == 422
    assert client.get(f"{API}/models?limit=0").status_code == 422


def test_model_export_import_roundtrip(client, owner):
    project = create_project(client, owner, identifier="export-source", name="Export Source")
    model = create_model(client, owner, project["id"], name="uNexus v0.1", identifier="unexus-v01", series="U")
    config = make_model_config(
        hidden_size=128,
        attention_heads=8,
        num_kv_heads=2,
        num_layers=3,
        feed_forward_size=256,
        context_length=64,
        vocab_size=256,
        tokenizer={"kind": "unigram", "vocab_size": 256},
        activation="gelu",
        norm="layernorm",
        positional_encoding="learned",
        bias=True,
        tie_embeddings=False,
    )
    version = create_model_version(client, owner, model["id"], version="v0.1", config=config)

    exported_response = client.get(
        f"{API}/models/{model['id']}/versions/{version['id']}/export"
    )
    assert exported_response.status_code == 200
    exported = exported_response.json()
    assert exported["format"] == "genesis.model.v1"
    assert exported["name"] == "uNexus v0.1"
    assert exported["identifier"] == "unexus-v01"
    assert exported["version"] == "v0.1"
    assert exported["config"] == version["config"]

    destination = create_project(client, owner, identifier="export-target", name="Export Target")
    imported = client.post(
        f"{API}/models/import",
        json={
            "project_id": destination["id"],
            "name": exported["name"],
            "identifier": "unexus-imported",
            "series": exported["series"],
            "description": exported["description"],
            "version": exported["version"],
            "config": exported["config"],
        },
        headers=owner,
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    assert body["project_id"] == destination["id"]
    assert body["version_count"] == 1
    assert body["versions"][0]["config"] == version["config"]
    assert body["versions"][0]["param_count"] == version["param_count"]
    assert body["versions"][0]["param_breakdown"] == version["param_breakdown"]

    duplicate = client.post(
        f"{API}/models/import",
        json={
            "project_id": destination["id"],
            "name": exported["name"],
            "identifier": "unexus-imported",
            "series": exported["series"],
            "description": exported["description"],
            "version": "v0.2",
            "config": exported["config"],
        },
        headers=owner,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "model_identifier_taken"


def test_models_are_scoped_to_owner(client, owner, session_factory):
    own_project = create_project(client, owner, identifier="own-project", name="Own Project")
    own_model = create_model(client, owner, own_project["id"], name="Own Model", identifier="own-model")

    other_id = new_id()
    foreign_project_id = new_id()
    foreign_model_id = new_id()
    foreign_version_id = new_id()
    with session_factory() as db:
        db.add(
            User(
                id=other_id,
                email="other-models@gcg.example",
                name="Other Owner",
                password_hash="not-used-in-this-test",
                role="owner",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Project(
                id=foreign_project_id,
                owner_id=other_id,
                name="Foreign Project",
                identifier="foreign-project",
                description="",
                objective="experimental",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            RegisteredModel(
                id=foreign_model_id,
                owner_id=other_id,
                project_id=foreign_project_id,
                name="Foreign Model",
                identifier="foreign-model",
                series="D",
                description="",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            ModelVersion(
                id=foreign_version_id,
                model_id=foreign_model_id,
                version="v0.1",
                config=make_model_config(),
                param_count=88640,
                param_breakdown=estimate_parameters(ModelConfig.model_validate(make_model_config())).model_dump(),
                created_at=utcnow(),
            )
        )
        db.commit()

    listing = client.get(f"{API}/models").json()
    assert {item["id"] for item in listing["items"]} == {own_model["id"]}
    assert client.get(f"{API}/models/{foreign_model_id}").status_code == 404
    assert (
        client.patch(f"{API}/models/{foreign_model_id}", json={"name": "Stolen"}, headers=owner).status_code
        == 404
    )
    assert client.delete(f"{API}/models/{foreign_model_id}", headers=owner).status_code == 404
    assert (
        client.get(f"{API}/models/{foreign_model_id}/versions/{foreign_version_id}/export").status_code
        == 404
    )
    assert (
        client.post(
            f"{API}/models/{foreign_model_id}/versions",
            json={"version": "v0.2", "config": make_model_config()},
            headers=owner,
        ).status_code
        == 404
    )
    foreign_create = client.post(
        f"{API}/models",
        json={
            "project_id": foreign_project_id,
            "name": "Injected",
            "identifier": "injected",
            "series": "U",
            "description": "",
        },
        headers=owner,
    )
    assert foreign_create.status_code == 404
    assert foreign_create.json()["error"]["code"] == "project_not_found"

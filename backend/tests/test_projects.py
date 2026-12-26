from fastapi.testclient import TestClient

from app.core.utils import new_id, utcnow
from app.models.project import Project
from app.models.user import User

API = "/api/v1"


def test_project_routes_require_auth_and_csrf(client, owner, project_payload):
    payload = project_payload()

    with TestClient(client.app) as anonymous:
        assert anonymous.get(f"{API}/projects").status_code == 401
        # A CSRF header does not replace a valid session.
        assert (
            anonymous.post(f"{API}/projects", json=payload, headers=owner).status_code == 401
        )

    # The owner fixture keeps a valid session cookie; omit the CSRF header.
    assert client.post(f"{API}/projects", json=payload).status_code == 403


def test_project_crud_flow(client, owner, project_payload):
    created = client.post(f"{API}/projects", json=project_payload(), headers=owner)
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "uNexus v0.1"
    assert project["identifier"] == "unexus-v01"
    assert project["status"] == "active"
    assert project["objective"] == "pretraining"
    assert project["created_at"].endswith("Z")
    assert project["updated_at"].endswith("Z")

    project_id = project["id"]
    fetched = client.get(f"{API}/projects/{project_id}")
    assert fetched.status_code == 200
    assert fetched.json() == project

    updated = client.patch(
        f"{API}/projects/{project_id}",
        json={
            "name": "uNexus v0.1 Research",
            "description": "Updated scope.",
            "objective": "continued_pretraining",
            "status": "archived",
        },
        headers=owner,
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "uNexus v0.1 Research"
    assert body["description"] == "Updated scope."
    assert body["objective"] == "continued_pretraining"
    assert body["status"] == "archived"

    listed = client.get(f"{API}/projects")
    assert listed.status_code == 200
    listing = listed.json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == project_id

    deleted = client.delete(f"{API}/projects/{project_id}", headers=owner)
    assert deleted.status_code == 204
    assert client.get(f"{API}/projects/{project_id}").status_code == 404
    assert client.get(f"{API}/projects").json()["total"] == 0


def test_duplicate_identifier_is_rejected_with_field_error(client, owner, project_payload):
    assert client.post(f"{API}/projects", json=project_payload(), headers=owner).status_code == 201
    duplicate = client.post(f"{API}/projects", json=project_payload(), headers=owner)
    assert duplicate.status_code == 409
    error = duplicate.json()["error"]
    assert error["code"] == "project_identifier_taken"
    assert error["fields"] == [
        {"field": "identifier", "message": "This identifier is already in use."}
    ]


def test_invalid_project_fields_are_explained(client, owner, project_payload):
    cases = [
        {"identifier": "Uppercase-ID"},
        {"identifier": "a"},
        {"identifier": "1starts-with-number"},
        {"identifier": "bad--double"},
        {"identifier": "trailing-"},
        {"name": "A"},
        {"name": "x" * 81},
        {"description": "x" * 2001},
        {"objective": "unsupported"},
    ]
    for override in cases:
        response = client.post(f"{API}/projects", json=project_payload(**override), headers=owner)
        assert response.status_code == 422, override
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert error["fields"], override

    empty_update = client.patch(
        f"{API}/projects/does-not-exist", json={}, headers=owner
    )
    assert empty_update.status_code == 422


def test_list_filters_search_status_and_pagination(client, owner, project_payload):
    for payload in [
        project_payload(name="Alpha Pretrain", identifier="alpha-pretrain", description="First model"),
        project_payload(name="Beta Tune", identifier="beta-tune", description="Instruction data"),
        project_payload(name="Gamma Lab", identifier="gamma-lab", description="100% research"),
    ]:
        assert client.post(f"{API}/projects", json=payload, headers=owner).status_code == 201

    gamma_id = client.get(f"{API}/projects?search=gamma").json()["items"][0]["id"]
    client.patch(f"{API}/projects/{gamma_id}", json={"status": "archived"}, headers=owner)

    active = client.get(f"{API}/projects?status=active").json()
    assert active["total"] == 2
    assert all(item["status"] == "active" for item in active["items"])

    archived = client.get(f"{API}/projects?status=archived").json()
    assert archived["total"] == 1
    assert archived["items"][0]["identifier"] == "gamma-lab"

    search = client.get(f"{API}/projects?search=INSTRUCTION").json()
    assert search["total"] == 1
    assert search["items"][0]["identifier"] == "beta-tune"

    # LIKE wildcards are escaped; a literal percent sign should not match every row.
    literal = client.get(f"{API}/projects?search=%25").json()
    assert literal["total"] == 1
    assert literal["items"][0]["identifier"] == "gamma-lab"

    page = client.get(f"{API}/projects?limit=1&offset=1").json()
    assert page["total"] == 3
    assert len(page["items"]) == 1
    assert page["limit"] == 1
    assert page["offset"] == 1

    assert client.get(f"{API}/projects?limit=0").status_code == 422
    assert client.get(f"{API}/projects?limit=101").status_code == 422
    assert client.get(f"{API}/projects?status=deleted").status_code == 422


def test_projects_are_scoped_to_their_owner(client, owner, session_factory, project_payload):
    created = client.post(f"{API}/projects", json=project_payload(), headers=owner)
    assert created.status_code == 201
    own_id = created.json()["id"]

    other_id = new_id()
    foreign_project_id = new_id()
    with session_factory() as db:
        db.add(
            User(
                id=other_id,
                email="other@gcg.example",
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
                description="Belongs to another owner.",
                objective="experimental",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.commit()

    listing = client.get(f"{API}/projects").json()
    assert {item["id"] for item in listing["items"]} == {own_id}

    assert client.get(f"{API}/projects/{foreign_project_id}").status_code == 404
    assert (
        client.patch(
            f"{API}/projects/{foreign_project_id}", json={"name": "Stolen"}, headers=owner
        ).status_code
        == 404
    )
    assert client.delete(f"{API}/projects/{foreign_project_id}", headers=owner).status_code == 404

    with session_factory() as db:
        assert db.get(Project, foreign_project_id).name == "Foreign Project"

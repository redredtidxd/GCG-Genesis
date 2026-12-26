API = "/api/v1"


def test_overview_requires_auth(client):
    response = client.get(f"{API}/overview")
    assert response.status_code == 401


def test_empty_overview_reports_only_real_empty_collections(client, owner):
    response = client.get(f"{API}/overview")
    assert response.status_code == 200
    body = response.json()

    assert body["generated_at"].endswith("Z")
    assert body["counts"] == {
        "projects_total": 0,
        "projects_active": 0,
        "models_total": 0,
        "datasets_total": 0,
        "storage_bytes": 0,
        "active_jobs": 0,
        "compute_environments": 0,
        "checkpoints": 0,
    }
    for key in (
        "recent_projects",
        "active_jobs",
        "compute_environments",
        "gpu_resources",
        "recent_experiments",
        "recent_checkpoints",
    ):
        assert body[key] == []


def test_overview_reflects_real_projects(client, owner, project_payload):
    for index in range(6):
        payload = project_payload(
            name=f"Project {index}",
            identifier=f"project-{index}",
            description="",
        )
        response = client.post(f"{API}/projects", json=payload, headers=owner)
        assert response.status_code == 201
        if index == 0:
            project_id = response.json()["id"]

    archived = client.patch(
        f"{API}/projects/{project_id}", json={"status": "archived"}, headers=owner
    )
    assert archived.status_code == 200

    body = client.get(f"{API}/overview").json()
    assert body["counts"]["projects_total"] == 6
    assert body["counts"]["projects_active"] == 5
    assert len(body["recent_projects"]) == 5
    # Project 0 was archived last, so its updated_at is the most recent.
    assert body["recent_projects"][0]["identifier"] == "project-0"
    assert [item["identifier"] for item in body["recent_projects"][1:]] == [
        "project-5",
        "project-4",
        "project-3",
        "project-2",
    ]
    # Modules that do not exist in Phase 1 never fabricate records.
    assert body["counts"]["active_jobs"] == 0
    assert body["active_jobs"] == []
    assert body["compute_environments"] == []
    assert body["gpu_resources"] == []
    assert body["recent_experiments"] == []
    assert body["recent_checkpoints"] == []

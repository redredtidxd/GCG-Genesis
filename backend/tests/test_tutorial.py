from fastapi.testclient import TestClient

from tests.helpers import (
    API,
    create_dataset,
    create_model,
    create_model_version,
    create_project,
    upload_version,
)

EMPTY_REQUIREMENTS = {
    "project": False,
    "model": False,
    "model_version": False,
    "dataset": False,
    "dataset_version": False,
    "dataset_split": False,
    "google_drive": False,
}


def test_tutorial_requires_auth_and_starts_empty(client, owner):
    with TestClient(client.app) as anonymous:
        assert anonymous.get(f"{API}/tutorial/progress").status_code == 401
        assert (
            anonymous.put(
                f"{API}/tutorial/progress/understanding-the-workspace",
                json={"completed": True},
            ).status_code
            == 401
        )

    state = client.get(f"{API}/tutorial/progress").json()
    assert state == {"items": [], "requirements": EMPTY_REQUIREMENTS}


def test_manual_lesson_progress_is_idempotent_and_reversible(client, owner):
    lesson = "understanding-the-workspace"

    missing_csrf = client.put(
        f"{API}/tutorial/progress/{lesson}", json={"completed": True}
    )
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "csrf_invalid"

    first = client.put(
        f"{API}/tutorial/progress/{lesson}", json={"completed": True}, headers=owner
    )
    assert first.status_code == 200, first.text
    items = first.json()["items"]
    assert len(items) == 1
    assert items[0]["lesson_id"] == lesson
    assert items[0]["completed_at"].endswith("Z")

    repeated = client.put(
        f"{API}/tutorial/progress/{lesson}", json={"completed": True}, headers=owner
    )
    assert repeated.status_code == 200
    assert len(repeated.json()["items"]) == 1

    cleared = client.put(
        f"{API}/tutorial/progress/{lesson}", json={"completed": False}, headers=owner
    )
    assert cleared.status_code == 200
    assert cleared.json()["items"] == []

    saved = client.get(f"{API}/tutorial/progress").json()
    assert saved["items"] == []


def test_requirement_lessons_require_real_workspace_state(client, owner):
    project_lesson = "creating-your-first-project"
    blocked = client.put(
        f"{API}/tutorial/progress/{project_lesson}",
        json={"completed": True},
        headers=owner,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "tutorial_requirement_not_met"

    project = create_project(client, owner)
    state = client.get(f"{API}/tutorial/progress").json()
    assert state["requirements"]["project"] is True
    assert state["requirements"]["model"] is False

    allowed = client.put(
        f"{API}/tutorial/progress/{project_lesson}",
        json={"completed": True},
        headers=owner,
    )
    assert allowed.status_code == 200
    assert [item["lesson_id"] for item in allowed.json()["items"]] == [project_lesson]

    # A lesson can still be marked incomplete after its requirement is met.
    cleared = client.put(
        f"{API}/tutorial/progress/{project_lesson}",
        json={"completed": False},
        headers=owner,
    )
    assert cleared.status_code == 200
    assert cleared.json()["items"] == []

    blocked_model = client.put(
        f"{API}/tutorial/progress/creating-a-model-in-model-studio",
        json={"completed": True},
        headers=owner,
    )
    assert blocked_model.status_code == 409
    assert blocked_model.json()["error"]["code"] == "tutorial_requirement_not_met"

    model = create_model(client, owner, project["id"])
    version = create_model_version(client, owner, model["id"])
    assert version["id"]

    dataset = create_dataset(client, owner, project["id"])
    imported = upload_version(client, owner, dataset["id"], version="v0.1").json()
    requirements = client.get(f"{API}/tutorial/progress").json()["requirements"]
    assert requirements == {
        "project": True,
        "model": True,
        "model_version": True,
        "dataset": True,
        "dataset_version": True,
        "dataset_split": False,
        "google_drive": False,
    }

    split_blocked = client.put(
        f"{API}/tutorial/progress/train-validation-test-splits",
        json={"completed": True},
        headers=owner,
    )
    assert split_blocked.status_code == 409
    assert split_blocked.json()["error"]["code"] == "tutorial_requirement_not_met"

    split = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{imported['id']}/split",
        json={"seed": 7, "train_percent": 80, "validation_percent": 10, "test_percent": 10},
        headers=owner,
    )
    assert split.status_code == 200, split.text
    assert client.get(f"{API}/tutorial/progress").json()["requirements"]["dataset_split"] is True

    completed = client.put(
        f"{API}/tutorial/progress/train-validation-test-splits",
        json={"completed": True},
        headers=owner,
    )
    assert completed.status_code == 200
    assert [item["lesson_id"] for item in completed.json()["items"]] == [
        "train-validation-test-splits"
    ]


def test_planned_and_unknown_lessons_are_rejected(client, owner):
    planned = client.put(
        f"{API}/tutorial/progress/training-configurations",
        json={"completed": True},
        headers=owner,
    )
    assert planned.status_code == 409
    assert planned.json()["error"]["code"] == "tutorial_lesson_planned"

    planned_clear = client.put(
        f"{API}/tutorial/progress/latest-and-best-checkpoints",
        json={"completed": False},
        headers=owner,
    )
    assert planned_clear.status_code == 409
    assert planned_clear.json()["error"]["code"] == "tutorial_lesson_planned"

    unknown = client.put(
        f"{API}/tutorial/progress/not-a-real-lesson",
        json={"completed": True},
        headers=owner,
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "tutorial_lesson_not_found"

    invalid = client.put(
        f"{API}/tutorial/progress/understanding-the-workspace",
        json={"completed": "yes"},
        headers=owner,
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    # Tutorial progress does not add audit noise or change resource counts.
    assert client.get(f"{API}/audit").json()["total"] == 0
    assert client.get(f"{API}/tutorial/progress").json()["items"] == []


def test_compute_agent_tutorial_lessons_can_be_completed(client, owner):
    lessons = [
        "connect-your-computer-to-genesis",
        "worker-security-and-isolation",
        "remote-jobs-and-cancellation",
        "verified-agent-updates",
        "reconnecting-and-revoking-workers",
        "training-center-with-remote-workers",
    ]
    for lesson_id in lessons:
        response = client.put(
            f"{API}/tutorial/progress/{lesson_id}",
            json={"completed": True},
            headers=owner,
        )
        assert response.status_code == 200, response.text

    completed = client.get(f"{API}/tutorial/progress").json()["items"]
    assert {item["lesson_id"] for item in completed} == set(lessons)

    for lesson_id in lessons:
        cleared = client.put(
            f"{API}/tutorial/progress/{lesson_id}",
            json={"completed": False},
            headers=owner,
        )
        assert cleared.status_code == 200, cleared.text
    assert client.get(f"{API}/tutorial/progress").json()["items"] == []

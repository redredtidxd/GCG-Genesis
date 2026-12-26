"""M6 tests for experiment tracking and independent evaluation runs."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.worker.executor import WorkerExecutor
from tests.helpers import API
from tests.test_checkpoint_api import _login_second_user, _make_second_user
from tests.test_training_api import _payload, _setup_training_ready
from tests.test_worker_system import _setup_worker


def _evaluation_body(env, experiment_id, checkpoint_id, **overrides):
    body = {
        "project_id": env["project"]["id"],
        "experiment_id": experiment_id,
        "name": "Validation eval",
        "model_id": env["model"]["id"],
        "model_version_id": env["model_version"]["id"],
        "checkpoint_id": checkpoint_id,
        "dataset_version_id": env["version"]["id"],
        "pipeline_run_id": env["pipeline_run"]["id"],
        "split": "validation",
        "config": {"micro_batch_size": 2, "max_sequences": 8, "max_runtime_minutes": 5},
    }
    body.update(overrides)
    return body


def _run_trained_job(client, owner, env, experiment_id=None, **config):
    payload = _payload(env, **config)
    if experiment_id:
        payload["experiment_id"] = experiment_id
    created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["status"] == "completed", detail
    return job_id


def test_experiment_lifecycle_training_association_and_comparison(
    client, owner, session_factory
):
    env = _setup_training_ready(client, owner)

    # CSRF protection on experiment mutation.
    csrf_missing = client.post(
        f"{API}/experiments",
        json={"project_id": env["project"]["id"], "name": "No CSRF"},
    )
    assert csrf_missing.status_code == 403

    created = client.post(
        f"{API}/experiments",
        json={
            "project_id": env["project"]["id"],
            "name": "Baseline CPU runs",
            "description": "Compare seeded CPU training runs.",
        },
        headers=owner,
    )
    assert created.status_code == 201, created.text
    experiment = created.json()
    experiment_id = experiment["id"]
    assert experiment["status"] == "active"
    assert experiment["training_run_count"] == 0
    assert experiment["project_name"] == env["project"]["name"]

    # Unknown fields and duplicate names are rejected.
    unknown = client.post(
        f"{API}/experiments",
        json={
            "project_id": env["project"]["id"],
            "name": "Bad",
            "extra_field": True,
        },
        headers=owner,
    )
    assert unknown.status_code == 422
    duplicate = client.post(
        f"{API}/experiments",
        json={"project_id": env["project"]["id"], "name": "Baseline CPU runs"},
        headers=owner,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "experiment_name_exists"

    # Training job created with experiment_id attaches directly and completes.
    run_one = _run_trained_job(
        client,
        owner,
        env,
        experiment_id=experiment_id,
        max_steps=2,
        checkpoint_interval_steps=1,
    )
    detail = client.get(f"{API}/experiments/{experiment_id}", headers=owner)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert data["training_run_count"] == 1
    assert data["checkpoint_count"] >= 2
    assert len(data["training_jobs"]) == 1
    assert data["training_jobs"][0]["id"] == run_one
    assert data["training_jobs"][0]["experiment_id"] == experiment_id
    row = next(item for item in data["comparisons"] if item["training_job_id"] == run_one)
    assert row["train_loss"] is not None and row["train_loss"] == row["train_loss"]
    assert row["max_steps"] == 2 and row["current_step"] == 2
    assert row["checkpoint_count"] >= 2 and row["latest_checkpoint_id"]

    # A second independent run is attached explicitly.
    run_two = _run_trained_job(
        client,
        owner,
        env,
        max_steps=3,
        checkpoint_interval_steps=1,
    )
    attached = client.post(
        f"{API}/experiments/{experiment_id}/runs",
        json={"training_job_id": run_two},
        headers=owner,
    )
    assert attached.status_code == 200, attached.text
    assert attached.json()["training_run_count"] == 2
    assert {item["id"] for item in attached.json()["training_jobs"]} == {run_one, run_two}
    attached_again = client.post(
        f"{API}/experiments/{experiment_id}/runs",
        json={"training_job_id": run_two},
        headers=owner,
    )
    assert attached_again.status_code == 200

    comparison = client.get(f"{API}/experiments/{experiment_id}/compare", headers=owner)
    assert comparison.status_code == 200, comparison.text
    compare_data = comparison.json()
    assert len(compare_data["training_runs"]) == 2
    steps = {item["training_job_id"]: item["current_step"] for item in compare_data["training_runs"]}
    assert steps == {run_one: 2, run_two: 3}
    assert {"train_loss", "validation_loss", "tokens_processed"} <= set(compare_data["metric_keys"])
    assert compare_data["evaluations"] == []

    # Archive blocks new runs, update restores, and listing filters by project.
    archived = client.patch(
        f"{API}/experiments/{experiment_id}",
        json={"status": "archived"},
        headers=owner,
    )
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    blocked = client.post(
        f"{API}/training/jobs",
        json={
            **_payload(env, max_steps=4),
            "experiment_id": experiment_id,
        },
        headers=owner,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "experiment_archived"
    restored = client.patch(
        f"{API}/experiments/{experiment_id}",
        json={"status": "active", "description": "Updated description"},
        headers=owner,
    )
    assert restored.status_code == 200 and restored.json()["status"] == "active"
    listed = client.get(
        f"{API}/experiments",
        params={"project_id": env["project"]["id"]},
        headers=owner,
    )
    assert listed.status_code == 200 and listed.json()["total"] == 1
    assert client.get(f"{API}/experiments", params={"project_id": "missing"}, headers=owner).json()["total"] == 0

    # Owner isolation.
    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert other_client.get(f"{API}/experiments", headers=other_headers).json()["total"] == 0
    assert other_client.get(f"{API}/experiments/{experiment_id}", headers=other_headers).status_code == 404
    assert other_client.get(
        f"{API}/experiments/{experiment_id}/compare", headers=other_headers
    ).status_code == 404
    assert other_client.post(
        f"{API}/experiments/{experiment_id}/runs",
        json={"training_job_id": run_one},
        headers=other_headers,
    ).status_code == 404
    assert other_client.patch(
        f"{API}/experiments/{experiment_id}",
        json={"name": "Hijacked"},
        headers=other_headers,
    ).status_code == 404
    assert other_client.delete(
        f"{API}/experiments/{experiment_id}", params={"confirm": "true"}, headers=other_headers
    ).status_code == 404

    # Delete requires explicit confirmation and keeps the runs.
    no_confirm = client.delete(f"{API}/experiments/{experiment_id}", headers=owner)
    assert no_confirm.status_code == 400
    assert no_confirm.json()["error"]["code"] == "confirmation_required"
    deleted = client.delete(
        f"{API}/experiments/{experiment_id}", params={"confirm": "true"}, headers=owner
    )
    assert deleted.status_code == 204
    assert client.get(f"{API}/experiments/{experiment_id}", headers=owner).status_code == 404
    kept = client.get(f"{API}/training/jobs/{run_one}", headers=owner).json()
    assert kept["status"] == "completed" and kept["experiment_id"] is None


def test_evaluation_real_execution_worker_path_comparison_and_cancel(
    client, owner, session_factory, monkeypatch
):
    env = _setup_training_ready(client, owner)
    settings = get_settings()

    experiment = client.post(
        f"{API}/experiments",
        json={"project_id": env["project"]["id"], "name": "Evaluation campaign"},
        headers=owner,
    ).json()
    experiment_id = experiment["id"]
    job_id = _run_trained_job(
        client,
        owner,
        env,
        experiment_id=experiment_id,
        max_steps=2,
        checkpoint_interval_steps=1,
    )
    checkpoints = client.get(
        f"{API}/training/checkpoints",
        params={"training_job_id": job_id},
        headers=owner,
    ).json()
    full_cp = max(
        (item for item in checkpoints["items"] if item["checkpoint_type"] == "full"),
        key=lambda item: item["step"],
    )
    assert full_cp["verification_status"] == "verified"

    # Invalid evaluation request fields / CSRF.
    assert client.post(
        f"{API}/evaluations", json=_evaluation_body(env, experiment_id, full_cp["id"])
    ).status_code == 403
    invalid = client.post(
        f"{API}/evaluations",
        json={**_evaluation_body(env, experiment_id, full_cp["id"]), "extra": 1},
        headers=owner,
    )
    assert invalid.status_code == 422
    bad_split = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, full_cp["id"], split="unknown"),
        headers=owner,
    )
    assert bad_split.status_code == 422
    missing_cp = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, "missing-checkpoint"),
        headers=owner,
    )
    assert missing_cp.status_code == 404

    # Inline evaluation execution (default) runs real forward passes and stores measured metrics.
    created = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, full_cp["id"]),
        headers=owner,
    )
    assert created.status_code == 202, created.text
    queued = created.json()
    assert queued["status"] == "queued" and queued["split"] == "validation"
    assert queued["checkpoint_id"] == full_cp["id"]
    run_one = queued["id"]
    done = client.get(f"{API}/evaluations/{run_one}", headers=owner)
    assert done.status_code == 200, done.text
    result = done.json()
    assert result["status"] == "completed", result
    metrics = result["metrics"]
    assert metrics is not None
    assert metrics["loss"] > 0 and metrics["loss"] == metrics["loss"]
    assert metrics["perplexity"] is not None and metrics["perplexity"] > 0
    assert metrics["sequences_evaluated"] >= 1
    assert metrics["tokens_evaluated"] > 0
    assert metrics["target_tokens"] > 0
    assert metrics["split"] == "validation"
    assert metrics["sequences_per_second"] > 0
    assert result["result_metadata"]["checkpoint_used"] is True
    assert result["result_metadata"]["checkpoint_snapshot"]["checkpoint_id"] == full_cp["id"]
    assert result["result_metadata"]["stop_reason"] in (
        "max_sequences_reached",
        "split_exhausted",
        "evaluation_complete",
    )
    assert result["finished_at"] is not None
    eval_job = client.get(f"{API}/jobs/{result['job_id']}", headers=owner)
    assert eval_job.status_code == 200 and eval_job.json()["state"] == "completed"

    # Evaluation events are persisted with stable cursor pagination.
    events = client.get(
        f"{API}/evaluations/{run_one}/events",
        params={"after_id": 0, "limit": 100},
        headers=owner,
    )
    assert events.status_code == 200, events.text
    event_types = [item["event_type"] for item in events.json()["items"]]
    assert "job.queued" in event_types
    assert "evaluation.started" in event_types
    assert "evaluation.completed" in event_types
    ids = [item["id"] for item in events.json()["items"]]
    assert ids == sorted(ids) and len(ids) == len(set(ids))
    page = client.get(
        f"{API}/evaluations/{run_one}/events",
        params={"after_id": ids[0], "limit": 1},
        headers=owner,
    ).json()
    assert len(page["items"]) <= 1
    if page["items"]:
        assert page["items"][0]["id"] > ids[0]

    # Evaluation on an uncheckpointed base model (weights from initial seed) also works
    # and can be compared against the checkpoint evaluation.
    settings_eval_inline = settings.evaluation_inline_execution
    monkeypatch.setattr(settings, "evaluation_inline_execution", False)
    base = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(
            env,
            experiment_id,
            None,
            name="Base model eval",
            split="test",
        ),
        headers=owner,
    )
    assert base.status_code == 202, base.text
    run_two = base.json()["id"]
    assert base.json()["status"] == "queued"

    # Worker path: register a real worker and let WorkerExecutor claim/execute the evaluation.
    worker = _setup_worker(client, owner, name="eval-worker")
    executor = WorkerExecutor(
        worker_id=worker["id"],
        owner_id=None,
        session_factory=session_factory,
        supervised=False,
    )
    # Owner id is needed for owner-scoped evaluation claiming.
    with session_factory() as db:
        from app.models.experiment import Experiment as ExperimentRow

        exp_row = db.get(ExperimentRow, experiment_id)
        executor.owner_id = exp_row.owner_id
    outcome = executor.run_once()
    assert outcome in ("completed", run_two) or outcome is not None
    worker_eval = client.get(f"{API}/evaluations/{run_two}", headers=owner).json()
    assert worker_eval["status"] == "completed", worker_eval
    assert worker_eval["metrics"]["loss"] > 0
    assert worker_eval["metrics"]["split"] == "test"
    assert worker_eval["lease_owner"] is None

    # Comparisons and filters.
    listing = client.get(
        f"{API}/evaluations",
        params={"experiment_id": experiment_id},
        headers=owner,
    )
    assert listing.status_code == 200 and listing.json()["total"] == 2
    compared = client.get(
        f"{API}/evaluations/compare",
        params={"experiment_id": experiment_id},
        headers=owner,
    )
    assert compared.status_code == 200, compared.text
    cmp = compared.json()
    assert len(cmp["items"]) == 2
    assert {"loss", "perplexity", "sequences_evaluated"} <= set(cmp["metric_keys"])
    detail = client.get(f"{API}/experiments/{experiment_id}", headers=owner).json()
    assert detail["evaluation_run_count"] == 2
    assert len(detail["evaluations"]) == 2
    exp_compare = client.get(
        f"{API}/experiments/{experiment_id}/compare", headers=owner
    ).json()
    assert len(exp_compare["evaluations"]) == 2

    # Cancel a queued evaluation (inline disabled) and reject cancelling a finished run.
    cancel_queued = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, full_cp["id"], name="Cancel me"),
        headers=owner,
    )
    assert cancel_queued.status_code == 202
    cancel_id = cancel_queued.json()["id"]
    cancelled = client.post(f"{API}/evaluations/{cancel_id}/cancel", headers=owner)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["can_cancel"] is False
    again = client.post(f"{API}/evaluations/{cancel_id}/cancel", headers=owner)
    assert again.status_code == 409
    finished_cancel = client.post(f"{API}/evaluations/{run_one}/cancel", headers=owner)
    assert finished_cancel.status_code == 409
    # Cancelled run cannot be claimed by a worker.
    assert executor.run_once() is None

    # Owner isolation and archived-experiment guard.
    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert other_client.get(f"{API}/evaluations", headers=other_headers).json()["total"] == 0
    assert other_client.get(f"{API}/evaluations/{run_one}", headers=other_headers).status_code == 404
    assert other_client.post(
        f"{API}/evaluations/{run_one}/cancel", headers=other_headers
    ).status_code == 404
    assert other_client.get(
        f"{API}/evaluations/{run_one}/events", headers=other_headers
    ).status_code == 404
    assert other_client.get(
        f"{API}/evaluations/compare", params={"experiment_id": experiment_id}, headers=other_headers
    ).status_code == 404
    foreign_create = other_client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, full_cp["id"]),
        headers=other_headers,
    )
    assert foreign_create.status_code == 404

    monkeypatch.setattr(settings, "evaluation_inline_execution", settings_eval_inline)
    client.patch(
        f"{API}/experiments/{experiment_id}",
        json={"status": "archived"},
        headers=owner,
    )
    archived_eval = client.post(
        f"{API}/evaluations",
        json=_evaluation_body(env, experiment_id, full_cp["id"]),
        headers=owner,
    )
    assert archived_eval.status_code == 409
    assert archived_eval.json()["error"]["code"] == "experiment_archived"

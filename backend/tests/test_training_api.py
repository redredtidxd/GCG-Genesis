"""M4 Training Center API and worker tests: validation, lifecycle, leases, security."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.engine.training.errors import TrainingCancelled
from app.models.job import Job
from app.models.training import TrainingJob, TrainingMetric
from app.models.user import User
from app.worker.training_worker import (
    claim_job,
    process_claimed_job,
    run_worker_once,
)
from tests.conftest import OTHER_PASSWORD
from tests.helpers import (
    API,
    create_dataset,
    create_model,
    create_model_version,
    create_project,
    make_model_config,
    upload_version,
)


def _lines(count=20):
    return [
        f"doc {index} alpha beta gamma delta epsilon zeta"
        for index in range(count)
    ]


def _train_tokenizer(client, owner, project, version, *, identifier, vocab_size=360):
    response = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": f"Tokenizer {identifier}",
            "identifier": identifier,
            "version": "v0.1",
            "algorithm": "bpe",
            "vocab_size": vocab_size,
            "special_tokens": ["<unk>", "<pad>", "<bos>", "<eos>"],
            "normalizer": "none",
            "pre_tokenizer": "byte_level",
            "decoder": "byte_level",
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert response.status_code == 202, response.text
    detail = client.get(f"{API}/tokenizers/{response.json()['id']}", headers=owner)
    assert detail.status_code == 200, detail.text
    tokenizer = detail.json()
    assert tokenizer["status"] == "ready"
    return tokenizer


def _setup_training_ready(
    client,
    owner,
    *,
    identifier="train-project",
    dataset_identifier="train-corpus",
    sequence_length=32,
    model_series="U",
):
    project = create_project(
        client, owner, name=f"Training Project {identifier}", identifier=identifier
    )
    dataset = create_dataset(
        client,
        owner,
        project["id"],
        name=f"Training Corpus {dataset_identifier}",
        identifier=dataset_identifier,
    )
    upload = upload_version(
        client,
        owner,
        dataset["id"],
        filename="corpus.txt",
        content="\n".join(_lines()) + "\n",
        version="v0.1",
    )
    assert upload.status_code == 201, upload.text
    version = upload.json()
    tokenizer = _train_tokenizer(
        client, owner, project, version, identifier=f"{identifier}-bpe"
    )
    actual_vocab = int(tokenizer["actual_vocab_size"] or tokenizer["vocab_size"])
    assert actual_vocab >= 12

    model = create_model(
        client,
        owner,
        project["id"],
        name=f"Training Model {identifier}",
        identifier=f"{identifier}-model",
        series=model_series,
    )
    model_config = make_model_config(
        hidden_size=16,
        num_layers=1,
        attention_heads=2,
        num_kv_heads=None,
        feed_forward_size=32,
        context_length=64,
        vocab_size=actual_vocab,
        tokenizer={"kind": "bpe", "vocab_size": actual_vocab},
    )
    model_version = create_model_version(
        client, owner, model["id"], version="v0.1", config=model_config
    )

    pipeline_response = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs",
        json={
            "tokenizer_id": tokenizer["id"],
            "config": {
                "batch_size": 2,
                "seed": 42,
                "train_percent": 70,
                "validation_percent": 20,
                "test_percent": 10,
                "duplicate_policy": "exclude",
                "shuffle": True,
                "shuffle_seed": 42,
                "sequence_length": sequence_length,
                "truncation": "truncate_end",
                "padding": "max_length",
                "packing": False,
                "document_separator": "none",
                "pad_token": "<pad>",
            },
        },
        headers=owner,
    )
    assert pipeline_response.status_code == 202, pipeline_response.text
    pipeline_detail = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{pipeline_response.json()['id']}",
        headers=owner,
    )
    assert pipeline_detail.status_code == 200, pipeline_detail.text
    pipeline_run = pipeline_detail.json()
    assert pipeline_run["status"] == "completed", pipeline_run
    assert pipeline_run["artifact"] is not None
    assert pipeline_run["split_stats"]["train"]["sequences"] > 0
    assert pipeline_run["split_stats"]["validation"]["sequences"] > 0
    return {
        "project": project,
        "dataset": dataset,
        "version": version,
        "tokenizer": tokenizer,
        "actual_vocab": actual_vocab,
        "model": model,
        "model_config": model_config,
        "model_version": model_version,
        "pipeline_run": pipeline_run,
        "sequence_length": sequence_length,
    }


def _training_config(sequence_length=32, **overrides):
    config = {
        "training_type": "pretraining",
        "optimizer": "adamw",
        "learning_rate": 0.01,
        "min_learning_rate": 0.0,
        "lr_schedule": "cosine",
        "warmup_steps": 1,
        "max_steps": 3,
        "weight_decay": 0.01,
        "gradient_clip_norm": 1.0,
        "micro_batch_size": 2,
        "gradient_accumulation_steps": 2,
        "sequence_length": sequence_length,
        "precision": "fp32",
        "seed": 42,
        "eval_interval_steps": 2,
        "checkpoint_interval_steps": 2,
        "logging_interval_steps": 1,
        "max_runtime_minutes": 10,
        "device": "cpu",
    }
    config.update(overrides)
    return config


def _payload(env, *, strategy="causal_lm", sequence_length=32, **config_overrides):
    config = _training_config(sequence_length=sequence_length, **config_overrides)
    if strategy == "sft" and "training_type" not in config_overrides:
        config["training_type"] = "supervised_fine_tuning"
    return {
        "project_id": env["project"]["id"],
        "model_id": env["model"]["id"],
        "model_version_id": env["model_version"]["id"],
        "dataset_version_id": env["version"]["id"],
        "pipeline_run_id": env["pipeline_run"]["id"],
        "tokenizer_id": env["tokenizer"]["id"],
        "strategy": strategy,
        "config": config,
    }


def _make_second_user(session_factory, email="other-training@gcg.example"):
    with session_factory() as db:
        user = User(
            id=new_id(),
            email=email,
            name="Other Training Owner",
            password_hash=hash_password(OTHER_PASSWORD),
            role="owner",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(user)
        db.commit()
        return user.id


def _login_second_user(client, email="other-training@gcg.example"):
    other = TestClient(client.app)
    response = other.post(
        f"{API}/auth/login", json={"email": email, "password": OTHER_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return other, {"X-CSRF-Token": response.json()["csrf_token"]}


# ---------------------------------------------------------------------------
# Real CPU end-to-end training through the API and inline worker
# ---------------------------------------------------------------------------


def test_training_job_real_cpu_e2e_metrics_history_and_no_artifact_mutation(
    client, owner, session_factory
):
    env = _setup_training_ready(client, owner)
    settings = get_settings()
    store = ArtifactStore(settings.artifact_root)
    artifact = env["pipeline_run"]["artifact"]
    artifact_key = store.storage_key(artifact["sha256"])
    artifact_path = store.path_for(artifact_key)
    original_bytes = artifact_path.read_bytes()
    original_model_detail = client.get(
        f"{API}/models/{env['model']['id']}", headers=owner
    ).json()
    resources_before = client.get(f"{API}/resources", headers=owner).json()

    capabilities = client.get(f"{API}/training/capabilities", headers=owner)
    assert capabilities.status_code == 200, capabilities.text
    capability_data = capabilities.json()
    assert {item["key"] for item in capability_data["strategies"]} == {"causal_lm", "sft"}
    assert capability_data["optimizers"][0]["key"] == "adamw"
    assert {item["key"] for item in capability_data["schedulers"]} == {
        "cosine",
        "linear",
        "constant",
    }
    fp16 = next(item for item in capability_data["precisions"] if item["key"] == "fp16")
    assert fp16["requires_cuda"] is True
    assert capability_data["checkpoint_contract_version"] == "genesis.training_state.v1"
    assert any(device["device"] == "cpu" for device in capability_data["hardware"]["devices"])
    assert capability_data["hardware"]["torch_installed"] is True

    payload = _payload(env)
    created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert created.status_code == 202, created.text
    queued = created.json()
    job_id = queued["id"]
    assert queued["status"] == "queued"
    assert queued["dispatch_requested"] is False
    assert queued["can_start"] is True
    assert queued["can_cancel"] is True
    assert queued["assigned_device"] is None
    assert queued["device_used"] is None
    assert queued["precision_used"] is None
    assert queued["current_step"] == 0
    assert queued["progress_percent"] == 0.0
    assert queued["requested_device"] == "cpu"
    assert queued["sequence_length"] == 32
    assert queued["dataset_version"] == env["version"]["version"]
    assert queued["tokenizer_algorithm"] == "bpe"
    assert queued["model_configuration"]["hidden_size"] == 16

    empty_metrics = client.get(f"{API}/training/jobs/{job_id}/metrics", headers=owner)
    assert empty_metrics.status_code == 200
    assert empty_metrics.json()["items"] == []
    assert empty_metrics.json()["total"] == 0

    duplicate = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["error"]["code"] == "training_job_exists"

    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    assert started.json()["status"] == "queued"
    assert started.json()["dispatch_requested"] is True
    assert started.json()["can_start"] is False

    detail_response = client.get(f"{API}/training/jobs/{job_id}", headers=owner)
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["status"] == "completed", detail
    assert detail["current_step"] == 3
    assert detail["current_epoch"] >= 1
    assert detail["progress_percent"] == 100.0
    assert detail["tokens_processed"] > 0
    assert detail["train_loss"] is not None and detail["train_loss"] == detail["train_loss"]
    assert detail["validation_loss"] is not None
    assert detail["validation_loss"] == detail["validation_loss"]
    assert detail["throughput_tokens_per_second"] is not None
    assert detail["throughput_tokens_per_second"] > 0
    assert detail["requested_device"] == "cpu"
    assert detail["assigned_device"] == "cpu"
    assert detail["device_used"] == "cpu"
    assert detail["precision"] == "fp32"
    assert detail["precision_used"] == "fp32"
    assert detail["cpu_fallback_used"] is False
    assert detail["fallback_reason"] is None
    assert detail["error_code"] is None and detail["error_message"] is None
    assert detail["can_cancel"] is False and detail["can_start"] is False
    assert detail["started_at"] is not None and detail["finished_at"] is not None
    assert detail["attempt_count"] == 1
    assert detail["lease_owner"] is None and detail["lease_expires_at"] is None
    assert detail["dataset_summary"]["splits"]["train"]["sequences"] > 0
    assert detail["dataset_summary"]["artifact_sha256"] == artifact["sha256"]
    result_meta = detail["result_metadata"]
    assert result_meta["steps"] == 3
    assert result_meta["stop_reason"] == "max_steps"
    assert result_meta["model"]["actual_param_count"] > 0
    provenance = result_meta["model"]["initialization_provenance"]
    assert provenance["seed"] == 42
    assert provenance["device"] == "cpu"
    assert provenance["weights_persisted"] is False
    assert result_meta["precision"]["weights_dtype"] == "float32"
    assert result_meta["metric_count"] >= 4
    reproducibility = detail["reproducibility"]
    assert reproducibility["config_hash"] == detail["config_hash"]
    assert reproducibility["seed"] == 42
    assert reproducibility["dataset_artifact_sha256"] == artifact["sha256"]
    assert reproducibility["device_used"] == "cpu"
    assert reproducibility["durable_checkpoint"] is True
    assert reproducibility["resumed"] is False
    assert reproducibility["checkpoint_format_version"] == "genesis.checkpoint.v1"
    assert reproducibility["torch_version"]

    checkpoints_response = client.get(
        f"{API}/training/checkpoints?training_job_id={job_id}", headers=owner
    )
    assert checkpoints_response.status_code == 200, checkpoints_response.text
    checkpoints = checkpoints_response.json()
    assert checkpoints["total"] == 2
    cp_by_step = {item["step"]: item for item in checkpoints["items"]}
    assert cp_by_step[2]["trigger"] == "best"
    assert cp_by_step[2]["is_best"] is True
    assert cp_by_step[2]["is_latest"] is False
    assert cp_by_step[3]["trigger"] == "final"
    assert cp_by_step[3]["is_latest"] is True
    assert cp_by_step[3]["can_resume"] is False
    assert cp_by_step[2]["can_resume"] is True
    assert all(item["verification_status"] == "verified" for item in checkpoints["items"])
    assert all(item["checkpoint_type"] == "full" for item in checkpoints["items"])
    assert all(item["size_bytes"] > 0 and item["resumable"] is True for item in checkpoints["items"])
    storage = client.get(f"{API}/training/checkpoints/storage", headers=owner).json()
    assert storage["checkpoint_count"] == 2
    assert storage["resumable_count"] == 2
    assert storage["used_bytes"] == sum(item["size_bytes"] for item in checkpoints["items"])
    assert storage["limit_bytes"] > 0

    metrics_response = client.get(f"{API}/training/jobs/{job_id}/metrics", headers=owner)
    assert metrics_response.status_code == 200, metrics_response.text
    metrics = metrics_response.json()
    train_items = [item for item in metrics["items"] if item["kind"] == "train"]
    validation_items = [item for item in metrics["items"] if item["kind"] == "validation"]
    assert [item["step"] for item in train_items] == [1, 2, 3]
    assert [item["step"] for item in validation_items] == [2, 3]
    assert metrics["total"] == 5
    assert metrics["current_step"] == 3
    assert metrics["train_loss"] == pytest.approx(train_items[-1]["loss"])
    assert metrics["validation_loss"] == pytest.approx(validation_items[-1]["loss"])
    assert train_items[0]["learning_rate"] > 0
    for item in train_items:
        # Cosine decay reaches min_learning_rate (default 0.0) at max_steps.
        assert item["learning_rate"] >= 0
        assert item["grad_norm"] is not None and item["grad_norm"] >= 0
        assert item["tokens_processed"] > 0
        assert item["tokens_per_second"] > 0
        assert item["epoch"] >= 1
    for item in validation_items:
        assert item["loss"] == item["loss"]
        assert item["tokens_processed"] > 0

    config_response = client.get(f"{API}/training/jobs/{job_id}/config", headers=owner)
    assert config_response.status_code == 200
    config_data = config_response.json()
    assert config_data["training_config"]["max_steps"] == 3
    assert config_data["model_configuration"] == env["model_config"]
    assert config_data["model_snapshot"]["series"] == "U"
    assert config_data["model_snapshot"]["trainable"] is True
    assert config_data["dataset_snapshot"]["artifact"]["sha256"] == artifact["sha256"]
    assert config_data["dataset_snapshot"]["pipeline_run"]["pipeline_run_id"] == env["pipeline_run"]["id"]
    assert config_data["strategy_snapshot"]["key"] == "causal_lm"
    assert config_data["strategy_snapshot"]["label_policy"]["ignore_index"] == -100
    assert config_data["reproducibility"]["dataset_artifact_sha256"] == artifact["sha256"]

    errors = client.get(f"{API}/training/jobs/{job_id}/errors", headers=owner)
    assert errors.status_code == 200
    assert errors.json()["status"] == "completed"
    assert errors.json()["error_code"] is None
    assert errors.json()["finished_at"] is not None

    # Mirrored platform job and audit trail.
    jobs = client.get(f"{API}/jobs?kind=training.run", headers=owner).json()
    assert jobs["total"] == 1
    assert jobs["items"][0]["state"] == "completed"
    assert jobs["items"][0]["result"]["steps"] == 3
    assert jobs["items"][0]["result"]["config_hash"] == detail["config_hash"]
    audit = client.get(f"{API}/audit?resource_type=training_job", headers=owner).json()
    actions = [item["action"] for item in audit["items"]]
    assert "training.queued" in actions
    assert "training.dispatched" in actions
    assert "training.completed" in actions

    # M5 persists durable checkpoints without modifying source artifacts or model definitions.
    assert artifact_path.read_bytes() == original_bytes
    assert client.get(f"{API}/models/{env['model']['id']}", headers=owner).json() == original_model_detail
    resources_after = client.get(f"{API}/resources", headers=owner).json()
    assert resources_after["storage"]["used_bytes"] == (
        resources_before["storage"]["used_bytes"] + storage["used_bytes"]
    )
    assert resources_after["storage"]["artifacts"] == resources_before["storage"]["artifacts"] + 2

    # Same configuration and seed completes again with matching reproducible loss.
    second = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert second.status_code == 202, second.text
    second_id = second.json()["id"]
    assert second_id != job_id
    assert client.post(f"{API}/training/jobs/{second_id}/start", headers=owner).status_code == 202
    second_detail = client.get(f"{API}/training/jobs/{second_id}", headers=owner).json()
    assert second_detail["status"] == "completed"
    assert second_detail["current_step"] == 3
    assert second_detail["train_loss"] == pytest.approx(detail["train_loss"], rel=1e-6, abs=1e-7)
    assert second_detail["validation_loss"] == pytest.approx(
        detail["validation_loss"], rel=1e-6, abs=1e-7
    )
    assert second_detail["tokens_processed"] == detail["tokens_processed"]


# ---------------------------------------------------------------------------
# Validation, references, ownership isolation, CSRF
# ---------------------------------------------------------------------------


def test_training_validation_references_security_and_owner_isolation(
    client, owner, session_factory
):
    env = _setup_training_ready(client, owner)
    valid_payload = _payload(env)
    jobs_path = f"{API}/training/jobs"

    schema_invalid_configs = [
        {"micro_batch_size": 0},
        {"gradient_accumulation_steps": 0},
        {"sequence_length": 1},
        {"learning_rate": 0},
        {"warmup_steps": 10, "max_steps": 3},
        {"max_epochs": 0},
        {"device": "gpu"},
        {"precision": "int8"},
        {"unexpected_field": True},
    ]
    for override in schema_invalid_configs:
        response = client.post(
            jobs_path,
            json={**valid_payload, "config": {**valid_payload["config"], **override}},
            headers=owner,
        )
        assert response.status_code == 422, (override, response.text)
        assert response.json()["error"]["code"] == "validation_error"

    for bad_payload in (
        {**valid_payload, "dataset_path": "/etc/passwd"},
        {**valid_payload, "strategy": "rlhf"},
        {**valid_payload, "project_id": ""},
    ):
        response = client.post(jobs_path, json=bad_payload, headers=owner)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "validation_error"

    engine_invalid = [
        ({"sequence_length": 16}, None, "training_sequence_length_mismatch"),
        ({"training_type": "pretraining"}, "sft", "training_config_invalid"),
        (
            {"training_type": "supervised_fine_tuning"},
            "causal_lm",
            "training_config_invalid",
        ),
        ({"device": "cpu", "precision": "fp16"}, None, "training_precision_unsupported"),
    ]
    for override, strategy, expected_code in engine_invalid:
        config = {**valid_payload["config"], **override}
        case_payload = {**valid_payload, "config": config}
        if strategy is not None:
            case_payload["strategy"] = strategy
        response = client.post(jobs_path, json=case_payload, headers=owner)
        assert response.status_code == 422, (override, response.text)
        assert response.json()["error"]["code"] == expected_code

    # Tokenizer must match the pipeline artifact tokenizer.
    other_tokenizer = _train_tokenizer(
        client,
        owner,
        env["project"],
        env["version"],
        identifier="train-project-other-bpe",
        vocab_size=300,
    )
    mismatch = client.post(
        jobs_path,
        json={**valid_payload, "tokenizer_id": other_tokenizer["id"]},
        headers=owner,
    )
    assert mismatch.status_code == 422, mismatch.text
    assert mismatch.json()["error"]["code"] == "training_tokenizer_incompatible"

    # Model tokenizer declaration must match the real tokenizer vocabulary.
    bad_vocab_config = make_model_config(
        hidden_size=16,
        num_layers=1,
        attention_heads=2,
        num_kv_heads=None,
        feed_forward_size=32,
        context_length=64,
        vocab_size=env["actual_vocab"],
        tokenizer={"kind": "bpe", "vocab_size": env["actual_vocab"] - 2},
    )
    bad_version = create_model_version(
        client, owner, env["model"]["id"], version="v0.2", config=bad_vocab_config
    )
    vocab_mismatch = client.post(
        jobs_path,
        json={**valid_payload, "model_version_id": bad_version["id"]},
        headers=owner,
    )
    assert vocab_mismatch.status_code == 422, vocab_mismatch.text
    assert vocab_mismatch.json()["error"]["code"] == "training_tokenizer_incompatible"

    # Dataset version must match the pipeline run.
    second_version_response = upload_version(
        client,
        owner,
        env["dataset"]["id"],
        filename="corpus-v2.txt",
        content="\n".join(_lines(10)) + "\n",
        version="v0.2",
    )
    assert second_version_response.status_code == 201, second_version_response.text
    pipeline_mismatch = client.post(
        jobs_path,
        json={**valid_payload, "dataset_version_id": second_version_response.json()["id"]},
        headers=owner,
    )
    assert pipeline_mismatch.status_code == 422, pipeline_mismatch.text
    assert pipeline_mismatch.json()["error"]["code"] == "training_pipeline_mismatch"

    # Project mismatch across references.
    other_project = create_project(
        client, owner, name="Other Training Project", identifier="train-project-two"
    )
    other_model = create_model(
        client, owner, other_project["id"], name="Other Model", identifier="other-model"
    )
    project_mismatch = client.post(
        jobs_path,
        json={**valid_payload, "model_id": other_model["id"]},
        headers=owner,
    )
    assert project_mismatch.status_code == 422, project_mismatch.text
    assert project_mismatch.json()["error"]["code"] == "training_project_mismatch"

    # Archived model/dataset reject queueing.
    archived_model = client.patch(
        f"{API}/models/{env['model']['id']}", json={"status": "archived"}, headers=owner
    )
    assert archived_model.status_code == 200, archived_model.text
    blocked_model = client.post(jobs_path, json=valid_payload, headers=owner)
    assert blocked_model.status_code == 409
    assert blocked_model.json()["error"]["code"] == "model_archived"
    assert (
        client.patch(
            f"{API}/models/{env['model']['id']}", json={"status": "active"}, headers=owner
        ).status_code
        == 200
    )
    archived_dataset = client.patch(
        f"{API}/datasets/{env['dataset']['id']}",
        json={"status": "archived"},
        headers=owner,
    )
    assert archived_dataset.status_code == 200, archived_dataset.text
    blocked_dataset = client.post(jobs_path, json=valid_payload, headers=owner)
    assert blocked_dataset.status_code == 409
    assert blocked_dataset.json()["error"]["code"] == "dataset_archived"
    assert (
        client.patch(
            f"{API}/datasets/{env['dataset']['id']}",
            json={"status": "active"},
            headers=owner,
        ).status_code
        == 200
    )

    for field_name, expected_code in (
        ("model_id", "model_not_found"),
        ("model_version_id", "model_version_not_found"),
        ("dataset_version_id", "dataset_version_not_found"),
        ("pipeline_run_id", "pipeline_run_not_found"),
        ("tokenizer_id", "tokenizer_not_found"),
    ):
        response = client.post(
            jobs_path, json={**valid_payload, field_name: "missing-id"}, headers=owner
        )
        assert response.status_code == 404, (field_name, response.text)
        assert response.json()["error"]["code"] == expected_code

    # Queue a real job for security checks.
    created = client.post(jobs_path, json=valid_payload, headers=owner)
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]

    anonymous = TestClient(client.app)
    assert anonymous.get(jobs_path).status_code == 401
    assert anonymous.get(f"{API}/training/capabilities").status_code == 401
    assert anonymous.get(f"{jobs_path}/{job_id}").status_code == 401
    assert anonymous.post(f"{jobs_path}/{job_id}/start").status_code == 401

    no_csrf = client.post(jobs_path, json=valid_payload)
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "csrf_invalid"
    assert client.post(f"{jobs_path}/{job_id}/start").status_code == 403
    assert client.post(f"{jobs_path}/{job_id}/cancel").status_code == 403

    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    other_list = other_client.get(jobs_path, headers=other_headers)
    assert other_list.status_code == 200
    assert other_list.json()["total"] == 0 and other_list.json()["items"] == []
    assert other_client.get(f"{jobs_path}/{job_id}", headers=other_headers).status_code == 404
    assert (
        other_client.get(f"{jobs_path}/{job_id}/config", headers=other_headers).status_code
        == 404
    )
    assert (
        other_client.get(f"{jobs_path}/{job_id}/metrics", headers=other_headers).status_code
        == 404
    )
    assert (
        other_client.get(f"{jobs_path}/{job_id}/errors", headers=other_headers).status_code
        == 404
    )
    assert (
        other_client.post(f"{jobs_path}/{job_id}/start", headers=other_headers).status_code
        == 404
    )
    assert (
        other_client.post(f"{jobs_path}/{job_id}/cancel", headers=other_headers).status_code
        == 404
    )
    other_create = other_client.post(jobs_path, json=valid_payload, headers=other_headers)
    assert other_create.status_code == 404
    assert other_create.json()["error"]["code"] == "project_not_found"

    # Owner still sees the job queued and untouched.
    owner_detail = client.get(f"{jobs_path}/{job_id}", headers=owner).json()
    assert owner_detail["status"] == "queued"
    assert owner_detail["dispatch_requested"] is False


# ---------------------------------------------------------------------------
# Worker lifecycle: claims, cancellation, stale leases, failures, fallback
# ---------------------------------------------------------------------------


def test_training_worker_claims_cancel_stale_failure_and_visible_fallback(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(client, owner, identifier="worker-project", dataset_identifier="worker-corpus")
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    jobs_path = f"{API}/training/jobs"

    def create_job(payload, expected_status=202):
        response = client.post(jobs_path, json=payload, headers=owner)
        assert response.status_code == expected_status, response.text
        job_id = response.json()["id"]
        started = client.post(f"{jobs_path}/{job_id}/start", headers=owner)
        assert started.status_code == 202, started.text
        return job_id

    # 1. Explicit start, atomic claim, queued cancellation, and no double claim.
    job1 = create_job(_payload(env))
    again = client.post(f"{jobs_path}/{job1}/start", headers=owner)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "training_already_dispatched"

    with session_factory() as db1, session_factory() as db2:
        claimed = claim_job(db1, job1, worker_id="worker-a")
        assert claimed is not None
        assert claimed.status == "preparing"
        assert claimed.lease_owner == "worker-a"
        assert claim_job(db2, job1, worker_id="worker-b") is None

    preparing = client.get(f"{jobs_path}/{job1}", headers=owner).json()
    assert preparing["status"] == "preparing"
    assert preparing["can_cancel"] is True
    assert preparing["device_used"] is None  # worker has not reported execution yet

    cancel_requested = client.post(f"{jobs_path}/{job1}/cancel", headers=owner)
    assert cancel_requested.status_code == 200, cancel_requested.text
    assert cancel_requested.json()["status"] == "cancelling"
    assert cancel_requested.json()["cancel_requested"] is True

    with session_factory() as db:
        claimed_row = db.get(TrainingJob, job1)
        assert process_claimed_job(db, claimed_row, worker_id="worker-a") == "cancelled"
    cancelled = client.get(f"{jobs_path}/{job1}", headers=owner).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["current_step"] == 0
    assert cancelled["error_code"] is None
    assert cancelled["finished_at"] is not None
    assert cancelled["lease_owner"] is None
    not_cancellable = client.post(f"{jobs_path}/{job1}/cancel", headers=owner)
    assert not_cancellable.status_code == 409
    assert not_cancellable.json()["error"]["code"] == "training_not_cancellable"
    assert run_worker_once(session_factory=session_factory, worker_id="worker-noop") is None
    with session_factory() as db:
        assert db.get(Job, cancelled["job_id"]).state == "cancelled"

    # 2. Standalone worker completes a new job after the cancelled one released the context.
    job2 = create_job(_payload(env))
    assert run_worker_once(session_factory=session_factory, worker_id="worker-c", job_id=job2) == job2
    assert run_worker_once(session_factory=session_factory, worker_id="worker-c") is None
    detail2 = client.get(f"{jobs_path}/{job2}", headers=owner).json()
    assert detail2["status"] == "completed"
    assert detail2["current_step"] == 3
    assert detail2["attempt_count"] == 1
    assert detail2["device_used"] == "cpu"
    metrics2 = client.get(f"{jobs_path}/{job2}/metrics", headers=owner).json()
    assert sum(1 for item in metrics2["items"] if item["kind"] == "train") == 3
    assert sum(1 for item in metrics2["items"] if item["kind"] == "validation") == 2

    # 3. Cancellation during training is observed between safe steps; durable checkpoint state is recorded.
    class CancelOnCheckpoint:
        durable = False

        def __init__(self, factory, target_job_id):
            self.factory = factory
            self.target_job_id = target_job_id
            self.states = []

        def save(self, state, *, step, epoch, reason):
            self.states.append(state)
            with self.factory() as other_db:
                row = other_db.get(TrainingJob, self.target_job_id)
                row.cancel_requested = True
                row.status = "cancelling"
                row.cancel_requested_at = utcnow()
                row.updated_at = utcnow()
                mirror = other_db.get(Job, row.job_id)
                if mirror is not None:
                    mirror.state = "cancelling"
                other_db.commit()

    job3 = create_job(
        _payload(
            env,
            max_steps=4,
            checkpoint_interval_steps=1,
            eval_interval_steps=2,
            logging_interval_steps=1,
        )
    )
    handler = CancelOnCheckpoint(session_factory, job3)
    with session_factory() as db:
        claimed3 = claim_job(db, job3, worker_id="worker-d")
        assert claimed3 is not None
        outcome = process_claimed_job(
            db, claimed3, worker_id="worker-d", checkpoint_handler=handler
        )
        assert outcome == "cancelled"
    assert len(handler.states) == 1
    checkpoint_state = handler.states[0]
    assert checkpoint_state.step == 1
    assert checkpoint_state.contract_version == "genesis.training_state.v1"
    assert checkpoint_state.optimizer_state and checkpoint_state.model_state
    assert checkpoint_state.metadata == {
        "durable": False,
        "checkpoint_type": "full",
        "trigger": "interval",
        "safe_boundary": "optimizer_step",
    }
    cancelled3 = client.get(f"{jobs_path}/{job3}", headers=owner).json()
    assert cancelled3["status"] == "cancelled"
    assert cancelled3["current_step"] == 1
    assert cancelled3["device_used"] == "cpu"
    assert cancelled3["error_code"] is None
    metrics3 = client.get(f"{jobs_path}/{job3}/metrics", headers=owner).json()
    assert [item["kind"] for item in metrics3["items"]] == ["train"]
    assert metrics3["items"][0]["step"] == 1
    assert client.get(f"{jobs_path}/{job3}/errors", headers=owner).json()["error_code"] is None

    # 4. Stale worker lease becomes interrupted, preserving checkpoints for explicit resume, then can be cancelled.
    job4 = create_job(_payload(env))
    with session_factory() as db:
        claimed4 = claim_job(db, job4, worker_id="worker-e")
        assert claimed4 is not None
        row4 = db.get(TrainingJob, job4)
        row4.status = "running"
        row4.current_step = 1
        row4.assigned_device = "cpu"
        row4.lease_expires_at = utcnow() - timedelta(seconds=5)
        row4.heartbeat_at = utcnow() - timedelta(seconds=30)
        db.commit()
    stale = client.get(f"{jobs_path}/{job4}", headers=owner).json()
    assert stale["status"] == "interrupted"
    assert stale["error_code"] == "training_lease_expired"
    assert stale["lease_owner"] is None
    assert stale["can_cancel"] is True
    assert "checkpoint" in stale["error_message"].lower()
    assert client.get(f"{jobs_path}/{job4}/errors", headers=owner).json()["error_code"] == "training_lease_expired"
    assert run_worker_once(session_factory=session_factory, worker_id="worker-f", job_id=job4) is None
    with session_factory() as db:
        assert db.get(Job, stale["job_id"]).state == "interrupted"
    closed = client.post(f"{jobs_path}/{job4}/cancel", headers=owner)
    assert closed.status_code == 200
    assert closed.json()["status"] == "cancelled"

    # 5. Unavailable CUDA fails explicitly before model initialization; never silently falls back.
    cuda_available = bool(torch.cuda.is_available())
    unavailable_device = "cuda" if not cuda_available else "cuda:999"
    expected_code = "training_cuda_unavailable" if not cuda_available else "training_device_unavailable"
    job5 = create_job(_payload(env, device=unavailable_device, allow_cpu_fallback=False))
    assert run_worker_once(session_factory=session_factory, worker_id="worker-g", job_id=job5) == job5
    failed = client.get(f"{jobs_path}/{job5}", headers=owner).json()
    assert failed["status"] == "failed"
    assert failed["error_code"] == expected_code
    assert failed["error_message"]
    assert failed["assigned_device"] is None
    assert failed["device_used"] is None
    assert failed["precision_used"] is None
    assert failed["cpu_fallback_used"] is False
    assert failed["finished_at"] is not None
    assert client.get(f"{jobs_path}/{job5}/errors", headers=owner).json()["error_code"] == expected_code
    assert client.get(f"{jobs_path}/{job5}/metrics", headers=owner).json()["total"] == 0
    failed_meta = failed["result_metadata"]
    assert failed_meta is None
    with session_factory() as db:
        assert db.get(Job, failed["job_id"]).state == "failed"

    # 6. CPU fallback is visible and recorded only when explicitly enabled.
    if not cuda_available:
        job6 = create_job(_payload(env, device="cuda", allow_cpu_fallback=True))
        assert run_worker_once(session_factory=session_factory, worker_id="worker-h", job_id=job6) == job6
        fallback = client.get(f"{jobs_path}/{job6}", headers=owner).json()
        assert fallback["status"] == "completed"
        assert fallback["requested_device"] == "cuda"
        assert fallback["assigned_device"] == "cpu"
        assert fallback["device_used"] == "cpu"
        assert fallback["cpu_fallback_used"] is True
        assert fallback["fallback_reason"] and "CPU fallback" in fallback["fallback_reason"]
        assert fallback["reproducibility"]["cpu_fallback_used"] is True
        assert fallback["reproducibility"]["device_selection_reason"] == fallback["fallback_reason"]

    # 7. Corrupted pipeline artifact bytes fail checksum verification in the worker.
    job7 = create_job(_payload(env))
    settings = get_settings()
    store = ArtifactStore(settings.artifact_root)
    artifact = env["pipeline_run"]["artifact"]
    artifact_key = store.storage_key(artifact["sha256"])
    artifact_path = store.path_for(artifact_key)
    original_bytes = artifact_path.read_bytes()
    try:
        artifact_path.write_bytes(original_bytes + b"tampered\n")
        assert run_worker_once(session_factory=session_factory, worker_id="worker-i", job_id=job7) == job7
    finally:
        artifact_path.write_bytes(original_bytes)
    corrupt = client.get(f"{jobs_path}/{job7}", headers=owner).json()
    assert corrupt["status"] == "failed"
    assert corrupt["error_code"] == "training_dataset_artifact_corrupted"
    assert corrupt["device_used"] is None
    assert corrupt["finished_at"] is not None
    corrupt_errors = client.get(f"{jobs_path}/{job7}/errors", headers=owner).json()
    assert corrupt_errors["error_code"] == "training_dataset_artifact_corrupted"
    with session_factory() as db:
        assert db.get(Job, corrupt["job_id"]).state == "failed"
        assert db.scalar(
            select(TrainingMetric.id).where(TrainingMetric.training_job_id == job7)
        ) is None

    # 8. Deleting the dataset cascades training jobs, mirrored jobs, and artifact cleanup.
    queued_delete = client.post(jobs_path, json=_payload(env), headers=owner)
    assert queued_delete.status_code == 202, queued_delete.text
    queued_delete_id = queued_delete.json()["id"]
    assert client.delete(f"{API}/datasets/{env['dataset']['id']}", headers=owner).status_code == 204
    with session_factory() as db:
        assert db.get(TrainingJob, queued_delete_id) is None
        assert db.get(Job, queued_delete.json()["job_id"]) is None
        assert db.get(TrainingJob, job2) is None
    assert not artifact_path.exists()
    assert client.get(f"{API}/training/checkpoints", headers=owner).json()["total"] == 0

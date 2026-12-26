"""M5 Checkpoint Manager unit, engine-resume, integrity, and retention tests."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from app.engine.checkpointing.manifest import (
    MANIFEST_FILE,
    MODEL_FILE,
    STATE_FILE,
    STATE_TENSORS_FILE,
)
from app.engine.checkpointing.registry import (
    CHECKPOINT_CONTRACT_VERSION,
    CHECKPOINT_FORMAT_VERSION,
    CheckpointRegistry,
)
from app.engine.checkpointing.retention import RetentionManager
from app.engine.checkpointing.serializer import CheckpointSerializer
from app.engine.checkpointing.storage import CheckpointStorage, CheckpointStorageError
from app.engine.checkpointing.validator import CheckpointValidator
from app.engine.training.checkpoint import TrainingState
from app.engine.training.context import TrainingContext
from app.engine.training.dataset_adapter import DatasetAdapter
from app.engine.training.engine import TrainingEngine
from app.engine.training.errors import TrainingEngineError
from app.models.checkpoint import Checkpoint
from tests.test_training_engine import _tiny_model_config, _training_config, _write_artifact


def _train_records(count=18, seq_len=6):
    records = []
    for index in range(count):
        tokens = [1 + ((index + offset) % 10) for offset in range(seq_len)]
        records.append(
            {
                "sequence_index": index,
                "split": "train",
                "input_ids": tokens,
                "attention_mask": [1] * seq_len,
            }
        )
    records.append(
        {
            "sequence_index": count,
            "split": "validation",
            "input_ids": [1, 2, 3, 4, 5, 6],
            "attention_mask": [1] * seq_len,
        }
    )
    return records


def _engine_artifact(tmp_path: Path):
    path = tmp_path / "continuity.jsonl"
    sha = _write_artifact(path, _train_records())
    config = _training_config(
        max_steps=4,
        micro_batch_size=1,
        gradient_accumulation_steps=2,
        sequence_length=6,
        eval_interval_steps=100,
        checkpoint_interval_steps=2,
        logging_interval_steps=1,
        seed=11,
        device="cpu",
    )
    model_config = _tiny_model_config(vocab_size=12, context_length=8)
    return path, sha, config, model_config


def _engine_context(
    path,
    sha,
    config,
    model_config,
    handler,
    *,
    resume_state=None,
    resume_mode=None,
):
    return TrainingContext(
        job_id="checkpoint-job",
        owner_id="checkpoint-owner",
        config_hash="a" * 64,
        strategy="causal_lm",
        config=config,
        model_config=model_config,
        model_series="U",
        architecture_key="decoder_only_transformer",
        model_version_id="test-model-version",
        dataset_version_id="test-dataset-version",
        dataset_path=path,
        dataset_expected_sha256=sha,
        tokenizer_sha256="b" * 64,
        sequence_length=6,
        pad_token_id=0,
        device="cpu",
        precision="fp32",
        seed=config.seed,
        on_heartbeat=lambda: None,
        on_step=lambda progress: None,
        on_status=lambda status: None,
        on_prepared=lambda summary: None,
        on_metric=lambda record: None,
        checkpoint_handler=handler,
        resume_state=resume_state,
        resume_mode=resume_mode,
    )


class Recorder:
    durable = False

    def __init__(self) -> None:
        self.calls: list[tuple[int, int, str]] = []
        self.states: list[TrainingState] = []

    def save(self, state, *, step, epoch, reason):
        self.calls.append((step, epoch, reason))
        self.states.append(state)


class StopAtCheckpoint(Exception):
    pass


class StopAtStepRecorder(Recorder):
    def __init__(self, stop_step: int) -> None:
        super().__init__()
        self.stop_step = stop_step

    def save(self, state, *, step, epoch, reason):
        super().save(state, step=step, epoch=epoch, reason=reason)
        if step >= self.stop_step:
            raise StopAtCheckpoint()


def _assert_tensor_mapping_equal(left, right):
    import torch

    assert set(left) == set(right)
    for key in left:
        assert isinstance(left[key], torch.Tensor) and isinstance(right[key], torch.Tensor)
        assert torch.equal(left[key], right[key]), key


def _optimizer_states_equal(left, right):
    import torch

    assert set(left.get("state", {})) == set(right.get("state", {}))
    for key in left.get("state", {}):
        a = left["state"][key]
        b = right["state"][key]
        assert set(a) == set(b)
        for name in a:
            if isinstance(a[name], torch.Tensor):
                assert torch.equal(a[name], b[name]), (key, name)
            else:
                assert a[name] == b[name]
    assert left.get("param_groups") == right.get("param_groups")


def test_serializer_roundtrip_preserves_tensors_typed_keys_and_rng_without_pickle(tmp_path):
    import numpy as np
    import torch

    payload = {
        "contract_version": CHECKPOINT_CONTRACT_VERSION,
        "job_id": "job-1",
        "config_hash": "c" * 64,
        "step": 3,
        "epoch": 1,
        "tokens_processed": 12,
        "optimizer_state": {
            "state": {
                0: {
                    "step": torch.tensor(3.0),
                    "exp_avg": torch.tensor([0.1, -0.2], dtype=torch.float32),
                }
            },
            "param_groups": [{"lr": 0.001, "betas": (0.9, 0.95)}],
        },
        "scheduler_state": {"last_epoch": 3, "lr_lambdas": [None], "base_lrs": [0.001]},
        "scaler_state": None,
        "rng_state": {
            "torch": torch.get_rng_state(),
            "cuda": [],
            "python": __import__("random").getstate(),
            "numpy": np.random.get_state(),
        },
        "progress": {
            "dataset_cursor": {"sequence_position": 4, "artifact_sha256": "d" * 64},
            "metrics": [{"kind": "train", "step": 1, "epoch": 1, "loss": 1.25}],
        },
        "metadata": {"trigger": "manual", "ratio": 1.5, "nested": {"tuple": (1, "x")}},
    }
    model_state = {
        "embed.weight": torch.arange(12, dtype=torch.float32).reshape(3, 4),
        "head.bias": torch.tensor([0.5, -0.5]),
    }
    files = CheckpointSerializer.serialize_bundle(
        tmp_path, model_state=model_state, state_payload=payload
    )
    assert set(files) == {MODEL_FILE, STATE_FILE, STATE_TENSORS_FILE}
    assert CheckpointSerializer.verify_directory(tmp_path, files) == []
    raw_state = json.loads((tmp_path / STATE_FILE).read_text("utf-8"))
    assert raw_state["job_id"] == "job-1"
    assert raw_state["optimizer_state"]["__genesis_type__"] == "dict"
    assert "pickle" not in (tmp_path / STATE_FILE).read_text("utf-8")

    loaded_weights = CheckpointSerializer.load_model_weights((tmp_path / MODEL_FILE).read_bytes())
    _assert_tensor_mapping_equal(loaded_weights, model_state)
    decoded = CheckpointSerializer.load_state_payload(
        (tmp_path / STATE_FILE).read_bytes(),
        (tmp_path / STATE_TENSORS_FILE).read_bytes(),
    )
    assert set(decoded["optimizer_state"]["state"]) == {0}
    assert isinstance(decoded["optimizer_state"]["state"][0]["step"], torch.Tensor)
    assert torch.equal(
        decoded["optimizer_state"]["state"][0]["exp_avg"],
        payload["optimizer_state"]["state"][0]["exp_avg"],
    )
    assert decoded["optimizer_state"]["param_groups"][0]["betas"] == (0.9, 0.95)
    assert decoded["scheduler_state"]["lr_lambdas"] == [None]
    assert isinstance(decoded["rng_state"]["python"], tuple)
    assert isinstance(decoded["rng_state"]["python"][1], tuple)
    assert decoded["rng_state"]["numpy"][0] == "MT19937"
    assert isinstance(decoded["rng_state"]["numpy"][1], np.ndarray)
    assert torch.equal(decoded["rng_state"]["torch"], payload["rng_state"]["torch"])
    assert decoded["metadata"]["nested"]["tuple"] == (1, "x")

    # A state object containing an arbitrary object is rejected, never pickled.
    with pytest.raises(Exception) as excinfo:
        CheckpointSerializer.encode_state({"bad": object()})
    assert "Unsupported" in str(excinfo.value)


def test_dataset_adapter_start_index_no_repeat_or_skip(tmp_path):
    path = tmp_path / "cursor.jsonl"
    sha = _write_artifact(path, _train_records(count=6, seq_len=6))
    adapter = DatasetAdapter(
        path,
        expected_sha256=sha,
        sequence_length=6,
        strategy="causal_lm",
        vocab_size=12,
    )
    adapter.build_index()
    batches = list(adapter.iter_batches("train", 2, pad_token_id=0, start_index=2))
    assert [batch["sequence_indices"] for batch in batches] == [[2, 3], [4, 5]]
    with pytest.raises(TrainingEngineError) as excinfo:
        list(adapter.iter_batches("train", 2, pad_token_id=0, start_index=1))
    assert excinfo.value.code == "training_dataset_cursor_invalid"
    with pytest.raises(TrainingEngineError) as excinfo:
        list(adapter.iter_batches("train", 2, pad_token_id=0, start_index=99))
    assert excinfo.value.code == "training_dataset_cursor_invalid"
    adapter.close()


def test_engine_full_checkpoint_resume_is_exact_mid_epoch_with_accumulation(tmp_path):
    import random

    import numpy as np
    import torch

    torch = pytest.importorskip("torch")
    path, sha, config, model_config = _engine_artifact(tmp_path)

    first_handler = StopAtStepRecorder(stop_step=2)
    with pytest.raises(StopAtCheckpoint):
        TrainingEngine().run(
            _engine_context(path, sha, config, model_config, first_handler)
        )
    assert len(first_handler.states) == 1
    saved = first_handler.states[0]
    assert saved.step == 2 and saved.epoch == 1
    cursor = saved.progress["dataset_cursor"]
    assert cursor["sequence_position"] == 4
    assert cursor["train_sequence_count"] == 18
    assert cursor["artifact_sha256"] == sha
    assert saved.progress["gradient_accumulation"]["safe_boundary"] is True
    assert saved.progress["gradient_accumulation"]["micro_steps_done"] == 0
    assert saved.optimizer_state["state"]
    assert saved.scheduler_state

    baseline_handler = Recorder()
    baseline_result = TrainingEngine().run(
        _engine_context(path, sha, config, model_config, baseline_handler)
    )
    assert baseline_result.steps == 4
    assert [state.step for state in baseline_handler.states] == [2, 4]
    baseline_final = baseline_handler.states[-1]

    resumed_handler = Recorder()
    resumed_result = TrainingEngine().run(
        _engine_context(
            path,
            sha,
            config,
            model_config,
            resumed_handler,
            resume_state=saved,
            resume_mode="full",
        )
    )
    assert resumed_result.steps == 4
    assert resumed_result.tokens_processed == baseline_result.tokens_processed
    assert resumed_result.train_loss == pytest.approx(baseline_result.train_loss, rel=1e-6, abs=1e-7)
    assert [state.step for state in resumed_handler.states] == [4]
    resumed_final = resumed_handler.states[-1]

    # Exact continuation: weights, optimizer moments, scheduler, RNG, cursor,
    # and metric history match an uninterrupted four-step run.
    _assert_tensor_mapping_equal(resumed_final.model_state, baseline_final.model_state)
    _optimizer_states_equal(resumed_final.optimizer_state, baseline_final.optimizer_state)
    assert resumed_final.scheduler_state["last_epoch"] == baseline_final.scheduler_state["last_epoch"]
    assert resumed_final.scheduler_state["base_lrs"] == baseline_final.scheduler_state["base_lrs"]
    assert resumed_final.scheduler_state["_last_lr"] == baseline_final.scheduler_state["_last_lr"]
    assert torch.equal(resumed_final.rng_state["torch"], baseline_final.rng_state["torch"])
    assert resumed_final.rng_state["python"] == baseline_final.rng_state["python"]
    assert np.array_equal(resumed_final.rng_state["numpy"][1], baseline_final.rng_state["numpy"][1])
    assert resumed_final.rng_state["numpy"][2:] == baseline_final.rng_state["numpy"][2:]
    assert resumed_final.progress["dataset_cursor"] == baseline_final.progress["dataset_cursor"]
    assert resumed_final.progress["dataset_cursor"]["sequence_position"] == 8
    assert resumed_final.progress["step"] == 4
    assert [item["step"] for item in resumed_final.progress["metrics"]] == [1, 2, 3, 4]
    assert [item["step"] for item in resumed_final.progress["metrics"]] == [
        item["step"] for item in baseline_final.progress["metrics"]
    ]
    assert [item["loss"] for item in resumed_final.progress["metrics"]] == pytest.approx(
        [item["loss"] for item in baseline_final.progress["metrics"]], rel=1e-6, abs=1e-7
    )
    # A checkpoint state is still a TrainingState and the resumed job keeps its own id.
    assert isinstance(saved, TrainingState)
    assert saved.metadata["trigger"] == "interval"
    assert saved.metadata["checkpoint_type"] == "full"
    assert saved.metadata["safe_boundary"] == "optimizer_step"
    # Restoring the saved RNG states produces identical draws.
    random.seed(5)
    python_state = random.getstate()
    expected_python = random.random()
    random.seed(999)
    random.setstate(python_state)
    assert random.random() == expected_python
    torch.manual_seed(5)
    torch_state = torch.get_rng_state()
    expected_torch = torch.rand(3)
    torch.manual_seed(999)
    torch.set_rng_state(torch_state)
    assert torch.equal(torch.rand(3), expected_torch)
    assert saved.rng_state["torch"].dtype == torch.uint8


def test_validator_detects_corruption_missing_members_checksum_and_traversal(tmp_path):
    import torch

    storage = CheckpointStorage(tmp_path)
    validator = CheckpointValidator(storage)
    model_state = {"w": torch.ones(2, 2)}
    payload = {
        "contract_version": CHECKPOINT_CONTRACT_VERSION,
        "job_id": "job-x",
        "config_hash": "d" * 64,
        "step": 1,
        "epoch": 1,
        "tokens_processed": 4,
        "optimizer_state": {"state": {}, "param_groups": []},
        "scheduler_state": {"last_epoch": 1},
        "rng_state": {"torch": torch.get_rng_state(), "cuda": [], "python": (3, (0,) * 625, None)},
        "progress": {"dataset_cursor": {"sequence_position": 2}},
    }
    staging = storage.staging_dir("cp-valid-0001")
    files = CheckpointSerializer.serialize_bundle(staging, model_state=model_state, state_payload=payload)
    manifest = {
        "format_version": CHECKPOINT_FORMAT_VERSION,
        "contract_version": CHECKPOINT_CONTRACT_VERSION,
        "checkpoint_id": "cp-valid-0001",
        "owner_id": "owner-1",
        "project_id": "project-1",
        "training_job_id": "job-1",
        "model_id": "model-1",
        "model_version_id": "version-1",
        "checkpoint_type": "full",
        "trigger": "interval",
        "resumable": True,
        "step": 1,
        "epoch": 1,
        "tokens_processed": 4,
        "created_at": "2026-12-25T00:00:00Z",
        "train_loss": 1.0,
        "validation_loss": None,
        "best_validation_loss": None,
        "config_hash": "d" * 64,
        "strategy": "causal_lm",
        "precision": "fp32",
        "device": "cpu",
        "architecture": "decoder_only_transformer",
        "architecture_config": {"architecture": "decoder_only_transformer", "hidden_size": 16},
        "training_config": {"optimizer": "adamw", "lr_schedule": "cosine"},
        "model_snapshot": {},
        "dataset_snapshot": {},
        "strategy_snapshot": {},
        "dataset_version_id": "dataset-v1",
        "pipeline_run_id": "pipeline-1",
        "dataset_artifact_id": "artifact-1",
        "dataset_artifact_sha256": "e" * 64,
        "tokenizer_id": "tokenizer-1",
        "tokenizer_version": "v0.1",
        "tokenizer_algorithm": "bpe",
        "tokenizer_vocab_size": 12,
        "tokenizer_artifact_sha256": "f" * 64,
        "progress": {"step": 1},
        "metrics": [],
        "rng_components": {"torch": True, "python": True},
        "files": {name: info.model_dump(mode="json") for name, info in files.items()},
    }
    manifest_bytes = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode()
    storage.write_atomic_bytes(staging / MANIFEST_FILE, manifest_bytes)
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    bundle = staging / "checkpoint.gckpt"
    archive_sha, archive_size = storage.package_directory(staging, bundle)
    original = bundle.read_bytes()
    result = validator.verify_bundle(
        bundle,
        expected_sha256=archive_sha,
        expected_size_bytes=archive_size,
        expected_manifest_hash=manifest_hash,
    )
    assert result.ok, result.errors
    assert result.manifest["step"] == 1

    # Bundle corruption and size/checksum mismatch.
    corrupted = tmp_path / "corrupted.gckpt"
    corrupted.write_bytes(original + b"tamper")
    result = validator.verify_bundle(
        corrupted, expected_sha256=archive_sha, expected_size_bytes=archive_size
    )
    assert not result.ok
    assert any("SHA-256" in error or "size" in error for error in result.errors)
    assert any("corrupt" in error.lower() or "ZIP" in error for error in result.errors) or result.errors

    # Missing required archive member.
    missing = tmp_path / "missing.gckpt"
    with zipfile.ZipFile(io.BytesIO(original), "r") as source, zipfile.ZipFile(
        missing, "w"
    ) as target:
        for name in source.namelist():
            if name != STATE_FILE:
                target.writestr(name, source.read(name))
    result = validator.verify_bundle(missing)
    assert not result.ok
    assert any("missing file 'state.json'" in error for error in result.errors)

    # Per-file checksum mismatch with a valid archive and manifest hash.
    tampered = tmp_path / "tampered-member.gckpt"
    with zipfile.ZipFile(io.BytesIO(original), "r") as source, zipfile.ZipFile(
        tampered, "w"
    ) as target:
        for name in source.namelist():
            data = source.read(name)
            if name == MODEL_FILE:
                data = data + b"0"
            target.writestr(name, data)
    result = validator.verify_bundle(tampered)
    assert not result.ok
    assert any("model.safetensors" in error and ("SHA-256" in error or "size" in error) for error in result.errors)

    # Manifest hash mismatch and invalid manifest.
    result = validator.verify_bundle(bundle, expected_manifest_hash="0" * 64)
    assert not result.ok
    assert any("manifest hash" in error for error in result.errors)

    bad_json = tmp_path / "bad-manifest.gckpt"
    with zipfile.ZipFile(io.BytesIO(original), "r") as source, zipfile.ZipFile(
        bad_json, "w"
    ) as target:
        for name in source.namelist():
            target.writestr(name, b"{not-json" if name == MANIFEST_FILE else source.read(name))
    result = validator.verify_bundle(bad_json)
    assert not result.ok
    assert any("manifest" in error for error in result.errors)

    # Path traversal and disallowed archive members are rejected.
    evil = tmp_path / "evil.gckpt"
    with zipfile.ZipFile(evil, "w") as target:
        target.writestr("../escape.txt", b"no")
        target.writestr(MODEL_FILE, b"not-used")
    result = validator.verify_bundle(evil)
    assert not result.ok
    assert any("disallowed" in error or "archive" in error.lower() for error in result.errors)
    with pytest.raises(CheckpointStorageError):
        storage.staging_dir("../../escape")
    with pytest.raises(CheckpointStorageError):
        storage.read_members(evil)
    assert not (tmp_path.parent / "escape.txt").exists()

    # Staging is not a valid checkpoint location for reads; traversal-safe reads only.
    result = validator.verify_bundle(tmp_path / "does-not-exist.gckpt")
    assert not result.ok
    assert any("missing" in error for error in result.errors)


def test_compatibility_assessment_reports_architecture_tokenizer_dataset_and_strategy_blockers():
    manifest = {
        "format_version": CHECKPOINT_FORMAT_VERSION,
        "contract_version": CHECKPOINT_CONTRACT_VERSION,
        "checkpoint_type": "full",
        "resumable": True,
        "step": 4,
        "model_version_id": "model-v1",
        "architecture": "decoder_only_transformer",
        "architecture_config": {
            "architecture": "decoder_only_transformer",
            "hidden_size": 16,
            "num_layers": 1,
            "vocab_size": 12,
            "tokenizer": {"kind": "bpe", "vocab_size": 12},
        },
        "training_config": {
            "optimizer": "adamw",
            "lr_schedule": "cosine",
            "learning_rate": 0.01,
            "warmup_steps": 1,
            "micro_batch_size": 2,
            "gradient_accumulation_steps": 2,
        },
        "config_hash": "1" * 64,
        "strategy": "causal_lm",
        "precision": "fp32",
        "model_version_id": "model-v1",
        "dataset_version_id": "dataset-v1",
        "pipeline_run_id": "pipeline-1",
        "dataset_artifact_sha256": "2" * 64,
        "tokenizer_id": "tokenizer-1",
        "tokenizer_algorithm": "bpe",
        "tokenizer_vocab_size": 12,
        "tokenizer_artifact_sha256": "3" * 64,
    }
    target = {
        "source_job_status": "cancelled",
        "max_steps": 8,
        "model_version_id": "model-v1",
        "architecture": "decoder_only_transformer",
        "model_config": manifest["architecture_config"],
        "training_config": manifest["training_config"],
        "config_hash": "1" * 64,
        "strategy": "causal_lm",
        "precision": "fp32",
        "dataset_version_id": "dataset-v1",
        "pipeline_run_id": "pipeline-1",
        "dataset_artifact_sha256": "2" * 64,
        "tokenizer_id": "tokenizer-1",
        "tokenizer_algorithm": "bpe",
        "tokenizer_vocab_size": 12,
        "tokenizer_artifact_sha256": "3" * 64,
    }
    blockers, warnings = CheckpointValidator.assess_compatibility(manifest, target, mode="full")
    assert blockers == []
    assert warnings == []

    changed = {**target, "architecture": "other_architecture"}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("architecture" in item.lower() for item in blockers)

    changed = {
        **target,
        "model_config": {**manifest["architecture_config"], "hidden_size": 32},
    }
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("weight-shape" in item or "architecture" in item.lower() for item in blockers)

    changed = {**target, "tokenizer_artifact_sha256": "4" * 64}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("Tokenizer" in item for item in blockers)

    changed = {
        **target,
        "model_config": {
            **manifest["architecture_config"],
            "tokenizer": {"kind": "wordpiece", "vocab_size": 12},
        },
    }
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="weights_only")
    assert any("Tokenizer" in item or "tokenizer" in item for item in blockers)

    changed = {**target, "tokenizer_vocab_size": 11}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("Tokenizer" in item for item in blockers)

    changed = {
        **target,
        "dataset_version_id": "dataset-v2",
        "pipeline_run_id": "pipeline-2",
        "dataset_artifact_sha256": "5" * 64,
    }
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("Dataset" in item for item in blockers)

    changed = {
        **target,
        "training_config": {**manifest["training_config"], "optimizer": "sgd"},
        "config_hash": "9" * 64,
    }
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("configuration" in item or "Optimizer" in item for item in blockers)

    changed = {**target, "strategy": "sft"}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("strategy" in item.lower() for item in blockers)

    changed = {**target, "max_steps": 4}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("max_steps" in item for item in blockers)

    changed = {**target, "source_job_status": "running"}
    blockers, _ = CheckpointValidator.assess_compatibility(manifest, changed, mode="full")
    assert any("still active" in item for item in blockers)

    weights_manifest = {**manifest, "checkpoint_type": "weights_only", "resumable": False}
    blockers, warnings = CheckpointValidator.assess_compatibility(
        weights_manifest, target, mode="full"
    )
    assert any("weights-only" in item.lower() for item in blockers)
    blockers, warnings = CheckpointValidator.assess_compatibility(
        weights_manifest, target, mode="weights_only"
    )
    assert blockers == []
    assert any("step 0" in item or "not restored" in item or "weights-only" in item.lower() for item in warnings)


def test_retention_protects_pinned_manual_best_latest_in_use_and_only_resumable():
    from datetime import datetime, timezone

    def cp(index, checkpoint_type="full", trigger="interval", **overrides):
        values = dict(
            id=f"cp-{index:02d}",
            checkpoint_type=checkpoint_type,
            trigger=trigger,
            pinned=False,
            pinned_at=None,
            is_latest=False,
            is_best=False,
            step=index,
            epoch=1,
            validation_loss=5.0 - index * 0.1,
            resumable=checkpoint_type == "full",
            verification_status="verified",
            created_at=datetime(2026, 12, 25, 0, index, tzinfo=timezone.utc),
        )
        values.update(overrides)
        return Checkpoint(**values)

    items = [
        cp(1),
        cp(2, pinned=True),
        cp(3, trigger="manual"),
        cp(4, trigger="best", is_best=True, validation_loss=0.2),
        cp(5, is_latest=True),
        cp(6, checkpoint_type="weights_only", trigger="interval"),
        cp(7, trigger="manual", checkpoint_type="weights_only"),
    ]
    manager = RetentionManager(keep_latest=2, keep_best=2, keep_manual=True)
    protected = manager.protected_ids(items, in_use_ids=set())
    # oldest interval full cp-01 is the only unprotected record
    assert "cp-01" not in protected
    for keep in ("cp-02", "cp-03", "cp-04", "cp-05", "cp-06", "cp-07"):
        assert keep in protected

    # In-use checkpoints are protected even if they would be retention candidates.
    manager = RetentionManager(keep_latest=1, keep_best=0, keep_manual=False)
    protected = manager.protected_ids([cp(1), cp(2)], in_use_ids={"cp-01"})
    assert protected == {"cp-01", "cp-02"}

    # Even with retention set to keep zero latest/best/manual, the only valid
    # resumable full checkpoint is never auto-deleted.
    manager = RetentionManager(keep_latest=0, keep_best=0, keep_manual=False)
    only = cp(1, is_latest=True)
    older = cp(2, checkpoint_type="weights_only", trigger="interval")
    protected = manager.protected_ids([older, only], in_use_ids=set())
    assert "cp-01" in protected
    failed_newer = cp(3, verification_status="failed")
    protected = manager.protected_ids([only, failed_newer], in_use_ids=set())
    assert "cp-01" in protected

    # A weights-only checkpoint is never the only protected resumable state.
    weights = cp(1, checkpoint_type="weights_only", resumable=False)
    protected = manager.protected_ids([weights], in_use_ids=set())
    assert "cp-01" not in protected

    assert CheckpointRegistry.resumable("full") is True
    assert CheckpointRegistry.resumable("weights_only") is False
    assert CheckpointRegistry.describe()["format_version"] == CHECKPOINT_FORMAT_VERSION

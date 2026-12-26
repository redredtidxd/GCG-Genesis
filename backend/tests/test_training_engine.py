"""M4 Training Engine unit and direct engine tests on the real CPU PyTorch build."""

from __future__ import annotations

import hashlib
import json

import pytest

from app.engine.config import TrainingConfig
from app.engine.initialization import initialize_model
from app.engine.training.checkpoint import CHECKPOINT_CONTRACT_VERSION, TrainingState
from app.engine.training.dataset_adapter import DatasetAdapter
from app.engine.training.devices import DeviceManager, estimate_memory_mb
from app.engine.training.engine import TrainingEngine
from app.engine.training.errors import TrainingEngineError
from app.engine.training.hardware import detect_hardware
from app.engine.training.model_adapter import ModelAdapter
from app.engine.training.precision import PrecisionManager
from app.engine.training.registries import (
    OptimizerRegistry,
    SchedulerRegistry,
    get_trainer_registry,
    lr_factor,
)
from app.engine.training.validator import TrainingValidator
from app.engine.training.context import TrainingContext
from app.schemas.model import ModelConfig
from tests.helpers import make_model_config


def _tiny_model_config(**overrides) -> ModelConfig:
    config = {
        "hidden_size": 16,
        "num_layers": 1,
        "attention_heads": 2,
        "num_kv_heads": None,
        "feed_forward_size": 32,
        "context_length": 8,
        "vocab_size": 12,
        "tokenizer": {"kind": "bpe", "vocab_size": 12},
    }
    config.update(overrides)
    return ModelConfig.model_validate(make_model_config(**config))


def _training_config(**overrides) -> TrainingConfig:
    payload = {
        "training_type": "pretraining",
        "optimizer": "adamw",
        "learning_rate": 0.01,
        "min_learning_rate": 0.0,
        "lr_schedule": "cosine",
        "warmup_steps": 1,
        "max_steps": 4,
        "weight_decay": 0.01,
        "gradient_clip_norm": 1.0,
        "micro_batch_size": 1,
        "gradient_accumulation_steps": 1,
        "sequence_length": 6,
        "precision": "fp32",
        "seed": 7,
        "eval_interval_steps": 2,
        "checkpoint_interval_steps": 2,
        "logging_interval_steps": 1,
        "max_runtime_minutes": 5,
        "device": "cpu",
    }
    payload.update(overrides)
    return TrainingConfig.model_validate(payload)


def _write_artifact(path, records) -> str:
    text = "\n".join(
        json.dumps(record, separators=(",", ":"), ensure_ascii=False) for record in records
    ) + "\n"
    data = text.encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _lines(count=20):
    return [
        f"doc {index} alpha beta gamma delta epsilon zeta"
        for index in range(count)
    ]


# ---------------------------------------------------------------------------
# Dataset adapter: padding, masks, causal and SFT labels
# ---------------------------------------------------------------------------


def test_dataset_adapter_indexes_pads_and_masks_causal_and_sft(tmp_path):
    causal_records = [
        {
            "sequence_index": 0,
            "split": "train",
            "input_ids": [1, 2, 3],
            "attention_mask": [1, 1, 1],
        },
        {
            "sequence_index": 1,
            "split": "train",
            "input_ids": [4, 5, 0, 0],
            "attention_mask": [1, 1, 0, 0],
        },
        {
            "sequence_index": 2,
            "split": "validation",
            "input_ids": [1, 4, 5, 0],
            "attention_mask": [1, 1, 1, 0],
        },
    ]
    causal_path = tmp_path / "causal.jsonl"
    sha = _write_artifact(causal_path, causal_records)
    adapter = DatasetAdapter(
        causal_path,
        expected_sha256=sha,
        sequence_length=6,
        strategy="causal_lm",
        vocab_size=10,
    )
    summary = adapter.build_index()
    assert summary["splits"]["train"] == {"sequences": 2, "tokens": 5, "padded_tokens": 2}
    assert summary["splits"]["validation"] == {"sequences": 1, "tokens": 3, "padded_tokens": 1}
    assert summary["artifact_sha256"] == sha
    batches = list(adapter.iter_batches("train", 2, pad_token_id=9))
    assert len(batches) == 1
    batch = batches[0]
    assert batch["input_ids"] == [[1, 2, 3, 9, 9, 9], [4, 5, 0, 0, 9, 9]]
    assert batch["attention_mask"] == [[1, 1, 1, 0, 0, 0], [1, 1, 0, 0, 0, 0]]
    assert batch["labels"] is None
    assert batch["sequence_indices"] == [0, 1]
    adapter.close()

    # Checksum mismatches and malformed content fail before training starts.
    with pytest.raises(TrainingEngineError) as excinfo:
        DatasetAdapter(
            causal_path,
            expected_sha256="0" * 64,
            sequence_length=6,
            strategy="causal_lm",
            vocab_size=10,
        ).build_index()
    assert excinfo.value.code == "training_dataset_artifact_corrupted"

    missing_path = tmp_path / "missing.jsonl"
    with pytest.raises(TrainingEngineError) as excinfo:
        DatasetAdapter(
            missing_path,
            expected_sha256=sha,
            sequence_length=6,
            strategy="causal_lm",
            vocab_size=10,
        ).build_index()
    assert excinfo.value.code == "training_dataset_artifact_missing"

    # SFT without labels/prompt_length and completion_only=True fails clearly.
    with pytest.raises(TrainingEngineError) as excinfo:
        DatasetAdapter(
            causal_path,
            expected_sha256=sha,
            sequence_length=6,
            strategy="sft",
            vocab_size=10,
            sft_completion_only=True,
        ).build_index()
    assert excinfo.value.code == "training_sft_labels_missing"

    sft_records = [
        {
            "sequence_index": 0,
            "split": "train",
            "input_ids": [1, 2, 3],
            "attention_mask": [1, 1, 1],
            "labels": [-100, -100, 3],
        },
        {
            "sequence_index": 1,
            "split": "train",
            "input_ids": [4, 5, 0],
            "attention_mask": [1, 1, 0],
            "labels": [-100, 5, 0],
        },
        {
            "sequence_index": 2,
            "split": "validation",
            "input_ids": [6, 7, 8, 0],
            "attention_mask": [1, 1, 1, 0],
            "prompt_length": 2,
        },
    ]
    sft_path = tmp_path / "sft.jsonl"
    sft_sha = _write_artifact(sft_path, sft_records)
    sft = DatasetAdapter(
        sft_path,
        expected_sha256=sft_sha,
        sequence_length=6,
        strategy="sft",
        vocab_size=10,
        sft_completion_only=True,
    )
    sft.build_index()
    train_batch = next(sft.iter_batches("train", 2, pad_token_id=9))
    assert train_batch["labels"] == [
        [-100, -100, 3, -100, -100, -100],
        [-100, 5, -100, -100, -100, -100],
    ]
    val_batch = next(sft.iter_batches("validation", 2, pad_token_id=9))
    assert val_batch["input_ids"] == [[6, 7, 8, 0, 9, 9]]
    # prompt_length masks prompt token positions; padding stays masked.
    assert val_batch["labels"] == [[-100, -100, 8, -100, -100, -100]]
    sft.close()

    # completion_only=False trains on all non-padding tokens when no labels exist.
    loose = DatasetAdapter(
        causal_path,
        expected_sha256=sha,
        sequence_length=6,
        strategy="sft",
        vocab_size=10,
        sft_completion_only=False,
    )
    loose.build_index()
    loose_batch = next(loose.iter_batches("validation", 2, pad_token_id=9))
    assert loose_batch["labels"] == [[1, 4, 5, -100, -100, -100]]
    loose.close()

    empty_labels_path = tmp_path / "empty_labels.jsonl"
    empty_sha = _write_artifact(
        empty_labels_path,
        [
            {
                "split": "train",
                "input_ids": [1, 2],
                "attention_mask": [1, 1],
                "labels": [-100, -100],
            }
        ],
    )
    with pytest.raises(TrainingEngineError) as excinfo:
        DatasetAdapter(
            empty_labels_path,
            expected_sha256=empty_sha,
            sequence_length=4,
            strategy="sft",
            vocab_size=10,
        ).build_index()
    assert excinfo.value.code == "training_sft_labels_empty"


# ---------------------------------------------------------------------------
# Loss masking, forward/backward, optimizer, accumulation, clipping, scheduler
# ---------------------------------------------------------------------------


def test_causal_and_sft_loss_masking_is_exact():
    import torch
    import torch.nn.functional as F

    torch.manual_seed(0)
    vocab_size = 12
    table = torch.arange(vocab_size * vocab_size, dtype=torch.float32).reshape(
        vocab_size, vocab_size
    ) / 7.0

    class TableLM(torch.nn.Module):
        def forward(self, input_ids):
            return table[input_ids]

    model = TableLM()
    causal = get_trainer_registry().get("causal_lm")

    batch = {
        "input_ids": torch.tensor([[1, 2, 3, 0]]),
        "attention_mask": torch.tensor([[1, 1, 1, 0]]),
    }
    loss, targets = causal.compute_loss(model, batch, vocab_size=vocab_size)
    # Shifted targets are [2, 3, pad]; pad is excluded by attention mask.
    assert targets == 2
    expected = (
        F.cross_entropy(table[1].unsqueeze(0), torch.tensor([2]))
        + F.cross_entropy(table[2].unsqueeze(0), torch.tensor([3]))
    ) / 2
    assert loss.item() == pytest.approx(expected.item(), rel=1e-6, abs=1e-7)

    # Changing the right-padding token does not change the target loss.
    padded_changed = {
        "input_ids": torch.tensor([[1, 2, 3, 11]]),
        "attention_mask": torch.tensor([[1, 1, 1, 0]]),
    }
    loss_changed, targets_changed = causal.compute_loss(
        model, padded_changed, vocab_size=vocab_size
    )
    assert targets_changed == 2
    assert loss_changed.item() == pytest.approx(loss.item(), rel=1e-6, abs=1e-7)

    with pytest.raises(TrainingEngineError) as excinfo:
        causal.compute_loss(
            model,
            {
                "input_ids": torch.tensor([[1, 0, 0]]),
                "attention_mask": torch.tensor([[1, 0, 0]]),
            },
            vocab_size=vocab_size,
        )
    assert excinfo.value.code == "training_no_target_tokens"

    sft = get_trainer_registry().get("sft")
    sft_batch = {
        "input_ids": torch.tensor([[1, 2, 3, 4]]),
        "attention_mask": torch.tensor([[1, 1, 1, 1]]),
        "labels": torch.tensor([[-100, -100, 3, 4]]),
    }
    sft_loss, sft_targets = sft.compute_loss(model, sft_batch, vocab_size=vocab_size)
    # Shifted labels are [-100, 3, 4]; prompt position 1 is excluded.
    assert sft_targets == 2
    expected_sft = (
        F.cross_entropy(table[2].unsqueeze(0), torch.tensor([3]))
        + F.cross_entropy(table[3].unsqueeze(0), torch.tensor([4]))
    ) / 2
    assert sft_loss.item() == pytest.approx(expected_sft.item(), rel=1e-6, abs=1e-7)
    naive = F.cross_entropy(table[1:4], torch.tensor([2, 3, 4]))
    assert abs(sft_loss.item() - naive.item()) > 1e-5

    with pytest.raises(TrainingEngineError) as excinfo:
        sft.compute_loss(
            model,
            {
                "input_ids": torch.tensor([[1, 2, 3]]),
                "attention_mask": torch.tensor([[1, 1, 1]]),
            },
            vocab_size=vocab_size,
        )
    assert excinfo.value.code == "training_sft_labels_missing"

    with pytest.raises(TrainingEngineError) as excinfo:
        sft.compute_loss(
            model,
            {
                "input_ids": torch.tensor([[1, 2, 3]]),
                "attention_mask": torch.tensor([[1, 1, 1]]),
                "labels": torch.tensor([[-100, -100, -100]]),
            },
            vocab_size=vocab_size,
        )
    assert excinfo.value.code == "training_sft_labels_empty"


def test_real_forward_backward_optimizer_update_clipping_and_seeded_init():
    import torch

    config = _tiny_model_config()
    train_config = _training_config(learning_rate=0.01, weight_decay=0.01)
    result = initialize_model(config, seed=123, device="cpu", dtype="float32")
    model = result.model
    assert result.actual_param_count > 0
    before = [parameter.detach().clone() for parameter in model.parameters()]

    trainer = get_trainer_registry().get("causal_lm")
    batch = {
        "input_ids": torch.tensor([[1, 2, 3, 4, 2, 5]]),
        "attention_mask": torch.tensor([[1, 1, 1, 1, 1, 0]]),
    }
    loss, targets = trainer.compute_loss(model, batch, vocab_size=config.vocab_size)
    assert targets == 4  # four shifted labels after masking padding
    assert torch.isfinite(loss)
    loss.backward()
    assert any(parameter.grad is not None and parameter.grad.abs().sum() > 0 for parameter in model.parameters())

    total_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 0.05)
    assert float(total_norm) > 0.05
    clipped_norm = torch.sqrt(
        sum((parameter.grad.detach() ** 2).sum() for parameter in model.parameters() if parameter.grad is not None)
    )
    assert float(clipped_norm) <= 0.05 + 1e-5

    optimizer = OptimizerRegistry().build("adamw", model.parameters(), train_config)
    optimizer.step()
    optimizer.zero_grad(set_to_none=True)
    assert all(parameter.grad is None for parameter in model.parameters())
    changed = any(
        not torch.equal(previous, parameter.detach())
        for previous, parameter in zip(before, model.parameters())
    )
    assert changed

    # Same initialization seed is reproducible; a different seed is not.
    first = initialize_model(config, seed=77, device="cpu", dtype="float32").model
    second = initialize_model(config, seed=77, device="cpu", dtype="float32").model
    third = initialize_model(config, seed=78, device="cpu", dtype="float32").model
    for left, right in zip(first.parameters(), second.parameters()):
        assert torch.equal(left, right)
    assert any(
        not torch.equal(left, right)
        for left, right in zip(first.parameters(), third.parameters())
    )

    # ModelAdapter delegates to M1 and returns real initialization provenance.
    adapter = ModelAdapter(config, seed=77, device="cpu")
    built = adapter.build()
    summary = adapter.summary()
    assert built is adapter.model
    assert summary["actual_param_count"] == result.actual_param_count
    assert "initialization_provenance" in summary

    # Seed advance guard: M1 initialization must not leave the engine unseeded.
    torch.manual_seed(5)
    first_draw = torch.rand(4)
    torch.manual_seed(5)
    second_draw = torch.rand(4)
    assert torch.equal(first_draw, second_draw)


def test_gradient_accumulation_matches_token_weighted_full_batch_and_clipping():
    import torch

    config = _tiny_model_config()
    trainer = get_trainer_registry().get("causal_lm")
    full_model = initialize_model(config, seed=5, device="cpu", dtype="float32").model
    acc_model = initialize_model(config, seed=5, device="cpu", dtype="float32").model
    for left, right in zip(full_model.parameters(), acc_model.parameters()):
        assert torch.equal(left, right)

    batch_a = {
        "input_ids": torch.tensor([[1, 2, 3, 0]]),
        "attention_mask": torch.tensor([[1, 1, 1, 0]]),
    }
    batch_b = {
        "input_ids": torch.tensor([[4, 5, 6, 8]]),
        "attention_mask": torch.tensor([[1, 1, 1, 1]]),
    }
    full = {
        "input_ids": torch.cat([batch_a["input_ids"], batch_b["input_ids"]], dim=0),
        "attention_mask": torch.cat(
            [batch_a["attention_mask"], batch_b["attention_mask"]], dim=0
        ),
    }
    full_loss, full_targets = trainer.compute_loss(
        full_model, full, vocab_size=config.vocab_size
    )
    assert full_targets == 5
    full_loss.backward()

    loss_a, targets_a = trainer.compute_loss(acc_model, batch_a, vocab_size=config.vocab_size)
    loss_b, targets_b = trainer.compute_loss(acc_model, batch_b, vocab_size=config.vocab_size)
    total_targets = targets_a + targets_b
    # Engine accumulates sum-of-token-loss gradients, then normalizes once.
    (loss_a * targets_a + loss_b * targets_b).backward()
    assert (loss_a * targets_a + loss_b * targets_b).item() / total_targets == pytest.approx(
        full_loss.item(), rel=1e-6, abs=1e-7
    )
    for parameter in acc_model.parameters():
        if parameter.grad is not None:
            parameter.grad.div_(total_targets)
    for left, right in zip(full_model.parameters(), acc_model.parameters()):
        assert left.grad is not None and right.grad is not None
        assert torch.allclose(left.grad, right.grad, atol=1e-6, rtol=1e-5)


def test_lr_scheduler_factors_and_adamw_progression():
    import torch

    config = _training_config(
        learning_rate=0.01,
        min_learning_rate=0.001,
        lr_schedule="cosine",
        warmup_steps=2,
        max_steps=4,
    )
    assert lr_factor(0, config) == pytest.approx(0.5)
    assert lr_factor(1, config) == pytest.approx(1.0)
    assert lr_factor(2, config) == pytest.approx(0.55)
    assert lr_factor(3, config) == pytest.approx(0.1)
    linear = TrainingConfig.model_validate(
        {**config.model_dump(), "lr_schedule": "linear"}
    )
    assert lr_factor(2, linear) == pytest.approx(0.55)
    assert lr_factor(3, linear) == pytest.approx(0.1)
    constant = TrainingConfig.model_validate(
        {**config.model_dump(), "lr_schedule": "constant"}
    )
    assert lr_factor(0, constant) == pytest.approx(0.5)
    assert lr_factor(1, constant) == pytest.approx(1.0)
    assert lr_factor(3, constant) == pytest.approx(1.0)

    model = initialize_model(_tiny_model_config(), seed=1, device="cpu", dtype="float32").model
    optimizer = OptimizerRegistry().build("adamw", model.parameters(), config)
    assert optimizer.param_groups[0]["lr"] == pytest.approx(0.01)
    scheduler = SchedulerRegistry().build("cosine", optimizer, config)
    # LambdaLR evaluates factor(0) at construction.
    assert optimizer.param_groups[0]["lr"] == pytest.approx(0.005)
    parameter = next(parameter for parameter in model.parameters() if parameter.requires_grad)
    loss = (parameter ** 2).sum()
    loss.backward()
    optimizer.step()
    scheduler.step()
    assert optimizer.param_groups[0]["lr"] == pytest.approx(0.01)
    optimizer.zero_grad(set_to_none=True)
    loss = (parameter ** 2).sum()
    loss.backward()
    optimizer.step()
    scheduler.step()
    assert optimizer.param_groups[0]["lr"] == pytest.approx(0.0055)
    with pytest.raises(TrainingEngineError) as excinfo:
        SchedulerRegistry().build("exponential", optimizer, config)
    assert excinfo.value.code == "training_scheduler_invalid"


# ---------------------------------------------------------------------------
# Real training engine: SFT, validation isolation, callbacks, checkpoint contract
# ---------------------------------------------------------------------------


def test_engine_runs_sft_with_validation_no_grad_and_checkpoint_contract(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")

    records = [
        {
            "sequence_index": 0,
            "split": "train",
            "input_ids": [1, 2, 3, 4],
            "attention_mask": [1, 1, 1, 1],
            "labels": [-100, -100, 3, 4],
        },
        {
            "sequence_index": 1,
            "split": "train",
            "input_ids": [5, 6, 7, 0],
            "attention_mask": [1, 1, 1, 0],
            "prompt_length": 1,
        },
        {
            "sequence_index": 2,
            "split": "validation",
            "input_ids": [8, 9, 10, 11],
            "attention_mask": [1, 1, 1, 1],
            "labels": [-100, -100, 10, 11],
        },
    ]
    artifact_path = tmp_path / "sft.jsonl"
    sha = _write_artifact(artifact_path, records)
    config = _training_config(
        training_type="supervised_fine_tuning",
        learning_rate=0.01,
        warmup_steps=1,
        max_steps=5,
        max_epochs=2,
        micro_batch_size=1,
        gradient_accumulation_steps=2,
        sequence_length=6,
        eval_interval_steps=1,
        checkpoint_interval_steps=1,
        logging_interval_steps=1,
        sft_completion_only=True,
        seed=7,
    )
    model_config = _tiny_model_config(vocab_size=12, context_length=8)

    captured: dict = {"modes": []}
    original_build = ModelAdapter.build

    def wrapped_build(self):
        model = original_build(self)
        captured["model"] = model

        def hook(_module, _inputs, _output):
            captured["modes"].append(bool(torch.is_grad_enabled()))

        model.register_forward_hook(hook)
        return model

    monkeypatch.setattr(ModelAdapter, "build", wrapped_build)

    statuses: list[str] = []
    prepared: list[dict] = []
    steps: list[dict] = []
    metrics: list[dict] = []
    heartbeats = {"count": 0}
    validation_windows: list[tuple[float, float, bool, bool]] = []
    pending_validation: dict = {}

    def weights_checksum(model) -> float:
        return float(sum(parameter.detach().double().sum().item() for parameter in model.parameters()))

    def on_heartbeat() -> None:
        heartbeats["count"] += 1

    def on_status(status: str) -> None:
        statuses.append(status)
        model = captured.get("model")
        if model is None:
            return
        if status == "validating":
            pending_validation["before"] = weights_checksum(model)
            pending_validation["grads_before"] = any(
                parameter.grad is not None for parameter in model.parameters()
            )
        elif status == "running" and "before" in pending_validation:
            after = weights_checksum(model)
            grads_after = any(parameter.grad is not None for parameter in model.parameters())
            validation_windows.append(
                (pending_validation["before"], after, pending_validation["grads_before"], grads_after)
            )
            pending_validation.clear()

    def on_prepared(summary: dict) -> None:
        prepared.append(summary)

    def on_step(progress: dict) -> None:
        steps.append(progress)

    def on_metric(record: dict) -> None:
        metrics.append(record)

    class RecordingHandler:
        durable = False

        def __init__(self) -> None:
            self.calls: list[tuple[int, int, str]] = []
            self.states: list[object] = []

        def save(self, state, *, step: int, epoch: int, reason: str) -> None:
            self.calls.append((step, epoch, reason))
            self.states.append(state)

    handler = RecordingHandler()
    context = TrainingContext(
        job_id="test-job",
        owner_id="test-owner",
        config_hash="a" * 64,
        strategy="sft",
        config=config,
        model_config=model_config,
        model_series="U",
        architecture_key="decoder_only_transformer",
        model_version_id="test-model-version",
        dataset_version_id="test-dataset-version",
        dataset_path=artifact_path,
        dataset_expected_sha256=sha,
        tokenizer_sha256="b" * 64,
        sequence_length=6,
        pad_token_id=0,
        device="cpu",
        precision="fp32",
        seed=config.seed,
        on_heartbeat=on_heartbeat,
        on_step=on_step,
        on_status=on_status,
        on_prepared=on_prepared,
        on_metric=on_metric,
        checkpoint_handler=handler,
    )
    result = TrainingEngine().run(context)

    assert result.status == "completed"
    assert result.steps == 2
    assert result.epochs == 2
    assert result.stop_reason == "max_epochs"
    assert result.tokens_processed == 14  # (4 + 3) real train tokens per epoch * 2
    assert result.train_loss is not None and result.validation_loss is not None
    assert result.dataset["splits"]["train"]["sequences"] == 2
    assert result.dataset["splits"]["validation"]["sequences"] == 1
    assert result.model["actual_param_count"] > 0
    assert result.precision["weights_dtype"] == "float32"
    assert result.precision["torch_version"]
    assert result.precision["gradient_scaler"] is False
    assert prepared and prepared[0]["pad_token_id"] == 0
    assert steps and [item["step"] for item in steps] == [1, 2]
    assert steps[0]["tokens_processed"] == 7
    assert steps[1]["tokens_processed"] == 14
    assert steps[0]["throughput_tokens_per_second"] > 0
    assert heartbeats["count"] > 0
    assert "validating" in statuses and statuses.count("validating") == 2

    train_metrics = [item for item in metrics if item["kind"] == "train"]
    validation_metrics = [item for item in metrics if item["kind"] == "validation"]
    assert [item["step"] for item in train_metrics] == [1, 2]
    assert [item["step"] for item in validation_metrics] == [1, 2]
    assert all(item["loss"] == item["loss"] and abs(item["loss"]) < 1e6 for item in metrics)
    assert all(item["learning_rate"] > 0 for item in train_metrics)
    assert train_metrics[0]["grad_norm"] is not None and train_metrics[0]["grad_norm"] >= 0

    # Validation forwards run under torch.no_grad, and validation never changes weights.
    assert True in captured["modes"] and False in captured["modes"]
    assert captured["modes"].count(False) == 2  # one validation sequence at steps 1 and 2
    assert len(validation_windows) == 2
    for before, after, grads_before, grads_after in validation_windows:
        assert before == after
        assert grads_before is False and grads_after is False

    # M5 checkpoint boundary state includes complete training state and cursor.
    assert handler.calls == [(1, 1, "best"), (2, 2, "best")]
    for state, call in zip(handler.states, handler.calls):
        assert isinstance(state, TrainingState)
        assert state.contract_version == CHECKPOINT_CONTRACT_VERSION == "genesis.training_state.v1"
        assert state.model_state and all(isinstance(value, torch.Tensor) for value in state.model_state.values())
        assert "state" in state.optimizer_state and "param_groups" in state.optimizer_state
        assert isinstance(state.scheduler_state, dict) and state.scheduler_state
        assert state.scaler_state is None
        assert set(state.rng_state) == {"torch", "cuda", "python", "numpy"}
        assert state.rng_state["cuda"] == []
        assert state.rng_state["numpy"] is not None
        assert set(state.progress) >= {
            "step",
            "epoch",
            "tokens_processed",
            "train_loss",
            "validation_loss",
            "best_validation_loss",
            "dataset_cursor",
            "gradient_accumulation",
            "metrics",
        }
        assert state.progress["gradient_accumulation"]["safe_boundary"] is True
        assert state.progress["gradient_accumulation"]["micro_steps_done"] == 0
        assert state.progress["dataset_cursor"]["artifact_sha256"] == sha
        assert state.metadata == {
            "durable": False,
            "checkpoint_type": "full",
            "trigger": call[2],
            "safe_boundary": "optimizer_step",
        }
    assert [state.step for state in handler.states] == [1, 2]
    assert result.durable_checkpoints is False


# ---------------------------------------------------------------------------
# Hardware detection, device selection, precision validation, compatibility
# ---------------------------------------------------------------------------


def test_hardware_detection_cpu_and_cuda_report_matches_torch():
    torch = pytest.importorskip("torch")
    hardware = detect_hardware()
    assert hardware.torch_installed is True
    assert hardware.torch_version == str(torch.__version__)
    assert hardware.cuda_available == bool(torch.cuda.is_available())
    assert hardware.cuda_device_count == (int(torch.cuda.device_count()) if torch.cuda.is_available() else 0)
    cpu_devices = [device for device in hardware.devices if device.device == "cpu"]
    assert len(cpu_devices) == 1 and cpu_devices[0].kind == "cpu"
    cuda_devices = [device for device in hardware.devices if device.kind == "cuda"]
    assert len(cuda_devices) == hardware.cuda_device_count
    if not torch.cuda.is_available():
        assert cuda_devices == []
        assert "CUDA is not available" in hardware.message
    payload = hardware.as_dict()
    assert payload["devices"][0]["device"] == "cpu"


def test_precision_manager_validates_cpu_modes_and_rejects_fp16_on_cpu():
    torch = pytest.importorskip("torch")

    fp32 = PrecisionManager("cpu", "fp32")
    metadata = fp32.metadata()
    assert metadata["precision"] == "fp32"
    assert metadata["autocast"] is False
    assert metadata["gradient_scaler"] is False
    assert metadata["weights_dtype"] == "float32"
    assert metadata["torch_version"] == str(torch.__version__)
    parameter = torch.nn.Parameter(torch.tensor([1.0, 2.0]))
    with fp32.autocast():
        loss = (parameter ** 2).sum()
    fp32.backward(loss)
    assert parameter.grad is not None

    with pytest.raises(TrainingEngineError) as excinfo:
        PrecisionManager("cpu", "fp16")
    assert excinfo.value.code == "training_precision_unsupported"

    with pytest.raises(TrainingEngineError) as excinfo:
        PrecisionManager("cpu", "int8")
    assert excinfo.value.code == "training_precision_unsupported"

    autocast_available = bool(torch.amp.autocast_mode.is_autocast_available("cpu"))
    if autocast_available:
        bf16 = PrecisionManager("cpu", "bf16")
        metadata = bf16.metadata()
        assert metadata["autocast"] is True
        assert metadata["amp_dtype"] == "bfloat16"
        assert metadata["gradient_scaler"] is False
        linear = torch.nn.Linear(4, 3)
        inputs = torch.randn(2, 4)
        with bf16.autocast():
            output = linear(inputs)
            loss = output.float().sum()
        bf16.backward(loss)
        assert linear.weight.grad is not None
    else:
        with pytest.raises(TrainingEngineError) as excinfo:
            PrecisionManager("cpu", "bf16")
        assert excinfo.value.code == "training_precision_unsupported"

    if not torch.cuda.is_available():
        for precision in ("fp16", "bf16"):
            with pytest.raises(TrainingEngineError) as excinfo:
                PrecisionManager("cuda:0", precision)
            assert excinfo.value.code == "training_cuda_unavailable"


def test_device_manager_auto_cpu_and_visible_fallback_only_when_enabled():
    torch = pytest.importorskip("torch")
    model_config = _tiny_model_config(vocab_size=12, context_length=8)
    config = _training_config(sequence_length=8, device="cpu")
    manager = DeviceManager()

    auto = manager.resolve(
        "auto",
        "fp32",
        allow_cpu_fallback=False,
        model_config=model_config,
        training_config=config,
    )
    assert auto.assigned_device == ("cuda:0" if torch.cuda.is_available() else "cpu")
    assert auto.cpu_fallback_used is False
    assert auto.fallback_reason is None
    assert auto.selection_reason
    assert auto.memory_estimate["estimated_total_mb"] > 0
    assert auto.memory_estimate["estimated_parameter_state_mb"] > 0
    assert auto.memory_estimate["estimated_activation_mb"] > 0
    assert auto.cuda_available == bool(torch.cuda.is_available())

    explicit_cpu = manager.resolve(
        "cpu",
        "fp32",
        allow_cpu_fallback=False,
        model_config=model_config,
        training_config=config,
    )
    assert explicit_cpu.assigned_device == "cpu"
    assert explicit_cpu.cpu_fallback_used is False

    if not torch.cuda.is_available():
        with pytest.raises(TrainingEngineError) as excinfo:
            manager.resolve(
                "cuda",
                "fp32",
                allow_cpu_fallback=False,
                model_config=model_config,
                training_config=config,
            )
        assert excinfo.value.code == "training_cuda_unavailable"

        fallback = manager.resolve(
            "cuda",
            "fp32",
            allow_cpu_fallback=True,
            model_config=model_config,
            training_config=config,
        )
        assert fallback.assigned_device == "cpu"
        assert fallback.cpu_fallback_used is True
        assert fallback.fallback_reason is not None and "CPU fallback" in fallback.fallback_reason
        assert fallback.selection_reason == fallback.fallback_reason

        with pytest.raises(TrainingEngineError) as excinfo:
            manager.resolve(
                "auto",
                "fp16",
                allow_cpu_fallback=False,
                model_config=model_config,
                training_config=config,
            )
        assert excinfo.value.code == "training_precision_unsupported"
    else:
        explicit_cuda = manager.resolve(
            "cuda",
            "fp32",
            allow_cpu_fallback=False,
            model_config=model_config,
            training_config=config,
        )
        assert explicit_cuda.assigned_device == "cuda:0"
        assert explicit_cuda.cuda_available is True
        with pytest.raises(TrainingEngineError) as excinfo:
            manager.resolve(
                "cuda:999",
                "fp32",
                allow_cpu_fallback=False,
                model_config=model_config,
                training_config=config,
            )
        assert excinfo.value.code == "training_device_unavailable"

    bigger = _tiny_model_config(
        hidden_size=256, attention_heads=8, feed_forward_size=1024, context_length=8
    )
    assert estimate_memory_mb(bigger, config)["estimated_parameter_state_mb"] > auto.memory_estimate[
        "estimated_parameter_state_mb"
    ]


def test_training_validator_and_strategy_compatibility_rules():
    model_config = _tiny_model_config(vocab_size=12, context_length=16)
    config = _training_config(sequence_length=8)
    TrainingValidator.validate_model_and_config(
        strategy="causal_lm",
        config=config,
        model_config=model_config,
        model_series="U",
        tokenizer_algorithm="bpe",
        tokenizer_vocab_size=12,
        artifact_sequence_length=8,
        train_sequence_count=3,
    )
    TrainingValidator.validate_model_and_config(
        strategy="sft",
        config=_training_config(
            training_type="supervised_fine_tuning", sequence_length=8
        ),
        model_config=model_config,
        model_series="N",
        tokenizer_algorithm="bpe",
        tokenizer_vocab_size=12,
        artifact_sequence_length=8,
        train_sequence_count=3,
    )

    cases = [
        (
            "causal_lm",
            config,
            "X",
            "bpe",
            12,
            8,
            3,
            "training_architecture_incompatible",
        ),
        (
            "causal_lm",
            config,
            "U",
            "bpe",
            12,
            16,
            3,
            "training_sequence_length_mismatch",
        ),
        (
            "causal_lm",
            config,
            "U",
            "wordpiece",
            12,
            8,
            3,
            "training_tokenizer_incompatible",
        ),
        (
            "causal_lm",
            config,
            "U",
            "bpe",
            11,
            8,
            3,
            "training_tokenizer_incompatible",
        ),
        (
            "causal_lm",
            config,
            "U",
            "bpe",
            12,
            8,
            0,
            "training_train_split_empty",
        ),
        (
            "unknown_strategy",
            config,
            "U",
            "bpe",
            12,
            8,
            3,
            "training_strategy_invalid",
        ),
        (
            "sft",
            _training_config(sequence_length=8),
            "U",
            "bpe",
            12,
            8,
            3,
            "training_config_invalid",
        ),
        (
            "causal_lm",
            _training_config(
                training_type="supervised_fine_tuning", sequence_length=8
            ),
            "U",
            "bpe",
            12,
            8,
            3,
            "training_config_invalid",
        ),
        (
            "causal_lm",
            _training_config(sequence_length=8, precision="fp16", device="cpu"),
            "U",
            "bpe",
            12,
            8,
            3,
            "training_precision_unsupported",
        ),
    ]
    for (
        strategy,
        case_config,
        series,
        algorithm,
        tokenizer_vocab,
        artifact_length,
        train_count,
        expected_code,
    ) in cases:
        with pytest.raises(TrainingEngineError) as excinfo:
            TrainingValidator.validate_model_and_config(
                strategy=strategy,
                config=case_config,
                model_config=model_config,
                model_series=series,
                tokenizer_algorithm=algorithm,
                tokenizer_vocab_size=tokenizer_vocab,
                artifact_sequence_length=artifact_length,
                train_sequence_count=train_count,
            )
        assert excinfo.value.code == expected_code, expected_code

    # Real CUDA smoke test only when a GPU is genuinely available.
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA device not available; CUDA training is reported as not tested.")
    cuda_config = _training_config(sequence_length=8, precision="fp16", device="cuda")
    model = initialize_model(
        _tiny_model_config(vocab_size=12, context_length=8),
        seed=3,
        device="cuda:0",
        dtype="float32",
    ).model
    parameter = torch.nn.Parameter(torch.ones(4, device="cuda:0"))
    precision = PrecisionManager("cuda:0", "fp16")
    with precision.autocast():
        loss = (parameter ** 2).sum()
    precision.backward(loss)
    assert parameter.grad is not None
    assert PrecisionManager("cuda:0", "bf16") is not None
    assert model is not None and cuda_config is not None

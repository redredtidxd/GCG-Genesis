"""Genuine tiny uNexus-like fixture builder for M7 tests. Not a test module."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import torch
from safetensors.torch import save_file
from tokenizers import Tokenizer as HfTokenizer
from tokenizers import decoders, models, pre_tokenizers, trainers

SAMPLE_TEXTS = [
    "hola mundo genesis es un proyecto de modelos de lenguaje",
    "hello world genesis is a language model project",
    "el tren llega a la estacion temprano",
    "the train arrives at the station early",
] * 8
SAMPLE_TEST = "Hola mundo uNexus genesis"


def build_real_tokenizer(vocab_size: int = 256) -> tuple[bytes, int, int]:
    tokenizer = HfTokenizer(models.BPE(unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=vocab_size,
        min_frequency=2,
        special_tokens=["[PAD]", "[UNK]", "[BOS]", "[EOS]"],
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    tokenizer.train_from_iterator(SAMPLE_TEXTS, trainer=trainer)
    vocab = tokenizer.get_vocab_size()
    return tokenizer.to_str().encode("utf-8"), vocab, len(tokenizer.encode(SAMPLE_TEST).ids)


def small_config(vocab_size: int, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "project_identifier": "ON-U-FIXTURE-001",
        "model_identifier": "ON-U-FIXTURE-001",
        "architecture": "decoder_only_transformer",
        "num_layers": 2,
        "hidden_size": 32,
        "attention_heads": 4,
        "feed_forward_size": 64,
        "activation": "swiglu",
        "positional_encoding": "rope",
        "norm": "rmsnorm",
        "context_length": 32,
        "vocab_size": vocab_size,
        "tie_embeddings": True,
        "bias": False,
        "dropout": 0.0,
        "tokenizer": {"kind": "bpe", "vocab_size": vocab_size},
    }
    config.update(overrides)
    return config


def documented_config() -> dict[str, Any]:
    return {
        "project_identifier": "ON-U-001",
        "model_identifier": "ON-U-001",
        "architecture": "decoder_only_transformer",
        "num_layers": 8,
        "hidden_size": 512,
        "attention_heads": 8,
        "feed_forward_size": 1408,
        "activation": "swiglu",
        "positional_encoding": "rope",
        "norm": "rmsnorm",
        "context_length": 2048,
        "vocab_size": 16000,
        "tie_embeddings": True,
        "bias": False,
        "dropout": 0.0,
        "tokenizer": {"kind": "bpe", "vocab_size": 16000},
    }


def expected_shapes(config: dict[str, Any]) -> dict[str, list[int]]:
    d = int(config["hidden_size"])
    layers = int(config["num_layers"])
    vocab = int(config["vocab_size"])
    heads = int(config["attention_heads"])
    kv_heads = int(config.get("num_kv_heads") or heads)
    kv_dim = (d // heads) * kv_heads
    ff = int(config["feed_forward_size"])
    shapes: dict[str, list[int]] = {"token_embeddings.weight": [vocab, d]}
    if config.get("positional_encoding") == "learned":
        shapes["position_embeddings.weight"] = [int(config["context_length"]), d]
    for index in range(layers):
        prefix = f"layers.{index}"
        shapes[f"{prefix}.norm1.weight"] = [d]
        shapes[f"{prefix}.norm2.weight"] = [d]
        if config.get("norm") == "layernorm":
            shapes[f"{prefix}.norm1.bias"] = [d]
            shapes[f"{prefix}.norm2.bias"] = [d]
        shapes[f"{prefix}.attn.q_proj.weight"] = [d, d]
        shapes[f"{prefix}.attn.k_proj.weight"] = [kv_dim, d]
        shapes[f"{prefix}.attn.v_proj.weight"] = [kv_dim, d]
        shapes[f"{prefix}.attn.o_proj.weight"] = [d, d]
        if config.get("activation", "swiglu") == "swiglu":
            shapes[f"{prefix}.mlp.gate_proj.weight"] = [ff, d]
            shapes[f"{prefix}.mlp.up_proj.weight"] = [ff, d]
            shapes[f"{prefix}.mlp.down_proj.weight"] = [d, ff]
        else:
            shapes[f"{prefix}.mlp.fc1.weight"] = [ff, d]
            shapes[f"{prefix}.mlp.fc2.weight"] = [d, ff]
        if config.get("bias"):
            shapes[f"{prefix}.attn.q_proj.bias"] = [d]
            shapes[f"{prefix}.attn.k_proj.bias"] = [kv_dim]
            shapes[f"{prefix}.attn.v_proj.bias"] = [kv_dim]
            shapes[f"{prefix}.attn.o_proj.bias"] = [d]
            if config.get("activation", "swiglu") == "swiglu":
                shapes[f"{prefix}.mlp.gate_proj.bias"] = [ff]
                shapes[f"{prefix}.mlp.up_proj.bias"] = [ff]
                shapes[f"{prefix}.mlp.down_proj.bias"] = [d]
            else:
                shapes[f"{prefix}.mlp.fc1.bias"] = [ff]
                shapes[f"{prefix}.mlp.fc2.bias"] = [d]
    shapes["final_norm.weight"] = [d]
    if config.get("norm") == "layernorm":
        shapes["final_norm.bias"] = [d]
    if not config.get("tie_embeddings", True):
        shapes["lm_head.weight"] = [vocab, d]
    return shapes


def make_weights(config: dict[str, Any], *, seed: int = 7, include_tied_head: bool = True) -> dict[str, torch.Tensor]:
    generator = torch.Generator().manual_seed(seed)
    weights: dict[str, torch.Tensor] = {}
    for name, shape in expected_shapes(config).items():
        weights[name] = torch.randn(shape, generator=generator, dtype=torch.float32) * 0.02
    if config.get("tie_embeddings", True) and include_tied_head:
        weights["lm_head.weight"] = weights["token_embeddings.weight"].clone()
    return weights


def write_training_config(path: Path, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "training_type": "pretraining",
        "optimizer": "adamw",
        "learning_rate": 0.001,
        "min_learning_rate": 0.0001,
        "lr_schedule": "cosine",
        "warmup_steps": 1,
        "max_steps": 10,
        "weight_decay": 0.01,
        "beta1": 0.9,
        "beta2": 0.95,
        "gradient_clip_norm": 1.0,
        "micro_batch_size": 2,
        "gradient_accumulation_steps": 2,
        "sequence_length": 16,
        "precision": "fp32",
        "seed": 42,
        "eval_interval_steps": 2,
        "checkpoint_interval_steps": 2,
        "max_runtime_minutes": 60,
        "device": "cpu",
        "allow_cpu_fallback": False,
        "max_epochs": 2,
        "logging_interval_steps": 1,
    }
    payload.update(overrides)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def write_training_history(path: Path, *, steps: int = 2, tokens: int = 512, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "run_name": "unexus-fixture-pretrain",
        "run_id": "unexus-fixture-run-001",
        "status": "completed",
        "started_at": "2025-11-01T10:00:00Z",
        "finished_at": "2025-11-01T11:00:00Z",
        "duration_seconds": 3600.0,
        "steps": steps,
        "tokens_seen": tokens,
        "precision": "fp32",
        "batch_size": 2,
        "micro_batch_size": 2,
        "gradient_accumulation_steps": 2,
        "sequence_length": 16,
        "dataset_references": ["data/train.jsonl"],
        "learning_rate": 0.001,
        "throughput_tokens_per_second": 123.5,
        "train_loss": 1.8,
        "validation_loss": 1.9,
        "best_validation_loss": 1.9,
        "metrics": [
            {"step": 1, "epoch": 0, "split": "train", "loss": 2.0, "learning_rate": 0.001, "tokens_processed": 256, "tokens_per_second": 120.0, "timestamp": "2025-11-01T10:30:00Z"},
            {"step": 1, "epoch": 0, "split": "validation", "loss": 2.1, "tokens_processed": 256, "timestamp": "2025-11-01T10:31:00Z"},
            {"step": 2, "epoch": 1, "split": "train", "loss": 1.8, "learning_rate": 0.0009, "tokens_processed": 512, "tokens_per_second": 123.5, "timestamp": "2025-11-01T10:59:00Z"},
            {"step": 2, "epoch": 1, "split": "validation", "loss": 1.9, "tokens_processed": 512, "timestamp": "2025-11-01T11:00:00Z"},
        ],
        "checkpoint_history": [
            {"path": "checkpoints/latest.json", "step": 2, "checkpoint_type": "full"},
            {"path": "checkpoints/best.json", "step": 2, "checkpoint_type": "weights_only"},
        ],
        "best_checkpoint": "checkpoints/best.json",
        "latest_checkpoint": "checkpoints/latest.json",
    }
    payload.update(overrides)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def build_full_safe_state(config: dict[str, Any], weights: dict[str, torch.Tensor], *, step: int = 2, epoch: int = 1, tokens: int = 512) -> tuple[dict[str, Any], dict[str, torch.Tensor]]:
    """Create a safe typed-source state with real optimizer moments and RNG tensor."""

    state_tensors: dict[str, torch.Tensor] = {}
    optimizer_groups: list[dict[str, Any]] = []
    param_names = [name for name in weights if name != "lm_head.weight"]
    optimizer_states: dict[str, Any] = {}
    for index, name in enumerate(param_names):
        tensor = weights[name]
        optimizer_states[str(index)] = {
            "step": {"__tensor__": f"optimizer.step.{index}"},
            "exp_avg": {"__tensor__": f"optimizer.exp_avg.{index}"},
            "exp_avg_sq": {"__tensor__": f"optimizer.exp_avg_sq.{index}"},
        }
        state_tensors[f"optimizer.step.{index}"] = torch.tensor(float(step), dtype=torch.float32)
        state_tensors[f"optimizer.exp_avg.{index}"] = torch.zeros_like(tensor)
        state_tensors[f"optimizer.exp_avg_sq.{index}"] = torch.zeros_like(tensor)
    optimizer_groups.append(
        {
            "params": list(range(len(param_names))),
            "lr": 0.001,
            "betas": [0.9, 0.95],
            "eps": 1e-8,
            "weight_decay": 0.01,
            "amsgrad": False,
        }
    )
    generator = torch.Generator().manual_seed(11)
    state_tensors["rng.torch"] = torch.randint(0, 255, (5056,), generator=generator, dtype=torch.uint8)
    raw_state = {
        "step": step,
        "epoch": epoch,
        "tokens_processed": tokens,
        "optimizer_state": {"state": optimizer_states, "param_groups": optimizer_groups},
        "scheduler_state": {"last_epoch": step, "base_lrs": [0.001], "_step_count": step + 1},
        "scaler_state": None,
        "rng_state": {
            "torch": {"__tensor__": "rng.torch"},
            "python": {"__tuple__": [3, [1, 2, 3], None]},
            "cuda": [],
            "numpy": None,
        },
        "progress": {
            "step": step,
            "epoch": epoch,
            "tokens_processed": tokens,
            "train_loss": 1.8,
            "validation_loss": 1.9,
            "best_validation_loss": 1.9,
            "learning_rate": 0.0009,
            "grad_norm": 0.5,
            "last_metric_step": step,
            "last_validation_step": step,
            "last_checkpoint_step": step,
            "dataset_cursor": {
                "split": "train",
                "epoch": epoch,
                "sequence_position": 0,
                "train_sequence_count": 1,
                "batch_size": 2,
                "deterministic_ordering": "artifact-line-offset-order",
                "artifact_sha256": "0" * 64,
            },
            "gradient_accumulation": {
                "configured_steps": 2,
                "micro_steps_done": 0,
                "safe_boundary": True,
            },
            "metrics": [],
        },
        "metadata": {"source": "unexus-fixture"},
    }
    return raw_state, state_tensors


def build_fixture(root: Path, *, include_tokenizer: bool = True, include_weights: bool = True, include_checkpoints: bool = True, include_history: bool = True, include_config: bool = True) -> dict[str, Any]:
    """Create a temporary uNexus-like directory with genuine serialized artifacts."""

    root.mkdir(parents=True, exist_ok=True)
    tokenizer_bytes, vocab, sample_tokens = build_real_tokenizer()
    config = small_config(vocab)
    if include_config:
        (root / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    if include_tokenizer:
        tok_dir = root / "tokenizer"
        tok_dir.mkdir(exist_ok=True)
        (tok_dir / "tokenizer.json").write_bytes(tokenizer_bytes)
    # Dataset with genuine train/validation/test splits.
    data_dir = root / "data"
    data_dir.mkdir(exist_ok=True)
    train_lines = [
        json.dumps({"text": text, "split": "train"})
        for text in [
            "hola mundo genesis modelo de lenguaje",
            "hello world genesis language model",
            "el tren llega a la estacion",
            "the train arrives at the station",
            "texto adicional para el conjunto de entrenamiento",
            "additional text for the training set",
        ]
    ]
    val_lines = [
        json.dumps({"text": "validacion de texto en espanol", "split": "validation"}),
        json.dumps({"text": "validation text in english", "split": "validation"}),
    ]
    test_lines = [
        json.dumps({"text": "prueba final del modelo", "split": "test"}),
        json.dumps({"text": "final model test", "split": "test"}),
    ]
    (data_dir / "train.jsonl").write_text("\n".join(train_lines) + "\n", encoding="utf-8")
    (data_dir / "validation.jsonl").write_text("\n".join(val_lines) + "\n", encoding="utf-8")
    (data_dir / "test.jsonl").write_text("\n".join(test_lines) + "\n", encoding="utf-8")
    (root / "dataset_metadata.json").write_text(
        json.dumps(
            {
                "datasets": [
                    {
                        "identifier": "unexus-corpus",
                        "name": "uNexus fixture corpus",
                        "version": "v1",
                        "text_field": "text",
                        "splits": {
                            "train": "data/train.jsonl",
                            "validation": "data/validation.jsonl",
                            "test": "data/test.jsonl",
                        },
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    weights = make_weights(config)
    if include_weights:
        weights_dir = root / "weights"
        weights_dir.mkdir(exist_ok=True)
        save_file(weights, str(weights_dir / "model.safetensors"))
    write_training_config(root / "training_config.json")
    if include_history:
        write_training_history(root / "training_history.json")
    if include_checkpoints and include_weights:
        ckpt_dir = root / "checkpoints"
        ckpt_dir.mkdir(exist_ok=True)
        raw_state, state_tensors = build_full_safe_state(config, weights)
        (ckpt_dir / "full_state.json").write_text(json.dumps(raw_state, indent=2), encoding="utf-8")
        save_file(state_tensors, str(ckpt_dir / "full_state_tensors.safetensors"))
        (ckpt_dir / "latest.json").write_text(
            json.dumps(
                {
                    "checkpoint_type": "full",
                    "trigger": "latest",
                    "step": 2,
                    "epoch": 1,
                    "tokens_processed": 512,
                    "train_loss": 1.8,
                    "validation_loss": 1.9,
                    "best_validation_loss": 1.9,
                    "weights": "../weights/model.safetensors",
                    "state": "full_state.json",
                    "state_tensors": "full_state_tensors.safetensors",
                    "created_at": "2025-11-01T11:00:00Z",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (ckpt_dir / "best.json").write_text(
            json.dumps(
                {
                    "checkpoint_type": "weights_only",
                    "trigger": "best",
                    "step": 2,
                    "epoch": 1,
                    "tokens_processed": 512,
                    "train_loss": 1.8,
                    "validation_loss": 1.9,
                    "best_validation_loss": 1.9,
                    "weights": "../weights/model.safetensors",
                    "created_at": "2025-11-01T10:55:00Z",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    (root / "README.md").write_text("Synthetic genuine fixture for M7 importer tests. Never actual ON-U-001 files.\n", encoding="utf-8")
    return {
        "config": config,
        "vocab": vocab,
        "tokenizer_bytes": tokenizer_bytes,
        "sample_tokens": sample_tokens,
        "weights": weights,
        "weights_path": root / "weights" / "model.safetensors",
        "path": root,
    }


def snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    import hashlib

    result: dict[str, tuple[int, str]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            result[path.relative_to(root).as_posix()] = (path.stat().st_size, digest)
    return result

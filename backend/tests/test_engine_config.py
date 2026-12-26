import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.engine.config import (
    TrainingConfig,
    compatibility_errors,
    config_hash,
    validate_for_model,
)
from app.schemas.model import ModelConfig
from tests.helpers import make_model_config


def make_training_config(**overrides) -> dict:
    payload = {
        "training_type": "pretraining",
        "optimizer": "adamw",
        "learning_rate": 3e-4,
        "min_learning_rate": 3e-5,
        "lr_schedule": "cosine",
        "warmup_steps": 200,
        "max_steps": 5000,
        "weight_decay": 0.1,
        "gradient_clip_norm": 1.0,
        "micro_batch_size": 12,
        "gradient_accumulation_steps": 4,
        "sequence_length": 1024,
        "precision": "bf16",
        "seed": 42,
        "eval_interval_steps": 100,
        "checkpoint_interval_steps": 500,
        "max_runtime_minutes": 240,
    }
    payload.update(overrides)
    return payload


def make_nexus_model_config(**overrides) -> ModelConfig:
    payload = make_model_config(
        hidden_size=512,
        num_layers=8,
        attention_heads=8,
        feed_forward_size=2048,
        context_length=2048,
        vocab_size=16000,
        tokenizer={"kind": "bpe", "vocab_size": 16000},
        positional_encoding="rope",
        norm="rmsnorm",
        activation="swiglu",
    )
    payload.update(overrides)
    return ModelConfig(**payload)


def test_training_config_batch_math_matches_unexus_setup():
    config = TrainingConfig(**make_training_config())
    assert config.effective_batch_size == 48
    assert config.tokens_per_step == 49_152
    dumped = config.model_dump()
    assert dumped["micro_batch_size"] == 12
    assert dumped["gradient_accumulation_steps"] == 4
    assert dumped["sequence_length"] == 1024
    assert dumped["max_steps"] == 5000


def test_training_config_rejects_unknown_fields_and_bad_values():
    with pytest.raises(ValidationError) as extra:
        TrainingConfig(**make_training_config(), hidden_magic=True)
    assert "hidden_magic" in str(extra.value)

    for override in (
        {"learning_rate": 0.0},
        {"max_steps": 0},
        {"micro_batch_size": 0},
        {"sequence_length": 0},
        {"precision": "int4"},
        {"optimizer": "sgd"},
        {"training_type": "rlhf"},
        {"seed": -1},
        {"checkpoint_interval_steps": 0},
    ):
        with pytest.raises(ValidationError):
            TrainingConfig(**make_training_config(**override))


def test_training_config_cross_field_rules():
    with pytest.raises(ValidationError) as warmup:
        TrainingConfig(**make_training_config(warmup_steps=5001, max_steps=5000))
    assert "warmup_steps" in str(warmup.value)

    with pytest.raises(ValidationError) as schedule:
        TrainingConfig(
            **make_training_config(learning_rate=1e-4, min_learning_rate=2e-4)
        )
    assert "min_learning_rate" in str(schedule.value)

    # Boundary values are valid: min equals peak, warmup equals max steps.
    config = TrainingConfig(
        **make_training_config(
            learning_rate=1e-4,
            min_learning_rate=1e-4,
            warmup_steps=5000,
            max_steps=5000,
        )
    )
    assert config.warmup_steps == config.max_steps


def test_sequence_length_must_fit_model_context():
    model_config = make_nexus_model_config()
    good = TrainingConfig(**make_training_config(sequence_length=2048))
    assert compatibility_errors(good, model_config) == []
    assert validate_for_model(good, model_config) is good

    bad = TrainingConfig(**make_training_config(sequence_length=2049))
    errors = compatibility_errors(bad, model_config)
    assert errors == [
        {
            "field": "sequence_length",
            "message": "sequence_length cannot exceed the model context_length (2048).",
        }
    ]

    with pytest.raises(AppError) as raised:
        validate_for_model(bad, model_config)
    assert raised.value.status_code == 422
    assert raised.value.code == "training_config_invalid"
    assert raised.value.fields == errors


def test_config_hash_is_stable_and_sensitive():
    model_config = make_nexus_model_config()
    config = TrainingConfig(**make_training_config())
    first = config_hash(config, model_config)
    assert len(first) == 64
    assert first == config_hash(TrainingConfig(**make_training_config()), model_config)

    different_seed = TrainingConfig(**make_training_config(seed=43))
    assert config_hash(different_seed, model_config) != first

    different_model = make_nexus_model_config(num_layers=10)
    assert config_hash(config, different_model) != first

    # Equivalent model configs built in a different field order share one hash.
    reordered = ModelConfig(**dict(reversed(list(make_nexus_model_config().model_dump().items()))))
    assert config_hash(TrainingConfig(**make_training_config()), reordered) == first

"""Training configuration contract and provenance hash.

Phase 3, Milestone 0. This module is pure Python and Pydantic: it does not import
PyTorch, touch the database, or execute training. The API, the worker, and the
engine will validate the same contract before any job is queued or started.
"""

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.errors import AppError, field_error
from app.schemas.model import ModelConfig

TrainingType = Literal[
    "pretraining",
    "continued_pretraining",
    "supervised_fine_tuning",
    "experimental",
]
OptimizerKind = Literal["adamw"]
LrSchedule = Literal["cosine", "linear", "constant"]
Precision = Literal["fp32", "fp16", "bf16"]

TRAINING_CONFIG_FORMAT = "genesis.training.v1"


class TrainingConfig(BaseModel):
    """Strict training configuration. Unknown fields are rejected.

    Values are never silently changed. Device-dependent rules (for example, whether
    a compute provider supports FP16/BF16 or has enough memory) are checked later by
    the worker against reported provider capabilities.
    """

    model_config = ConfigDict(extra="forbid")

    training_type: TrainingType = "pretraining"
    optimizer: OptimizerKind = "adamw"
    learning_rate: float = Field(gt=0.0, le=1.0)
    min_learning_rate: float = Field(default=0.0, ge=0.0)
    lr_schedule: LrSchedule = "cosine"
    warmup_steps: int = Field(default=0, ge=0, le=10_000_000)
    max_steps: int = Field(ge=1, le=10_000_000)
    weight_decay: float = Field(default=0.0, ge=0.0, le=1.0)
    beta1: float = Field(default=0.9, ge=0.0, lt=1.0)
    beta2: float = Field(default=0.95, ge=0.0, lt=1.0)
    gradient_clip_norm: float = Field(default=1.0, ge=0.0, le=1000.0)
    micro_batch_size: int = Field(ge=1, le=4096)
    gradient_accumulation_steps: int = Field(default=1, ge=1, le=4096)
    sequence_length: int = Field(ge=1, le=1_048_576)
    precision: Precision = "fp32"
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    eval_interval_steps: int = Field(default=100, ge=1, le=10_000_000)
    checkpoint_interval_steps: int = Field(default=500, ge=1, le=10_000_000)
    max_runtime_minutes: int = Field(default=120, ge=1, le=43_200)
    # M4 execution controls. Defaults preserve the M0 contract.
    device: str = "auto"
    allow_cpu_fallback: bool = False
    max_epochs: int | None = Field(default=None, ge=1, le=1_000_000)
    logging_interval_steps: int = Field(default=10, ge=1, le=10_000_000)
    sft_completion_only: bool = True

    @field_validator("device")
    @classmethod
    def validate_device_name(cls, value: str) -> str:
        cleaned = value.strip().lower() if isinstance(value, str) else ""
        if not re.fullmatch(r"(auto|cpu|cuda(?::[0-9]{1,3})?)", cleaned):
            raise ValueError("device must be auto, cpu, cuda, or cuda:<index>.")
        return cleaned

    @model_validator(mode="after")
    def validate_schedule(self) -> "TrainingConfig":
        if self.min_learning_rate > self.learning_rate:
            raise ValueError("min_learning_rate cannot exceed learning_rate.")
        if self.warmup_steps > self.max_steps:
            raise ValueError("warmup_steps cannot exceed max_steps.")
        if self.sequence_length < 2:
            raise ValueError("sequence_length must be at least 2 for next-token training.")
        return self

    @property
    def effective_batch_size(self) -> int:
        return self.micro_batch_size * self.gradient_accumulation_steps

    @property
    def tokens_per_step(self) -> int:
        return self.effective_batch_size * self.sequence_length


def compatibility_errors(
    config: TrainingConfig, model_config: ModelConfig
) -> list[dict[str, str]]:
    """Return field errors for rules that depend on the selected model version."""

    errors: list[dict[str, str]] = []
    if config.sequence_length > model_config.context_length:
        errors.append(
            field_error(
                "sequence_length",
                f"sequence_length cannot exceed the model context_length "
                f"({model_config.context_length}).",
            )
        )
    return errors


def validate_for_model(
    config: TrainingConfig, model_config: ModelConfig
) -> TrainingConfig:
    """Raise a 422 API error when the configuration conflicts with the model."""

    errors = compatibility_errors(config, model_config)
    if errors:
        raise AppError(
            status_code=422,
            code="training_config_invalid",
            message="The training configuration is not compatible with the selected model version.",
            fields=errors,
        )
    return config


def config_hash(config: TrainingConfig, model_config: ModelConfig) -> str:
    """Stable SHA-256 of the model and training configuration.

    Checkpoints and imported runs record this hash so a resume can refuse a
    configuration that differs from the one used to produce the checkpoint.
    """

    payload = {
        "format": TRAINING_CONFIG_FORMAT,
        "model": model_config.model_dump(mode="json"),
        "training": config.model_dump(mode="json"),
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()

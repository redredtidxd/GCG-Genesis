"""Pydantic manifest for a Genesis checkpoint bundle."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.engine.checkpointing.registry import (
    CHECKPOINT_CONTRACT_VERSION,
    CHECKPOINT_FORMAT_VERSION,
    CHECKPOINT_TRIGGERS,
    CHECKPOINT_TYPES,
)

MANIFEST_FILE = "manifest.json"
MODEL_FILE = "model.safetensors"
STATE_FILE = "state.json"
STATE_TENSORS_FILE = "state_tensors.safetensors"

HEX64 = r"^[0-9a-f]{64}$"


class CheckpointFileInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    sha256: str = Field(pattern=HEX64)
    size_bytes: int = Field(ge=0)


class CheckpointManifest(BaseModel):
    """Self-describing metadata stored inside every checkpoint archive."""

    model_config = ConfigDict(extra="forbid")

    format_version: Literal["genesis.checkpoint.v1"] = CHECKPOINT_FORMAT_VERSION
    contract_version: Literal["genesis.training_state.v1"] = CHECKPOINT_CONTRACT_VERSION

    checkpoint_id: str = Field(min_length=8, max_length=64)
    owner_id: str = Field(min_length=1, max_length=64)
    project_id: str = Field(min_length=1, max_length=64)
    training_job_id: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=64)
    model_version_id: str = Field(min_length=1, max_length=64)

    checkpoint_type: Literal["full", "weights_only"]
    trigger: Literal["interval", "manual", "best", "final"]
    resumable: bool

    step: int = Field(ge=0)
    epoch: int = Field(ge=0)
    tokens_processed: int = Field(ge=0)
    created_at: datetime

    train_loss: float | None = None
    validation_loss: float | None = None
    best_validation_loss: float | None = None

    config_hash: str = Field(pattern=HEX64)
    strategy: str = Field(min_length=1, max_length=32)
    precision: Literal["fp32", "bf16", "fp16"]
    device: str = Field(min_length=1, max_length=32)
    architecture: str = Field(min_length=1, max_length=64)

    architecture_config: dict[str, Any]
    training_config: dict[str, Any]
    model_snapshot: dict[str, Any] = Field(default_factory=dict)
    dataset_snapshot: dict[str, Any] = Field(default_factory=dict)
    strategy_snapshot: dict[str, Any] = Field(default_factory=dict)

    dataset_version_id: str = Field(min_length=1, max_length=64)
    pipeline_run_id: str = Field(min_length=1, max_length=64)
    dataset_artifact_id: str = Field(min_length=1, max_length=64)
    dataset_artifact_sha256: str = Field(pattern=HEX64)
    tokenizer_id: str = Field(min_length=1, max_length=64)
    tokenizer_version: str = Field(min_length=1, max_length=64)
    tokenizer_algorithm: str = Field(min_length=1, max_length=32)
    tokenizer_vocab_size: int = Field(ge=2)
    tokenizer_artifact_sha256: str = Field(pattern=HEX64)

    progress: dict[str, Any] = Field(default_factory=dict)
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    rng_components: dict[str, bool] = Field(default_factory=dict)

    files: dict[str, CheckpointFileInfo]

    @field_validator("checkpoint_type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        if value not in CHECKPOINT_TYPES:
            raise ValueError("Unsupported checkpoint type.")
        return value

    @field_validator("trigger")
    @classmethod
    def validate_trigger(cls, value: str) -> str:
        if value not in CHECKPOINT_TRIGGERS:
            raise ValueError("Unsupported checkpoint trigger.")
        return value

    @field_validator("files")
    @classmethod
    def validate_files(cls, value: dict[str, CheckpointFileInfo]) -> dict[str, CheckpointFileInfo]:
        if not value:
            raise ValueError("Manifest must list at least the model weights file.")
        for name, info in value.items():
            if info.name != name:
                raise ValueError("Manifest file key does not match its file entry name.")
            if name == MANIFEST_FILE:
                raise ValueError("The manifest must not list itself as a payload file.")
        return value

    def canonical_json(self) -> str:
        import json

        return json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

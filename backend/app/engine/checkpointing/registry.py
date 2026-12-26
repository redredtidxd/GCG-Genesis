"""Checkpoint format registry: types, triggers, versions, safe archive members."""

from __future__ import annotations

from typing import Any

CHECKPOINT_FORMAT_VERSION = "genesis.checkpoint.v1"
CHECKPOINT_MEDIA_TYPE = "application/vnd.genesis.checkpoint+zip"
CHECKPOINT_EXTENSION = ".gckpt"
CHECKPOINT_CONTRACT_VERSION = "genesis.training_state.v1"

CHECKPOINT_TYPES = ("full", "weights_only")
CHECKPOINT_TRIGGERS = ("interval", "manual", "best", "final")
VERIFICATION_STATUSES = ("pending", "verified", "failed")

ALLOWED_ARCHIVE_MEMBERS = (
    "manifest.json",
    "model.safetensors",
    "state.json",
    "state_tensors.safetensors",
)


class CheckpointRegistry:
    """Single source of truth for checkpoint kinds and their file contracts."""

    format_version = CHECKPOINT_FORMAT_VERSION
    contract_version = CHECKPOINT_CONTRACT_VERSION
    media_type = CHECKPOINT_MEDIA_TYPE
    extension = CHECKPOINT_EXTENSION
    types = CHECKPOINT_TYPES
    triggers = CHECKPOINT_TRIGGERS
    allowed_members = ALLOWED_ARCHIVE_MEMBERS

    @classmethod
    def is_type(cls, value: object) -> bool:
        return isinstance(value, str) and value in cls.types

    @classmethod
    def is_trigger(cls, value: object) -> bool:
        return isinstance(value, str) and value in cls.triggers

    @classmethod
    def resumable(cls, checkpoint_type: str) -> bool:
        return checkpoint_type == "full"

    @classmethod
    def required_payload_files(cls, checkpoint_type: str) -> tuple[str, ...]:
        if checkpoint_type == "full":
            return ("model.safetensors", "state.json")
        if checkpoint_type == "weights_only":
            return ("model.safetensors",)
        raise ValueError(f"Unknown checkpoint type '{checkpoint_type}'.")

    @classmethod
    def allowed_payload_files(cls, checkpoint_type: str) -> tuple[str, ...]:
        if checkpoint_type == "full":
            return ("model.safetensors", "state.json", "state_tensors.safetensors")
        if checkpoint_type == "weights_only":
            return ("model.safetensors",)
        raise ValueError(f"Unknown checkpoint type '{checkpoint_type}'.")

    @classmethod
    def describe(cls) -> dict[str, Any]:
        return {
            "format_version": cls.format_version,
            "contract_version": cls.contract_version,
            "types": list(cls.types),
            "triggers": list(cls.triggers),
        }

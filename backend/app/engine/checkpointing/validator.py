"""Checkpoint integrity verification and compatibility assessment (no torch)."""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.engine.checkpointing.manifest import (
    MANIFEST_FILE,
    MODEL_FILE,
    STATE_FILE,
    STATE_TENSORS_FILE,
    CheckpointManifest,
)
from app.engine.checkpointing.registry import (
    CHECKPOINT_CONTRACT_VERSION,
    CHECKPOINT_FORMAT_VERSION,
    CheckpointRegistry,
)
from app.engine.checkpointing.storage import CheckpointStorage, CheckpointStorageError

MAX_SAFETENSORS_HEADER = 100_000_000
MAX_MANIFEST_BYTES = 8_000_000
MAX_STATE_JSON_BYTES = 256_000_000


@dataclass
class CheckpointValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    manifest: dict[str, Any] | None = None
    manifest_hash: str | None = None

    @property
    def error(self) -> str | None:
        return "; ".join(self.errors)[:300] if self.errors else None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_safetensors_structure(data: bytes) -> str | None:
    """Parse a safetensors header without executing or unpickling anything."""

    if len(data) < 8:
        return "Safetensors file is too short."
    (header_len,) = struct.unpack("<Q", data[:8])
    if header_len == 0 or header_len > MAX_SAFETENSORS_HEADER or 8 + header_len > len(data):
        return "Safetensors header length is invalid."
    try:
        header = json.loads(data[8 : 8 + header_len].decode("utf-8"))
    except Exception:
        return "Safetensors header is not valid UTF-8 JSON."
    if not isinstance(header, dict):
        return "Safetensors header must be an object."
    data_len = len(data)
    tensor_count = 0
    for name, info in header.items():
        if name == "__metadata__":
            if not isinstance(info, dict):
                return "Safetensors metadata is invalid."
            continue
        if not isinstance(info, dict):
            return "Safetensors tensor entry is invalid."
        dtype = info.get("dtype")
        shape = info.get("shape")
        offsets = info.get("data_offsets")
        if (
            not isinstance(dtype, str)
            or not isinstance(shape, list)
            or not all(isinstance(dim, int) and dim >= 0 for dim in shape)
            or not isinstance(offsets, list)
            or len(offsets) != 2
            or not all(isinstance(item, int) for item in offsets)
        ):
            return "Safetensors tensor metadata is invalid."
        start, end = offsets
        if start < 0 or end < start or 8 + header_len + end > data_len:
            return "Safetensors tensor offsets are out of range."
        tensor_count += 1
    if tensor_count == 0:
        return "Safetensors file contains no tensors."
    return None


class CheckpointValidator:
    """Integrity checks for a complete .gckpt archive and compatibility checks."""

    def __init__(self, storage: CheckpointStorage | None = None) -> None:
        self.storage = storage

    def verify_bundle(
        self,
        path: Path,
        *,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
        expected_manifest_hash: str | None = None,
        expected_fields: dict[str, Any] | None = None,
    ) -> CheckpointValidationResult:
        errors: list[str] = []
        path = Path(path)
        if not path.is_file():
            return CheckpointValidationResult(
                ok=False, errors=["Checkpoint bundle file is missing from storage."]
            )
        size = path.stat().st_size
        if expected_size_bytes is not None and size != expected_size_bytes:
            errors.append("Checkpoint bundle size does not match its recorded size.")
        digest = CheckpointStorage.file_sha256(path)
        if expected_sha256 is not None and digest != expected_sha256:
            errors.append("Checkpoint bundle SHA-256 does not match its recorded checksum.")
        try:
            members = (self.storage or _storage_for(path)).read_members(path)
        except CheckpointStorageError as exc:
            errors.append(exc.message)
            return CheckpointValidationResult(ok=False, errors=errors)
        if "manifest.json" not in members:
            errors.append("Checkpoint manifest.json is missing.")
            return CheckpointValidationResult(ok=False, errors=errors)
        manifest_bytes = members["manifest.json"]
        if len(manifest_bytes) > MAX_MANIFEST_BYTES:
            errors.append("Checkpoint manifest is too large.")
            return CheckpointValidationResult(ok=False, errors=errors)
        manifest_hash = _sha256(manifest_bytes)
        if expected_manifest_hash is not None and manifest_hash != expected_manifest_hash:
            errors.append("Checkpoint manifest hash does not match its recorded hash.")
        try:
            manifest_data = json.loads(manifest_bytes.decode("utf-8"))
            manifest = CheckpointManifest.model_validate(manifest_data)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError):
            errors.append("Checkpoint manifest is not valid or does not match the manifest schema.")
            return CheckpointValidationResult(ok=False, errors=errors, manifest_hash=manifest_hash)

        if manifest.format_version != CHECKPOINT_FORMAT_VERSION:
            errors.append("Checkpoint format version is not supported.")
        if manifest.contract_version != CHECKPOINT_CONTRACT_VERSION:
            errors.append("Checkpoint training-state contract version is not supported.")
        if manifest.resumable != (manifest.checkpoint_type == "full"):
            errors.append("Checkpoint resumable flag does not match its checkpoint type.")
        required = CheckpointRegistry.required_payload_files(manifest.checkpoint_type)
        allowed = set(CheckpointRegistry.allowed_payload_files(manifest.checkpoint_type))
        listed = set(manifest.files)
        for name in required:
            if name not in listed:
                errors.append(f"Manifest is missing the required file entry '{name}'.")
        for name in listed - allowed:
            errors.append(f"Manifest lists a file not allowed for this checkpoint type: '{name}'.")
        expected_archive = listed | {MANIFEST_FILE}
        actual_archive = set(members)
        for name in sorted(expected_archive - actual_archive):
            errors.append(f"Checkpoint archive is missing file '{name}'.")
        for name in sorted(actual_archive - expected_archive):
            errors.append(f"Checkpoint archive contains unexpected file '{name}'.")
        for name, info in manifest.files.items():
            if name not in allowed:
                continue
            data = members.get(name)
            if data is None:
                continue
            if len(data) != info.size_bytes:
                errors.append(f"File '{name}' size does not match the manifest.")
            if _sha256(data) != info.sha256:
                errors.append(f"File '{name}' SHA-256 does not match the manifest.")
            if name == MODEL_FILE:
                problem = validate_safetensors_structure(data)
                if problem:
                    errors.append(f"Model weights: {problem}")
            elif name == STATE_TENSORS_FILE:
                problem = validate_safetensors_structure(data)
                if problem:
                    errors.append(f"State tensors: {problem}")
            elif name == STATE_FILE:
                if len(data) > MAX_STATE_JSON_BYTES:
                    errors.append("Training state JSON is too large.")
                else:
                    try:
                        state_payload = json.loads(data.decode("utf-8"))
                    except Exception:
                        errors.append("Training state JSON is not valid UTF-8 JSON.")
                    else:
                        if not isinstance(state_payload, dict):
                            errors.append("Training state JSON is not an object.")
                        else:
                            for key in (
                                "contract_version",
                                "job_id",
                                "config_hash",
                                "step",
                                "epoch",
                                "optimizer_state",
                                "scheduler_state",
                                "rng_state",
                                "progress",
                            ):
                                if key not in state_payload:
                                    errors.append(
                                        f"Training state is missing required field '{key}'."
                                    )
                            if state_payload.get("contract_version") != CHECKPOINT_CONTRACT_VERSION:
                                errors.append("Training state contract version is not supported.")
        if manifest.checkpoint_type == "weights_only" and any(
            name in members for name in (STATE_FILE, STATE_TENSORS_FILE)
        ):
            errors.append("Weights-only checkpoint must not contain training state files.")
        if expected_fields:
            for key, expected in expected_fields.items():
                if getattr(manifest, key, None) != expected:
                    errors.append(f"Checkpoint manifest field '{key}' does not match its database record.")
        return CheckpointValidationResult(
            ok=not errors,
            errors=errors,
            manifest=manifest.model_dump(mode="json") if not errors else manifest.model_dump(mode="json"),
            manifest_hash=manifest_hash,
        )

    @staticmethod
    def assess_compatibility(
        manifest: dict[str, Any], target: dict[str, Any], *, mode: str
    ) -> tuple[list[str], list[str]]:
        """Return ``(blockers, warnings)`` for full resume or weights-only loading.

        This function is pure and does not read files. It compares the manifest
        against immutable target job/model/dataset/tokenizer references prepared
        by the caller from owner-scoped database rows.
        """

        blockers: list[str] = []
        warnings: list[str] = []
        checkpoint_type = manifest.get("checkpoint_type")
        if checkpoint_type not in CheckpointRegistry.types:
            return ["Checkpoint type is not supported."], warnings

        if manifest.get("format_version") != CHECKPOINT_FORMAT_VERSION:
            blockers.append("Checkpoint format version is not supported.")
        if manifest.get("contract_version") != CHECKPOINT_CONTRACT_VERSION:
            blockers.append("Checkpoint training-state contract version is not supported.")

        if mode == "full":
            if checkpoint_type != "full":
                blockers.append(
                    "Only a full resumable checkpoint can resume training; weights-only checkpoints "
                    "do not store optimizer, scheduler, RNG, or dataset cursor state."
                )
            if manifest.get("resumable") is not True:
                blockers.append("Checkpoint is marked as not resumable.")
            source_status = target.get("source_job_status")
            if source_status is not None and source_status not in (
                "completed",
                "failed",
                "cancelled",
                "interrupted",
            ):
                blockers.append(
                    "The source training job is still active or queued. Wait for it to stop before a full resume."
                )
            max_steps = target.get("max_steps")
            if isinstance(max_steps, int) and int(manifest.get("step", 0)) >= max_steps:
                blockers.append(
                    "The checkpoint has already reached the source training job's max_steps and cannot be resumed further."
                )

        if mode not in ("full", "weights_only"):
            return ["Resume mode is not supported."], warnings

        manifest_arch = manifest.get("architecture")
        target_arch = target.get("architecture")
        if target_arch is not None and manifest_arch != target_arch:
            blockers.append(
                f"Model architecture mismatch: checkpoint uses '{manifest_arch}', target uses '{target_arch}'."
            )

        manifest_model = manifest.get("architecture_config") or {}
        target_model = target.get("model_config") or {}
        if isinstance(manifest_model, dict) and isinstance(target_model, dict):
            manifest_shapes = {k: v for k, v in manifest_model.items() if k != "tokenizer"}
            target_shapes = {k: v for k, v in target_model.items() if k != "tokenizer"}
            if manifest_shapes != target_shapes and manifest_arch == target_arch:
                blockers.append(
                    "Model architecture or weight-shape configuration differs from the checkpoint."
                )
            manifest_tokenizer_cfg = manifest_model.get("tokenizer") or {}
            target_tokenizer_cfg = target_model.get("tokenizer") or {}
            if manifest_tokenizer_cfg != target_tokenizer_cfg:
                blockers.append(
                    "Model tokenizer configuration differs from the checkpoint's tokenizer configuration."
                )

        if mode == "full":
            if target.get("model_version_id") != manifest.get("model_version_id"):
                blockers.append("Checkpoint model version does not match the target training job.")
            if target.get("strategy") != manifest.get("strategy"):
                blockers.append(
                    f"Training strategy mismatch: checkpoint uses '{manifest.get('strategy')}', "
                    f"target uses '{target.get('strategy')}'."
                )
            if target.get("dataset_version_id") and target.get("dataset_version_id") != manifest.get(
                "dataset_version_id"
            ):
                blockers.append("Dataset version differs from the checkpoint's dataset version.")
            if target.get("pipeline_run_id") and target.get("pipeline_run_id") != manifest.get(
                "pipeline_run_id"
            ):
                blockers.append("Dataset pipeline run differs from the checkpoint's pipeline run.")
            if target.get("dataset_artifact_sha256") and target.get(
                "dataset_artifact_sha256"
            ) != manifest.get("dataset_artifact_sha256"):
                blockers.append("Dataset pipeline artifact checksum differs from the checkpoint.")
            if target.get("tokenizer_id") and target.get("tokenizer_id") != manifest.get(
                "tokenizer_id"
            ):
                blockers.append("Tokenizer version differs from the checkpoint's tokenizer.")
            if target.get("tokenizer_artifact_sha256") and target.get(
                "tokenizer_artifact_sha256"
            ) != manifest.get("tokenizer_artifact_sha256"):
                blockers.append("Tokenizer artifact checksum differs from the checkpoint.")
            if target.get("tokenizer_algorithm") and target.get(
                "tokenizer_algorithm"
            ) != manifest.get("tokenizer_algorithm"):
                blockers.append("Tokenizer algorithm differs from the checkpoint's tokenizer.")
            if target.get("tokenizer_vocab_size") is not None and int(
                target.get("tokenizer_vocab_size")
            ) != int(manifest.get("tokenizer_vocab_size", 0)):
                blockers.append("Tokenizer vocabulary size differs from the checkpoint's tokenizer.")
            if target.get("precision") and target.get("precision") != manifest.get("precision"):
                blockers.append("Training precision differs from the checkpoint's precision.")
            if target.get("config_hash") and target.get("config_hash") != manifest.get("config_hash"):
                blockers.append(
                    "Training configuration (optimizer, scheduler, learning rate, seed, limits, or "
                    "device) differs from the checkpoint configuration."
                )
            if target.get("training_config") and isinstance(manifest.get("training_config"), dict):
                source_training = manifest["training_config"]
                target_training = target["training_config"]
                for key, label in (
                    ("optimizer", "Optimizer"),
                    ("lr_schedule", "Learning-rate schedule"),
                    ("learning_rate", "Learning rate"),
                    ("warmup_steps", "Warmup steps"),
                    ("micro_batch_size", "Micro-batch size"),
                    ("gradient_accumulation_steps", "Gradient accumulation"),
                ):
                    if source_training.get(key) != target_training.get(key):
                        text = f"{label} differs from the checkpoint configuration."
                        if text not in blockers and not any(
                            "Training configuration (" in item for item in blockers
                        ):
                            blockers.append(text)
        else:
            warnings.append(
                "Weights-only loading restores model weights only. Optimizer, scheduler, gradient "
                "scaler, RNG states, dataset cursor, and training progress are not restored; training "
                "restarts from step 0 with a fresh optimizer and scheduler."
            )
            if checkpoint_type == "weights_only":
                warnings.append(
                    "This is a weights-only checkpoint. It cannot resume training or restore training progress."
                )
            if target.get("training_config") and isinstance(manifest.get("training_config"), dict):
                source_training = manifest["training_config"]
                target_training = target["training_config"]
                changed = [
                    key
                    for key in ("optimizer", "lr_schedule", "learning_rate", "max_steps", "seed")
                    if source_training.get(key) != target_training.get(key)
                ]
                if changed:
                    warnings.append(
                        "The selected training configuration differs from the checkpoint's configuration ("
                        + ", ".join(changed)
                        + "); a fresh training run will start from step 0."
                    )
            if target.get("strategy") and manifest.get("strategy") != target.get("strategy"):
                warnings.append(
                    f"Training strategy changes from '{manifest.get('strategy')}' to "
                    f"'{target.get('strategy')}'; weights are loaded into the new strategy."
                )
            if target.get("dataset_version_id") and target.get(
                "dataset_version_id"
            ) != manifest.get("dataset_version_id"):
                warnings.append(
                    "The target dataset differs from the checkpoint's dataset; training starts from the beginning of the target dataset."
                )
            if target.get("tokenizer_id") and target.get("tokenizer_id") != manifest.get("tokenizer_id"):
                blockers.append("Tokenizer version differs from the checkpoint's tokenizer.")
            if target.get("tokenizer_artifact_sha256") and target.get(
                "tokenizer_artifact_sha256"
            ) != manifest.get("tokenizer_artifact_sha256"):
                blockers.append("Tokenizer artifact checksum differs from the checkpoint.")
            if target.get("tokenizer_algorithm") and target.get(
                "tokenizer_algorithm"
            ) != manifest.get("tokenizer_algorithm"):
                blockers.append("Tokenizer algorithm differs from the checkpoint's tokenizer.")
            if target.get("tokenizer_vocab_size") is not None and int(
                target.get("tokenizer_vocab_size")
            ) != int(manifest.get("tokenizer_vocab_size", 0)):
                blockers.append("Tokenizer vocabulary size differs from the checkpoint's tokenizer.")
            if target.get("source_job_status") not in (None, "completed", "failed", "cancelled", "interrupted"):
                warnings.append(
                    "The source training job is still active; this weights snapshot is from an in-progress run."
                )
        # Deduplicate while preserving order.
        blockers = list(dict.fromkeys(blockers))
        warnings = list(dict.fromkeys(warnings))
        return blockers, warnings


def _storage_for(path: Path) -> CheckpointStorage:
    # Validator only needs bounded ZIP member reading; use the archive's parent
    # directory as an isolated root when no explicit storage was supplied.
    return CheckpointStorage(path.resolve().parent)

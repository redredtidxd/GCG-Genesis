"""Checkpoint descriptor discovery, safe state inspection, and M5 encoding helpers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from app.core.errors import AppError
from app.engine.checkpointing.registry import CHECKPOINT_TRIGGERS
from app.importer.scanner import SourceAccess

TENSOR_MARKER = "__tensor__"
TUPLE_MARKER = "__tuple__"
GENESIS_TAG = "__genesis_type__"


def _iso_or_none(value: Any) -> str | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            parsed = datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat()
        except ValueError:
            return None
    return None


def _resolve_relative(base_file: str, value: str) -> str:
    text = value.replace("\\", "/").strip()
    if not text or text.startswith("/") or (len(text) > 1 and text[1] == ":"):
        raise AppError(422, "unsafe_source_path", "Checkpoint metadata references an absolute or empty path.")
    base = PurePosixPath(base_file).parent
    candidate = (base / text).as_posix() if str(base) not in ("", ".") else text
    parts: list[str] = []
    for part in PurePosixPath(candidate).parts:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise AppError(422, "unsafe_source_path", "Checkpoint metadata path escapes the source directory.")
            parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def _map_trigger(value: Any) -> tuple[str, str | None]:
    raw = str(value or "manual").strip().lower()
    if raw in CHECKPOINT_TRIGGERS:
        return raw, None
    if raw in ("latest", "last", "end"):
        return "final", f"Source checkpoint trigger '{raw}' was mapped explicitly to Genesis trigger 'final'."
    if raw in ("best_validation",):
        return "best", f"Source checkpoint trigger '{raw}' was mapped explicitly to Genesis trigger 'best'."
    return "manual", f"Unknown checkpoint trigger '{raw}' was mapped explicitly to Genesis trigger 'manual'."


def analyze_checkpoint_descriptors(access: SourceAccess, inventory: list[dict[str, Any]]) -> dict[str, Any]:
    from app.importer.scanner import update_inventory

    inventory_map = {item["relative_path"]: item for item in inventory}
    descriptors_meta = [item for item in inventory if item.get("file_type") == "checkpoint_metadata"]
    descriptors: list[dict[str, Any]] = []
    warnings: list[str] = []
    for meta_item in descriptors_meta:
        rel = meta_item["relative_path"]
        try:
            payload = json.loads(access.read_bytes(rel).decode("utf-8"))
        except (AppError, UnicodeDecodeError, json.JSONDecodeError):
            message = "The checkpoint metadata file is not valid UTF-8 JSON."
            warnings.append(f"{rel}: {message}")
            update_inventory(inventory, rel, compatibility="Incompatible", verification_status="failed", add_issues=[message])
            continue
        if not isinstance(payload, dict):
            update_inventory(
                inventory, rel, compatibility="Incompatible", verification_status="failed",
                add_issues=["The checkpoint metadata must be a JSON object."],
            )
            continue
        entry: dict[str, Any] = {
            "descriptor_path": rel,
            "descriptor_sha256": meta_item.get("sha256"),
            "issues": [],
            "warnings": [],
        }
        checkpoint_type = str(payload.get("checkpoint_type") or payload.get("type") or "").strip().lower()
        if checkpoint_type not in ("full", "weights_only"):
            # Infer weights_only only when no state is declared; otherwise report invalid.
            checkpoint_type = "weights_only" if not (payload.get("state") or payload.get("state_file")) else "full"
            entry["warnings"].append(
                "Checkpoint type was not declared; inferred from the presence of a safe state file."
            )
        trigger, trigger_note = _map_trigger(payload.get("trigger") or payload.get("kind"))
        if trigger_note:
            entry["warnings"].append(trigger_note)
        entry["checkpoint_type"] = checkpoint_type
        entry["trigger"] = trigger
        for field in ("step", "epoch", "tokens_processed"):
            value = payload.get(field, 0 if field != "step" else None)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                entry["issues"].append(f"Checkpoint metadata field '{field}' must be a non-negative integer.")
            else:
                entry[field] = value
        for field in ("train_loss", "validation_loss", "best_validation_loss"):
            value = payload.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[field] = float(value)
            elif value is not None:
                entry["warnings"].append(f"Checkpoint metadata field '{field}' is not numeric and was not imported.")
        entry["created_at"] = _iso_or_none(payload.get("created_at") or payload.get("timestamp"))
        weights_value = payload.get("weights") or payload.get("weights_file")
        state_value = payload.get("state") or payload.get("state_file")
        state_tensors_value = payload.get("state_tensors") or payload.get("state_tensors_file")
        entry["weights"] = None
        entry["state"] = None
        entry["state_tensors"] = None
        for key, raw_value in (("weights", weights_value), ("state", state_value), ("state_tensors", state_tensors_value)):
            if raw_value is None:
                continue
            if not isinstance(raw_value, str):
                entry["issues"].append(f"Checkpoint metadata field '{key}' must be a relative path string.")
                continue
            try:
                resolved = _resolve_relative(rel, raw_value)
            except AppError as exc:
                entry["issues"].append(exc.message)
                continue
            item = inventory_map.get(resolved)
            if item is None:
                entry["issues"].append(f"Referenced checkpoint {key} file '{raw_value[:120]}' was not found in the source.")
                continue
            if key == "weights" and item.get("file_type") not in ("model_weights", "checkpoint"):
                entry["issues"].append("Checkpoint weights must reference a model weights file or checkpoint file.")
                continue
            if key in ("state", "state_tensors") and item.get("extension") not in (".json", ".safetensors"):
                entry["issues"].append("Checkpoint training state must use safe JSON and/or safetensors files.")
                continue
            entry[key] = resolved
            if key == "state":
                update_inventory(inventory, resolved, file_type="checkpoint_state")
            elif key == "state_tensors":
                update_inventory(inventory, resolved, file_type="checkpoint_state_tensors")
        if not entry.get("weights") and not entry["issues"]:
            # Fall back to a co-located single safetensors file when not stated.
            siblings = [
                item["relative_path"]
                for item in inventory
                if item.get("file_type") == "model_weights"
                and PurePosixPath(item["relative_path"]).parent == PurePosixPath(rel).parent
            ]
            if len(siblings) == 1:
                entry["weights"] = siblings[0]
                entry["warnings"].append(
                    "Checkpoint metadata did not name a weights file; the only co-located safetensors file was used."
                )
        if entry.get("state") and not entry.get("state_tensors"):
            entry["warnings"].append(
                "Full training state declares no state_tensors.safetensors file; optimizer/RNG tensor values cannot be recovered."
            )
        if entry.get("state") is None and checkpoint_type == "full":
            entry["warnings"].append(
                "Checkpoint declares full type but has no safe training-state file; only its weights can be imported as weights-only."
            )
        entry["compatibility"] = "Unverified"
        if entry["issues"]:
            entry["status"] = "incomplete"
            entry["compatibility"] = "Incompatible"
        elif not entry["weights"]:
            entry["status"] = "missing_weights"
            entry["compatibility"] = "Incompatible"
            entry["issues"].append("No model weights file is associated with this checkpoint descriptor.")
        else:
            entry["status"] = "described"
        descriptors.append(entry)
        update_inventory(
            inventory,
            rel,
            compatibility=entry["compatibility"],
            verification_status="failed" if entry["issues"] else "checksum_verified",
            add_issues=entry["issues"],
            metadata={**dict(meta_item.get("metadata") or {}), "descriptor_status": entry["status"]},
        )
    return {"descriptors": descriptors, "warnings": warnings}


def inspect_safe_state_files(
    access: SourceAccess,
    state_path: str | None,
    state_tensors_path: str | None,
) -> dict[str, Any]:
    """Validate safe checkpoint state JSON and optional safetensors tensors."""

    result: dict[str, Any] = {
        "available": False,
        "valid": False,
        "resumable": False,
        "issues": [],
        "warnings": [],
        "state": None,
        "tensor_infos": {},
        "tensor_count": 0,
        "tensor_refs": 0,
    }
    if not state_path:
        result["issues"].append("No safe training-state JSON file was provided.")
        return result
    try:
        raw_state = json.loads(access.read_bytes(state_path).decode("utf-8"))
    except (AppError, UnicodeDecodeError, json.JSONDecodeError):
        result["issues"].append("The checkpoint training-state file is not valid UTF-8 JSON.")
        return result
    if not isinstance(raw_state, dict):
        result["issues"].append("The checkpoint training-state JSON must be an object.")
        return result
    tensor_infos: dict[str, dict[str, Any]] = {}
    if state_tensors_path:
        from app.importer.weights import inspect_safetensors_access

        observed = inspect_safetensors_access(access, state_tensors_path)
        if not observed.get("valid"):
            result["issues"].extend(observed.get("issues", ["The state tensors safetensors file is invalid."]))
            return result
        tensor_infos = observed.get("tensors", {})
        result["tensor_count"] = len(tensor_infos)
        result["tensor_infos"] = tensor_infos
    # Walk state recursively to validate tensor references and detect unsupported markers.
    refs: list[str] = []
    unsupported = False

    def walk(value: Any) -> None:
        nonlocal unsupported
        if isinstance(value, dict):
            if TENSOR_MARKER in value:
                ref = value.get(TENSOR_MARKER)
                if not isinstance(ref, str) or len(value) != 1:
                    unsupported = True
                    return
                refs.append(ref)
                return
            if value.get(GENESIS_TAG):
                unsupported = True
                return
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(raw_state)
    if unsupported:
        result["issues"].append("The training state uses an unsupported or malformed tensor marker.")
        return result
    missing_refs = [ref for ref in refs if ref not in tensor_infos]
    if missing_refs:
        result["issues"].append(
            "The training state references tensors that are missing from state_tensors.safetensors: "
            + ", ".join(missing_refs[:8])
        )
        return result
    result["tensor_refs"] = len(refs)
    result["state"] = raw_state
    result["available"] = True
    required = ("step", "epoch", "tokens_processed", "optimizer_state", "scheduler_state", "rng_state", "progress")
    missing_fields = [field for field in required if field not in raw_state]
    if missing_fields:
        result["issues"].append(
            "The training state is missing required field(s): " + ", ".join(missing_fields) + ". It remains non-resumable."
        )
        return result
    if any(
        isinstance(raw_state[field], bool) or not isinstance(raw_state[field], int) or raw_state[field] < 0
        for field in ("step", "epoch", "tokens_processed")
    ):
        result["issues"].append("The training state step, epoch, or tokens_processed value is invalid.")
        return result
    optimizer_state = raw_state.get("optimizer_state")
    scheduler_state = raw_state.get("scheduler_state")
    rng_state = raw_state.get("rng_state")
    progress = raw_state.get("progress")
    if not isinstance(optimizer_state, dict) or not isinstance(optimizer_state.get("state"), dict) or not optimizer_state.get("state"):
        result["issues"].append("The training state has no recoverable optimizer parameter state.")
        return result
    if not isinstance(optimizer_state.get("param_groups"), list) or not optimizer_state.get("param_groups"):
        result["issues"].append("The training state has no optimizer param_groups.")
        return result
    if not isinstance(scheduler_state, dict) or not scheduler_state:
        result["issues"].append("The training state has no scheduler state.")
        return result
    if not isinstance(rng_state, dict) or not rng_state:
        result["issues"].append("The training state has no RNG state.")
        return result
    if not isinstance(progress, dict):
        result["issues"].append("The training state has no progress object.")
        return result
    cursor = progress.get("dataset_cursor")
    accumulation = progress.get("gradient_accumulation")
    if not isinstance(cursor, dict):
        result["issues"].append("The training state has no dataset cursor and cannot resume safely.")
        return result
    if (
        not isinstance(accumulation, dict)
        or accumulation.get("safe_boundary") is not True
        or int(accumulation.get("micro_steps_done", 1)) != 0
    ):
        result["issues"].append("The training state is not at a safe optimizer-step boundary.")
        return result
    # Full resumability requires real optimizer moments and RNG tensors, not scalar placeholders.
    optimizer_state_blob = json.dumps(optimizer_state)
    if TENSOR_MARKER not in optimizer_state_blob:
        result["issues"].append(
            "Optimizer state contains no tensor moments; this is metadata only and is not treated as a full resumable optimizer state."
        )
        return result
    if "torch" not in rng_state or not isinstance(rng_state.get("torch"), dict) or TENSOR_MARKER not in rng_state["torch"]:
        result["issues"].append("RNG state is missing its torch tensor state.")
        return result
    # step/epoch must agree with the descriptor later; here we require progress shape.
    if int(progress.get("step", raw_state["step"])) != raw_state["step"] or int(progress.get("epoch", raw_state["epoch"])) != raw_state["epoch"]:
        result["issues"].append("Training state progress does not match its step/epoch fields.")
        return result
    result["valid"] = True
    result["resumable"] = True
    return result


def _encode_nested(value: Any, tensor_infos: dict[str, dict[str, Any]]) -> Any:
    from app.importer.checkpoints import TENSOR_MARKER, TUPLE_MARKER

    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, list):
        return [_encode_nested(item, tensor_infos) for item in value]
    if isinstance(value, dict):
        if set(value.keys()) == {TENSOR_MARKER}:
            key = value.get(TENSOR_MARKER)
            if not isinstance(key, str) or key not in tensor_infos:
                raise ValueError("Training state references a missing tensor.")
            info = tensor_infos[key]
            return {
                GENESIS_TAG: "tensor",
                "key": key,
                "dtype": str(info.get("dtype", "")),
                "shape": list(info.get("shape", [])),
            }
        if set(value.keys()) == {TUPLE_MARKER}:
            items = value.get(TUPLE_MARKER)
            if not isinstance(items, list):
                raise ValueError("Training state tuple marker must contain a list.")
            return {GENESIS_TAG: "tuple", "items": [_encode_nested(item, tensor_infos) for item in items]}
        return {
            GENESIS_TAG: "dict",
            "items": [
                [_encode_nested(key, tensor_infos), _encode_nested(item, tensor_infos)]
                for key, item in value.items()
            ],
        }
    raise ValueError("Training state contains an unsupported JSON value.")


def build_genesis_state_payload(
    raw_state: dict[str, Any],
    tensor_infos: dict[str, dict[str, Any]],
    *,
    job_id: str,
    config_hash: str,
) -> dict[str, Any]:
    """Convert a validated safe source state into the M5 typed JSON contract."""

    return {
        "contract_version": "genesis.training_state.v1",
        "job_id": job_id,
        "config_hash": config_hash,
        "step": raw_state["step"],
        "epoch": raw_state["epoch"],
        "tokens_processed": raw_state["tokens_processed"],
        "optimizer_state": _encode_nested(raw_state["optimizer_state"], tensor_infos),
        "scheduler_state": _encode_nested(raw_state["scheduler_state"], tensor_infos),
        "scaler_state": _encode_nested(raw_state.get("scaler_state"), tensor_infos),
        "rng_state": _encode_nested(raw_state["rng_state"], tensor_infos),
        "progress": _encode_nested(raw_state["progress"], tensor_infos),
        "metadata": _encode_nested(
            {
                **(raw_state.get("metadata") if isinstance(raw_state.get("metadata"), dict) else {}),
                "imported_historical": True,
                "genesis_executed": False,
                "source_origin": "imported_safe_training_state",
            },
            tensor_infos,
        ),
    }

"""Tokenizer, training configuration, and training-history inspection."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError
from app.engine.config import TrainingConfig
from app.importer.constants import IMPORTER_VERSION, UNEXUS_PROFILE
from app.importer.scanner import SourceAccess

UNEXUS_LANGUAGES_NOTE = (
    "The documented Spanish/English corpus is expected metadata only and cannot be verified from tokenizer.json alone."
)


def _iso_or_none(value: Any) -> str | None:
    if value is None:
        return None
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


def analyze_tokenizer(access: SourceAccess, inventory: list[dict[str, Any]]) -> tuple[dict[str, Any], bytes | None]:
    from app.importer.scanner import update_inventory

    candidates = [item for item in inventory if item.get("file_type") == "tokenizer"]
    result: dict[str, Any] = {
        "available": False,
        "status": "unavailable",
        "compatibility": "Unverified",
        "files": [item["relative_path"] for item in candidates],
        "issues": [],
        "warnings": [],
        "documented_profile": {
            "algorithm": UNEXUS_PROFILE["tokenizer_algorithm"],
            "vocab_size": UNEXUS_PROFILE["tokenizer_vocab_size"],
            "languages": ["es", "en"],
        },
        "languages_verified": False,
        "notes": [UNEXUS_LANGUAGES_NOTE],
    }
    if not candidates:
        result["issues"].append("No tokenizer.json was discovered in the source directory.")
        return result, None
    settings = get_settings()
    chosen: dict[str, Any] | None = None
    chosen_bytes: bytes | None = None
    for item in candidates:
        rel = item["relative_path"]
        try:
            data = access.read_bytes(rel, max_bytes=settings.max_tokenizer_file_bytes)
        except AppError as exc:
            result["issues"].append(f"{rel}: {exc.message}")
            update_inventory(
                inventory, rel, compatibility="Incompatible", verification_status="failed", add_issues=[exc.message]
            )
            continue
        try:
            payload = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = None
        try:
            from app.engine.tokenizers import get_adapter

            adapter = get_adapter("bpe")
            imported = adapter.validate_import(data, max_bytes=settings.max_tokenizer_file_bytes)
        except Exception as exc:
            message = getattr(exc, "message", None) or str(exc)
            # Keep messages safe and free of stack traces.
            first_line = str(message).strip().splitlines()[0][:300]
            result["issues"].append(f"{rel}: {first_line}")
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=[first_line],
            )
            continue
        # Real encode/decode test with the actual artifact.
        sample = "Hola mundo uNexus genesis"
        encode_error = None
        inspection = None
        try:
            inspection = adapter.inspect(data, sample)
        except Exception as exc:
            encode_error = str(getattr(exc, "message", None) or exc)[:300]
        token_ids = list(getattr(inspection, "token_ids", []) or [])
        decoded = getattr(inspection, "decoded", "") if inspection is not None else ""
        pieces = list(getattr(inspection, "pieces", []) or [])
        normalized_in = re.sub(r"\s+", "", sample).lower()
        normalized_out = re.sub(r"\s+", "", decoded).lower()
        roundtrip_ok = bool(token_ids) and bool(decoded) and normalized_in == normalized_out
        exact_roundtrip = decoded == sample
        encode_decode = {
            "sample": sample,
            "token_ids": token_ids,
            "pieces": pieces[:64],
            "token_count": len(token_ids),
            "decoded": decoded,
            "roundtrip_ok_ignoring_whitespace_case": roundtrip_ok,
            "exact_roundtrip": exact_roundtrip,
            "error": encode_error,
            "verified": bool(token_ids) and bool(decoded) and encode_error is None,
        }
        raw_sections = {}
        if isinstance(payload, dict):
            raw_sections = {
                "normalizer": payload.get("normalizer"),
                "pre_tokenizer": payload.get("pre_tokenizer"),
                "post_processor": payload.get("post_processor"),
                "decoder": payload.get("decoder"),
                "truncation": payload.get("truncation"),
                "padding": payload.get("padding"),
                "added_tokens": payload.get("added_tokens"),
                "model_type": (payload.get("model") or {}).get("type") if isinstance(payload.get("model"), dict) else None,
            }
        vocab_entries = len(imported.training_config.get("vocab_entries", [])) if isinstance(imported.training_config, dict) else 0
        entry = {
            "relative_path": rel,
            "sha256": item.get("sha256"),
            "size_bytes": item.get("size_bytes"),
            "algorithm": imported.algorithm,
            "declared_vocab_size": imported.vocab_size,
            "actual_vocab_size": imported.vocab_size,
            "special_tokens": list(imported.special_tokens),
            "normalization": dict(imported.normalization),
            "pre_tokenization": dict(imported.pre_tokenization),
            "decoder": dict(imported.decoder),
            "raw_sections": raw_sections,
            "engine": imported.engine,
            "engine_version": imported.engine_version,
            "training_config": dict(imported.training_config),
            "imported_warnings": list(imported.warnings),
            "encode_decode": encode_decode,
            "checksum_verified": bool(item.get("sha256")),
        }
        discrepancies: list[dict[str, Any]] = []
        warnings: list[str] = list(imported.warnings)
        issues: list[str] = []
        if imported.algorithm != UNEXUS_PROFILE["tokenizer_algorithm"]:
            discrepancies.append(
                {
                    "field": "algorithm",
                    "source_value": imported.algorithm,
                    "documented_value": UNEXUS_PROFILE["tokenizer_algorithm"],
                }
            )
        if imported.vocab_size != UNEXUS_PROFILE["tokenizer_vocab_size"]:
            discrepancies.append(
                {
                    "field": "vocab_size",
                    "source_value": imported.vocab_size,
                    "documented_value": UNEXUS_PROFILE["tokenizer_vocab_size"],
                }
            )
        if discrepancies:
            warnings.append(
                "Tokenizer differs from the documented uNexus profile in "
                + ", ".join(f"{item['field']} (source {item['source_value']}, documented {item['documented_value']})" for item in discrepancies)
                + "; the source artifact is preserved unchanged."
            )
        if encode_error:
            issues.append(f"Real encode/decode verification failed: {encode_error}")
        elif not encode_decode["verified"] or not roundtrip_ok:
            issues.append(
                "Real encode/decode verification did not produce a matching non-empty round trip; the tokenizer is unverified."
            )
        if not encode_decode["exact_roundtrip"] and roundtrip_ok:
            warnings.append(
                "Exact whitespace/case round trip differs from the sample; this is reported by the tokenizer's normalizer/decoder and no normalization was silently applied."
            )
        entry["discrepancies"] = discrepancies
        entry["warnings"] = warnings
        entry["issues"] = issues
        if encode_error or not encode_decode["verified"] or not roundtrip_ok:
            entry["compatibility"] = "Unverified"
            entry["verification_status"] = "failed"
        elif discrepancies or warnings:
            entry["compatibility"] = "Compatible with warnings"
            entry["verification_status"] = "verified"
        else:
            entry["compatibility"] = "Compatible"
            entry["verification_status"] = "verified"
        update_inventory(
            inventory,
            rel,
            compatibility=entry["compatibility"],
            verification_status=entry["verification_status"],
            add_issues=entry["issues"],
            metadata={
                **dict(item.get("metadata") or {}),
                "algorithm": imported.algorithm,
                "vocab_size": imported.vocab_size,
                "special_tokens": list(imported.special_tokens),
                "normalizer": dict(imported.normalization),
                "pre_tokenizer": dict(imported.pre_tokenization),
                "decoder": dict(imported.decoder),
            },
        )
        if chosen is None and entry["verification_status"] == "verified":
            chosen = entry
            chosen_bytes = data
            result.update(
                {
                    "available": True,
                    "status": "verified",
                    "compatibility": entry["compatibility"],
                    "algorithm": imported.algorithm,
                    "vocab_size": imported.vocab_size,
                    "actual_vocab_size": imported.vocab_size,
                    "special_tokens": list(imported.special_tokens),
                    "normalization": dict(imported.normalization),
                    "pre_tokenization": dict(imported.pre_tokenization),
                    "decoder": dict(imported.decoder),
                    "raw_sections": raw_sections,
                    "engine": imported.engine,
                    "engine_version": imported.engine_version,
                    "encode_decode": encode_decode,
                    "source_file": rel,
                    "source_sha256": item.get("sha256"),
                    "discrepancies": discrepancies,
                    "warnings": warnings,
                    "issues": issues,
                    "training_config": dict(imported.training_config),
                    "imported_warnings": list(imported.warnings),
                }
            )
        elif chosen is None:
            result.update(
                {
                    "status": "unverified",
                    "compatibility": entry["compatibility"],
                    "issues": issues,
                    "warnings": warnings,
                    "source_file": rel,
                    "source_sha256": item.get("sha256"),
                }
            )
    if chosen is None:
        result["available"] = False
        result["status"] = "incompatible"
        result["compatibility"] = "Incompatible"
        if not result["issues"]:
            result["issues"].append("No valid tokenizer artifact could be verified.")
    return result, chosen_bytes


TRAINING_FIELD_ALIASES = {
    "learning_rate": ("learning_rate", "lr"),
    "max_steps": ("max_steps", "steps", "total_steps"),
    "micro_batch_size": ("micro_batch_size", "batch_size", "train_batch_size"),
    "gradient_accumulation_steps": ("gradient_accumulation_steps", "grad_accum", "gradient_accumulation"),
    "sequence_length": ("sequence_length", "seq_len", "max_seq_len"),
    "min_learning_rate": ("min_learning_rate", "min_lr"),
    "lr_schedule": ("lr_schedule", "schedule", "scheduler", "lr_scheduler"),
    "scheduler": ("lr_schedule", "schedule", "scheduler", "lr_scheduler"),
    "warmup_steps": ("warmup_steps", "warmup"),
    "weight_decay": ("weight_decay", "wd"),
    "beta1": ("beta1", "adam_beta1"),
    "beta2": ("beta2", "adam_beta2"),
    "gradient_clip_norm": ("gradient_clip_norm", "grad_clip", "max_grad_norm"),
    "precision": ("precision", "dtype", "mixed_precision"),
    "seed": ("seed",),
    "eval_interval_steps": ("eval_interval_steps", "eval_interval", "eval_every"),
    "checkpoint_interval_steps": ("checkpoint_interval_steps", "save_interval", "checkpoint_interval"),
    "max_runtime_minutes": ("max_runtime_minutes",),
    "device": ("device",),
    "allow_cpu_fallback": ("allow_cpu_fallback",),
    "max_epochs": ("max_epochs", "epochs"),
    "logging_interval_steps": ("logging_interval_steps", "log_interval"),
    "training_type": ("training_type",),
    "optimizer": ("optimizer",),
}


def _first(mapping: dict[str, Any], names: tuple[str, ...]) -> tuple[bool, Any, str | None]:
    for name in names:
        if name in mapping:
            return True, mapping[name], name
    return False, None, None


def _nested_training_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    merged = dict(payload)
    for key in ("training", "train", "config"):
        nested = payload.get(key)
        if isinstance(nested, dict):
            for inner_key, value in nested.items():
                merged.setdefault(inner_key, value)
    return merged


def parse_training_config_payload(payload: dict[str, Any], source_file: str | None = None) -> dict[str, Any]:
    mapping = _nested_training_mapping(payload)
    supplied: dict[str, Any] = {}
    raw_keys: dict[str, str] = {}
    unknown_keys = sorted(
        key
        for key in payload.keys()
        if key not in {name for names in TRAINING_FIELD_ALIASES.values() for name in names}
        and key not in ("training", "train", "config", "model", "run_name", "run_id", "version", "name")
    )
    aliases = dict(TRAINING_FIELD_ALIASES)
    aliases["lr_schedule"] = ("lr_schedule", "schedule", "scheduler", "lr_scheduler")
    for field, names in aliases.items():
        present, value, raw_name = _first(mapping, names)
        if not present:
            continue
        raw_keys[field] = raw_name or field
        if field == "scheduler":
            continue
        if field == "lr_schedule" and isinstance(value, str):
            lowered = value.strip().lower()
            if "cos" in lowered:
                value = "cosine"
            elif "lin" in lowered:
                value = "linear"
            elif "const" in lowered:
                value = "constant"
        if field == "precision" and isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("float32", "fp32", "32"):
                value = "fp32"
            elif lowered in ("float16", "fp16", "16"):
                value = "fp16"
            elif lowered in ("bfloat16", "bf16"):
                value = "bf16"
        if field == "max_epochs" and value is None:
            continue
        supplied[field] = value
    defaults = {
        "training_type": "pretraining",
        "optimizer": "adamw",
        "lr_schedule": "cosine",
        "min_learning_rate": 0.0,
        "warmup_steps": 0,
        "weight_decay": 0.0,
        "beta1": 0.9,
        "beta2": 0.95,
        "gradient_clip_norm": 1.0,
        "gradient_accumulation_steps": 1,
        "precision": "fp32",
        "seed": 42,
        "eval_interval_steps": 100,
        "checkpoint_interval_steps": 500,
        "max_runtime_minutes": 120,
        "device": "auto",
        "allow_cpu_fallback": False,
        "max_epochs": None,
        "logging_interval_steps": 10,
        "sft_completion_only": True,
    }
    required = ("learning_rate", "max_steps", "micro_batch_size", "sequence_length")
    missing_required = [field for field in required if field not in supplied]
    defaults_applied: list[str] = []
    normalized_input: dict[str, Any] = {}
    for field, default in defaults.items():
        if field in supplied:
            normalized_input[field] = supplied[field]
        else:
            normalized_input[field] = default
            defaults_applied.append(field)
    for field in required:
        if field in supplied:
            normalized_input[field] = supplied[field]
    result: dict[str, Any] = {
        "available": True,
        "status": "unverified",
        "compatibility": "Unverified",
        "source_file": source_file,
        "original_config": payload,
        "raw_keys": raw_keys,
        "source_supplied_fields": sorted(supplied.keys()),
        "defaults_applied": defaults_applied,
        "missing_required_fields": missing_required,
        "ignored_unknown_fields": unknown_keys,
        "issues": [],
        "warnings": [],
        "normalized_config": None,
    }
    if unknown_keys:
        result["warnings"].append(
            "Unknown training configuration fields were ignored without modification: " + ", ".join(unknown_keys[:10])
        )
    if missing_required:
        result["issues"].append(
            "Training configuration is missing required field(s): " + ", ".join(missing_required)
        )
        result["status"] = "incomplete"
        result["compatibility"] = "Incompatible"
        return result
    try:
        config = TrainingConfig.model_validate(normalized_input)
    except Exception as exc:
        errors = getattr(exc, "errors", None)
        if callable(errors):
            messages = [
                f"{'.'.join(str(part) for part in item.get('loc', ()))}: {item.get('msg')}"
                for item in errors()
            ]
        else:
            messages = [str(exc)]
        result["status"] = "incompatible"
        result["compatibility"] = "Incompatible"
        result["issues"].extend(messages)
        return result
    result["normalized_config"] = config.model_dump(mode="json")
    result["config_hash_input"] = config.model_dump(mode="json")
    result["status"] = "verified"
    result["compatibility"] = "Compatible with warnings" if defaults_applied or unknown_keys else "Compatible"
    if defaults_applied:
        result["warnings"].append(
            "Optional training fields were not in the source and used explicit Genesis defaults: "
            + ", ".join(defaults_applied)
        )
    return result


def analyze_training_config(access: SourceAccess, inventory: list[dict[str, Any]]) -> dict[str, Any]:
    from app.importer.scanner import update_inventory

    candidates = [item for item in inventory if item.get("file_type") == "training_config"]
    result: dict[str, Any] = {
        "available": False,
        "status": "missing",
        "compatibility": "Unverified",
        "files": [item["relative_path"] for item in candidates],
        "issues": ["No training configuration was discovered."],
        "warnings": [],
    }
    if not candidates:
        return result
    for item in candidates:
        rel = item["relative_path"]
        try:
            payload = json.loads(access.read_bytes(rel).decode("utf-8"))
        except (AppError, UnicodeDecodeError, json.JSONDecodeError):
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=["The training configuration is not valid UTF-8 JSON."],
            )
            continue
        if not isinstance(payload, dict):
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=["The training configuration must be a JSON object."],
            )
            continue
        parsed = parse_training_config_payload(payload, rel)
        update_inventory(
            inventory,
            rel,
            compatibility=parsed["compatibility"],
            verification_status="verified" if parsed["status"] == "verified" else "failed",
            add_issues=parsed["issues"],
        )
        if parsed["status"] == "verified":
            return parsed
        result = parsed
        result["files"] = [item["relative_path"] for item in candidates]
    return result


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number


def _normalize_metric(item: Any, index: int) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(item, dict):
        return None, f"Metric entry {index} is not an object."
    step = _int_or_none(item.get("step"))
    loss = _float_or_none(item.get("loss"))
    if step is None or loss is None:
        return None, f"Metric entry {index} is missing a valid step or loss."
    split_raw = str(item.get("split") or item.get("kind") or "train").strip().lower()
    if split_raw in ("validation", "val", "valid", "eval"):
        kind = "validation"
    elif split_raw in ("train", "training"):
        kind = "train"
    else:
        return None, f"Metric entry {index} has an unsupported split/kind '{split_raw}'."
    epoch = _int_or_none(item.get("epoch"))
    metric = {
        "kind": kind,
        "step": step,
        "epoch": epoch if epoch is not None else 0,
        "loss": loss,
        "learning_rate": _float_or_none(item.get("learning_rate") if item.get("learning_rate") is not None else item.get("lr")),
        "grad_norm": _float_or_none(item.get("grad_norm")),
        "tokens_processed": _int_or_none(item.get("tokens_processed") if item.get("tokens_processed") is not None else item.get("tokens_seen")),
        "tokens_per_second": _float_or_none(item.get("tokens_per_second") if item.get("tokens_per_second") is not None else item.get("throughput")),
        "timestamp": _iso_or_none(item.get("timestamp") if item.get("timestamp") is not None else item.get("created_at")),
        "origin": "source_reported",
        "source_index": index,
    }
    return metric, None


def analyze_training_history(access: SourceAccess, inventory: list[dict[str, Any]]) -> dict[str, Any]:
    from app.importer.scanner import update_inventory

    candidates = [item for item in inventory if item.get("file_type") == "training_history"]
    result: dict[str, Any] = {
        "available": False,
        "status": "missing",
        "compatibility": "Unverified",
        "files": [item["relative_path"] for item in candidates],
        "issues": [],
        "warnings": [],
        "metrics": [],
        "metadata": {},
        "validation_metrics": [],
        "source_reported": True,
    }
    if not candidates:
        result["issues"].append("No training history or metrics file was discovered.")
        return result
    metrics: list[dict[str, Any]] = []
    metadata: dict[str, Any] = {}
    issues: list[str] = []
    warnings: list[str] = []
    used_files: list[str] = []
    for item in candidates:
        rel = item["relative_path"]
        ext = str(item.get("extension") or "").lower()
        try:
            if ext == ".jsonl":
                entries: list[Any] = []
                with access.open_binary(rel) as handle:
                    import io

                    wrapper = io.TextIOWrapper(handle, encoding="utf-8", errors="strict")
                    try:
                        for line_no, line in enumerate(wrapper, start=1):
                            stripped = line.strip()
                            if not stripped:
                                continue
                            try:
                                entries.append(json.loads(stripped))
                            except json.JSONDecodeError:
                                issues.append(f"{rel}:{line_no} is not valid JSON and was skipped.")
                    finally:
                        try:
                            wrapper.detach()
                        except Exception:
                            pass
            else:
                payload = json.loads(access.read_bytes(rel).decode("utf-8"))
                if isinstance(payload, list):
                    entries = payload
                elif isinstance(payload, dict):
                    entries = []
                    metric_lists = []
                    for key in ("metrics", "history", "validation_metrics", "steps"):
                        if isinstance(payload.get(key), list):
                            metric_lists.append(payload[key])
                    for metric_list in metric_lists:
                        entries.extend(metric_list)
                    if not metric_lists:
                        if "loss" in payload:
                            entries = [payload]
                        elif isinstance(payload.get("validation"), dict):
                            entries = [payload["validation"]]
                    meta_payload = payload if not metric_lists or any(
                        key in payload for key in ("run_name", "run_id", "started_at", "finished_at", "steps", "status", "training")
                    ) else {}
                    if isinstance(meta_payload, dict):
                        metadata.update({k: v for k, v in meta_payload.items() if v is not None})
                else:
                    raise ValueError("Unsupported training history JSON value.")
        except (AppError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            message = f"{rel}: training history could not be parsed ({getattr(exc, 'message', str(exc))[:160]})."
            issues.append(message)
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=[message],
            )
            continue
        used_files.append(rel)
        file_metrics = 0
        for index, entry in enumerate(entries):
            if isinstance(entry, dict) and ("loss" not in entry) and (
                any(key in entry for key in ("started_at", "finished_at", "batch_size", "precision", "dataset_references", "checkpoint_history"))
                or entry.get("type") in ("run", "metadata")
            ):
                metadata.update({k: v for k, v in entry.items() if v is not None})
                continue
            metric, error = _normalize_metric(entry, index)
            if error:
                issues.append(f"{rel}: {error}")
                continue
            assert metric is not None
            metric["source_file"] = rel
            metrics.append(metric)
            file_metrics += 1
        if file_metrics:
            update_inventory(
                inventory,
                rel,
                compatibility="Compatible with warnings" if issues else "Compatible",
                verification_status="verified",
                add_issues=[],
            )
        elif rel not in used_files:
            update_inventory(
                inventory,
                rel,
                compatibility="Unverified",
                verification_status="checksum_verified",
            )
    metrics.sort(key=lambda row: (row["step"], 0 if row["kind"] == "train" else 1, row.get("timestamp") or ""))
    metadata = {key: value for key, value in metadata.items() if not isinstance(value, list) or key in ("checkpoint_history", "dataset_references")}
    metadata.pop("metrics", None)
    metadata.pop("history", None)
    metadata.pop("validation_metrics", None)
    metadata.pop("steps", None) if not isinstance(metadata.get("steps"), (int, float)) else None
    train_metrics = [metric for metric in metrics if metric["kind"] == "train"]
    val_metrics = [metric for metric in metrics if metric["kind"] == "validation"]
    # Select only explicit values from source metadata or real source metric rows.
    def pick(*keys: str) -> Any:
        for key in keys:
            if key in metadata and metadata[key] is not None:
                return metadata[key]
        return None
    started_at = _iso_or_none(pick("started_at", "start_time", "started"))
    finished_at = _iso_or_none(pick("finished_at", "end_time", "finished"))
    duration = _float_or_none(pick("duration_seconds", "duration", "elapsed_seconds"))
    if duration is None and started_at and finished_at:
        try:
            duration = max(0.0, (datetime.fromisoformat(finished_at) - datetime.fromisoformat(started_at)).total_seconds())
        except ValueError:
            duration = None
    last_train = train_metrics[-1] if train_metrics else None
    last_val = val_metrics[-1] if val_metrics else None
    steps = _int_or_none(pick("steps", "total_steps", "max_steps", "current_step"))
    if steps is None and metrics:
        steps = max(metric["step"] for metric in metrics)
    tokens_seen = _int_or_none(pick("tokens_seen", "tokens_processed"))
    if tokens_seen is None and any(metric.get("tokens_processed") is not None for metric in metrics):
        tokens_seen = max(metric["tokens_processed"] for metric in metrics if metric.get("tokens_processed") is not None)
    train_loss = _float_or_none(pick("train_loss", "final_train_loss"))
    if train_loss is None and last_train:
        train_loss = last_train["loss"]
    validation_loss = _float_or_none(pick("validation_loss", "val_loss", "final_validation_loss", "best_validation_loss"))
    if validation_loss is None and last_val:
        validation_loss = last_val["loss"]
    learning_rate = _float_or_none(pick("learning_rate", "lr", "final_learning_rate"))
    if learning_rate is None and last_train and last_train.get("learning_rate") is not None:
        learning_rate = last_train["learning_rate"]
    throughput = _float_or_none(pick("throughput_tokens_per_second", "throughput", "tokens_per_second"))
    if throughput is None and train_metrics:
        candidates_tp = [m["tokens_per_second"] for m in train_metrics if m.get("tokens_per_second") is not None]
        throughput = candidates_tp[-1] if candidates_tp else None
    dataset_refs = pick("dataset_references", "datasets", "dataset")
    if isinstance(dataset_refs, str):
        dataset_refs = [dataset_refs]
    elif isinstance(dataset_refs, dict):
        dataset_refs = [str(dataset_refs.get("path") or dataset_refs.get("identifier") or "dataset")]
    elif not isinstance(dataset_refs, list):
        dataset_refs = []
    dataset_refs = [str(item)[:300] for item in dataset_refs]
    checkpoint_history = pick("checkpoint_history", "checkpoints")
    if not isinstance(checkpoint_history, list):
        checkpoint_history = []
    summary = {
        "run_name": str(pick("run_name", "name", "title") or "Imported training run")[:120],
        "run_id": str(pick("run_id", "id") or "")[:80],
        "status": str(pick("status") or "unknown").lower()[:16],
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": duration,
        "steps": steps,
        "tokens_seen": tokens_seen,
        "train_loss": train_loss,
        "validation_loss": validation_loss,
        "best_validation_loss": _float_or_none(pick("best_validation_loss")),
        "learning_rate": learning_rate,
        "throughput_tokens_per_second": throughput,
        "precision": pick("precision", "dtype"),
        "batch_size": _int_or_none(pick("batch_size")),
        "micro_batch_size": _int_or_none(pick("micro_batch_size")),
        "gradient_accumulation_steps": _int_or_none(pick("gradient_accumulation_steps", "grad_accum")),
        "sequence_length": _int_or_none(pick("sequence_length", "seq_len")),
        "dataset_references": dataset_refs,
        "checkpoint_history": checkpoint_history,
        "best_checkpoint": pick("best_checkpoint"),
        "latest_checkpoint": pick("latest_checkpoint"),
        "original_timestamps": {
            "started_at": started_at,
            "finished_at": finished_at,
            "metric_timestamps_preserved": any(metric.get("timestamp") for metric in metrics),
        },
        "epoch": _int_or_none(pick("epoch", "last_epoch")) if _int_or_none(pick("epoch", "last_epoch")) is not None else (metrics[-1]["epoch"] if metrics else 0),
    }
    if not metrics:
        warnings.append("No metric rows were present in the training history.")
    result.update(
        {
            "available": True,
            "status": "verified" if metrics or metadata else "unverified",
            "compatibility": "Compatible with warnings" if issues or warnings else "Compatible",
            "files": used_files,
            "issues": issues,
            "warnings": warnings,
            "metrics": metrics,
            "validation_metrics": val_metrics,
            "metadata": metadata,
            "summary": summary,
            "source_reported": True,
            "metric_origin": "source_reported",
        }
    )
    return result

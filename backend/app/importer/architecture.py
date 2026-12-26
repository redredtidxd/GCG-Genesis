"""Architecture configuration discovery, normalization, and profile comparison."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.importer.constants import (
    ARCHITECTURE_FIELD_ALIASES,
    UNEXUS_PROFILE,
    VALUE_ALIASES,
)
from app.importer.scanner import SourceAccess
from app.schemas.model import ModelConfig
from app.services.model_params import estimate_parameters

REQUIRED_FIELDS = (
    "num_layers",
    "hidden_size",
    "attention_heads",
    "feed_forward_size",
    "context_length",
    "vocab_size",
)
INT_FIELDS = REQUIRED_FIELDS + ("num_kv_heads",)
BOOL_FIELDS = ("tie_embeddings", "bias")


def _find_ci(mapping: dict[str, Any], name: str) -> Any:
    if name in mapping:
        return mapping[name]
    lowered = name.lower()
    for key, value in mapping.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value
    return None


def _nested_sources(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    sources: list[tuple[str, dict[str, Any]]] = [("", payload)]
    for key in ("model", "architecture", "arch", "config", "model_config"):
        nested = _find_ci(payload, key)
        if isinstance(nested, dict):
            sources.append((key, nested))
    return sources


def _coerce_bool(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1", "on"):
            return True
        if lowered in ("false", "no", "0", "off"):
            return False
    return value


def _coerce_value(field: str, value: Any) -> Any:
    if field in INT_FIELDS:
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value
    if field in BOOL_FIELDS:
        return _coerce_bool(value)
    if field == "dropout":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return value
    if isinstance(value, str):
        return VALUE_ALIASES.get(field, {}).get(value.strip().lower(), value.strip())
    return value


def _extract_architecture(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    found: dict[str, Any] = {}
    raw_values: dict[str, str] = {}
    for scope, mapping in _nested_sources(payload):
        for field, aliases in ARCHITECTURE_FIELD_ALIASES.items():
            if field in found:
                continue
            for alias in aliases:
                value = _find_ci(mapping, alias)
                if value is not None:
                    found[field] = _coerce_value(field, value)
                    raw_values[field] = f"{scope}.{alias}" if scope else alias
                    break
    # Preserve tokenizer metadata if the source config carries it.
    for key in ("tokenizer", "tokenizer_kind", "tokenizer_type"):
        value = _find_ci(payload, key)
        if isinstance(value, dict):
            kind = _find_ci(value, "kind") or _find_ci(value, "type") or _find_ci(value, "algorithm")
            if kind is not None:
                found["tokenizer_kind"] = str(kind).strip().lower()
                raw_values["tokenizer_kind"] = key
        elif isinstance(value, str) and value.strip():
            found["tokenizer_kind"] = value.strip().lower()
            raw_values["tokenizer_kind"] = key
    return found, raw_values


def analyze_architecture(
    access: SourceAccess,
    inventory: list[dict[str, Any]],
    *,
    provider: str = "unexus",
    tokenizer_algorithm: str | None = None,
    tokenizer_vocab_size: int | None = None,
) -> dict[str, Any]:
    """Analyze all architecture configuration candidates found in the scan."""

    from app.importer.scanner import update_inventory

    candidates = [item for item in inventory if item.get("file_type") == "architecture_config"]
    result: dict[str, Any] = {
        "available": False,
        "status": "missing",
        "compatibility": "Unverified",
        "files": [item["relative_path"] for item in candidates],
        "issues": [],
        "warnings": [],
        "field_sources": {},
        "discrepancies": [],
        "missing_fields": [],
        "original_config": None,
        "normalized_config": None,
        "parameter_count": None,
        "expected_parameter_count": UNEXUS_PROFILE["parameter_count"] if provider == "unexus" else None,
        "documented_profile": UNEXUS_PROFILE if provider == "unexus" else None,
    }
    if not candidates:
        result["issues"].append("No model architecture configuration file was discovered in the source.")
        return result

    chosen_item: dict[str, Any] | None = None
    parsed_payload: dict[str, Any] | None = None
    parse_errors: list[str] = []
    for item in candidates:
        rel = item["relative_path"]
        try:
            raw = access.read_bytes(rel)
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            parse_errors.append(f"{rel}: not valid UTF-8 JSON ({exc}).")
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=["The architecture configuration is not valid UTF-8 JSON."],
            )
            continue
        if not isinstance(payload, dict):
            parse_errors.append(f"{rel}: top-level JSON value must be an object.")
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=["The architecture configuration must be a JSON object."],
            )
            continue
        found, _ = _extract_architecture(payload)
        if any(field in found for field in REQUIRED_FIELDS):
            chosen_item = item
            parsed_payload = payload
            break
        parse_errors.append(f"{rel}: JSON object has no recognizable architecture fields.")
        update_inventory(
            inventory,
            rel,
            compatibility="Incompatible",
            verification_status="failed",
            add_issues=["No recognizable architecture fields were found in this JSON file."],
        )

    if chosen_item is None or parsed_payload is None:
        result["status"] = "incomplete"
        result["compatibility"] = "Incompatible"
        result["issues"].extend(parse_errors or ["No architecture configuration with model fields was found."])
        return result

    rel = chosen_item["relative_path"]
    found, raw_sources = _extract_architecture(parsed_payload)
    result["available"] = True
    result["source_file"] = rel
    result["original_config"] = parsed_payload
    result["source_sha256"] = chosen_item.get("sha256")

    field_sources: dict[str, str] = {}
    missing: list[str] = []
    normalized: dict[str, Any] = {}

    for field in REQUIRED_FIELDS:
        if field in found:
            normalized[field] = found[field]
            field_sources[field] = "source_verified"
        else:
            missing.append(field)
            field_sources[field] = "missing"
    # Optional architecture fields are filled from the documented reference only
    # when absent, and are always labeled as documented assumptions.
    optional_defaults: dict[str, Any] = {
        "architecture": "decoder_only_transformer",
        "positional_encoding": "rope",
        "norm": "rmsnorm",
        "activation": "swiglu",
        "tie_embeddings": True,
        "bias": False,
        "dropout": 0.0,
        "num_kv_heads": None,
    }
    for field, default in optional_defaults.items():
        if field in found:
            normalized[field] = found[field]
            field_sources[field] = "source_verified"
        else:
            normalized[field] = UNEXUS_PROFILE.get(field, default) if provider == "unexus" else default
            field_sources[field] = "documented_reference"
            if field not in ("num_kv_heads", "dropout"):
                result["warnings"].append(
                    f"Architecture field '{field}' was not in the source configuration; the documented reference value is used explicitly."
                )

    result["missing_fields"] = missing
    if missing:
        result["issues"].append(
            "The source architecture configuration is missing required field(s): " + ", ".join(missing) + "."
        )
        result["status"] = "incomplete"
        result["compatibility"] = "Incompatible"
        update_inventory(
            inventory,
            rel,
            compatibility="Incompatible",
            verification_status="failed",
            add_issues=["The architecture configuration is missing required fields: " + ", ".join(missing) + "."],
        )
        result["field_sources"] = field_sources
        return result

    # Fill tokenizer sub-configuration with explicit provenance.
    tk_kind_raw = found.get("tokenizer_kind")
    vocab = normalized.get("vocab_size")
    if isinstance(tk_kind_raw, str) and tk_kind_raw in ("bpe", "wordpiece", "unigram"):
        tk_kind = tk_kind_raw
        field_sources["tokenizer.kind"] = "source_verified"
    elif tokenizer_algorithm in ("bpe", "wordpiece", "unigram"):
        tk_kind = tokenizer_algorithm
        field_sources["tokenizer.kind"] = "verified_tokenizer_artifact"
    else:
        tk_kind = UNEXUS_PROFILE["tokenizer_algorithm"] if provider == "unexus" else "bpe"
        field_sources["tokenizer.kind"] = "documented_reference"
        result["warnings"].append(
            "Tokenizer algorithm was not available from the source or a verified tokenizer artifact; the documented reference 'bpe' is labeled accordingly."
        )
    tk_vocab = tokenizer_vocab_size if tokenizer_vocab_size is not None else vocab
    field_sources["tokenizer.vocab_size"] = (
        "verified_tokenizer_artifact" if tokenizer_vocab_size is not None else "source_verified"
    )
    normalized["tokenizer"] = {"kind": tk_kind, "vocab_size": tk_vocab}
    normalized["architecture"] = found.get(
        "architecture", "decoder_only_transformer" if provider == "unexus" else "decoder_only_transformer"
    )

    # Record documented profile discrepancies (source always wins).
    discrepancies: list[dict[str, Any]] = []
    profile = UNEXUS_PROFILE if provider == "unexus" else {}
    for field, documented in profile.items():
        if field in ("model_identifier", "architecture_family", "parameter_count", "tokenizer_algorithm", "tokenizer_vocab_size"):
            continue
        if field not in normalized:
            continue
        source_value = normalized.get(field)
        if source_value != documented:
            discrepancies.append(
                {
                    "field": field,
                    "source_value": source_value,
                    "documented_value": documented,
                    "severity": "warning",
                    "source": field_sources.get(field, "documented_reference"),
                }
            )
    result["discrepancies"] = discrepancies
    if discrepancies:
        result["warnings"].append(
            "Source architecture differs from the documented uNexus ON-U-001 reference in "
            + ", ".join(item["field"] for item in discrepancies)
            + "; source values are preserved."
        )

    try:
        model_config = ModelConfig.model_validate(normalized)
    except ValidationError as exc:
        messages = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            messages.append(f"{location}: {error.get('msg')}")
        result["status"] = "incompatible"
        result["compatibility"] = "Incompatible"
        result["issues"].extend(messages)
        update_inventory(
            inventory,
            rel,
            compatibility="Incompatible",
            verification_status="failed",
            add_issues=messages,
        )
        result["field_sources"] = field_sources
        result["normalized_config"] = None
        return result

    normalized_dump = model_config.model_dump(mode="json")
    breakdown = estimate_parameters(model_config).model_dump(mode="json")
    result["normalized_config"] = normalized_dump
    result["parameter_count"] = breakdown["total"]
    result["parameter_breakdown"] = breakdown
    if provider == "unexus":
        expected = int(UNEXUS_PROFILE["parameter_count"])
        if breakdown["total"] != expected:
            result["discrepancies"].append(
                {
                    "field": "parameter_count",
                    "source_value": breakdown["total"],
                    "documented_value": expected,
                    "difference": breakdown["total"] - expected,
                    "severity": "warning",
                    "source": "calculated_from_source_configuration",
                }
            )
            result["warnings"].append(
                f"Calculated parameter count {breakdown['total']:,} differs from documented {expected:,}."
            )
        else:
            result["warnings"] = result["warnings"]
    result["field_sources"] = field_sources
    result["status"] = "verified" if not discrepancies else "verified_with_discrepancies"
    if not discrepancies and not result["warnings"]:
        result["compatibility"] = "Compatible"
    else:
        result["compatibility"] = "Compatible with warnings"
    update_inventory(
        inventory,
        rel,
        compatibility=result["compatibility"],
        verification_status="verified",
        add_issues=result["issues"],
    )
    return result

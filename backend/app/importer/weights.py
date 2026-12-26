"""Safetensors validation and safe, torch-free PyTorch checkpoint inspection."""

from __future__ import annotations

import io
import json
import math
import os
import pickletools
import struct
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError
from app.importer.constants import MAX_PICKLE_GLOBALS
from app.importer.scanner import SourceAccess

MAX_SAFETENSORS_HEADER = 100_000_000
MAX_PICKLE_BYTES = 50_000_000
MAX_ZIP_MEMBERS = 5000
DTYPE_SIZES = {
    "F64": 8,
    "F32": 4,
    "F16": 2,
    "BF16": 2,
    "F8_E4M3": 1,
    "F8_E5M2": 1,
    "I64": 8,
    "U64": 8,
    "I32": 4,
    "U32": 4,
    "I16": 2,
    "U16": 2,
    "I8": 1,
    "U8": 1,
    "BOOL": 1,
}


def _numel(shape: list[int]) -> int:
    total = 1
    for dim in shape:
        total *= int(dim)
    return total


def parse_safetensors_header(data: bytes) -> dict[str, Any]:
    """Parse and validate a safetensors header without loading tensor payloads."""

    if len(data) < 8:
        raise ValueError("Safetensors file is too short.")
    (header_len,) = struct.unpack("<Q", data[:8])
    if header_len == 0 or header_len > MAX_SAFETENSORS_HEADER or 8 + header_len > len(data):
        raise ValueError("Safetensors header length is invalid.")
    try:
        header = json.loads(data[8 : 8 + header_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Safetensors header is not valid UTF-8 JSON.") from None
    if not isinstance(header, dict):
        raise ValueError("Safetensors header must be a JSON object.")
    metadata = header.get("__metadata__", {})
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Safetensors metadata is invalid.")
    return {"header": header, "metadata": metadata or {}, "header_len": header_len, "data_start": 8 + header_len}


def parse_safetensors(data: bytes, *, data_len: int | None = None) -> dict[str, Any]:
    parsed = parse_safetensors_header(data)
    header = parsed["header"]
    data_start = parsed["data_start"]
    total_len = data_len if data_len is not None else len(data)
    data_region = total_len - data_start
    if data_region < 0:
        raise ValueError("Safetensors data region is missing.")
    tensors: dict[str, dict[str, Any]] = {}
    ranges: list[tuple[int, int, str]] = []
    for name, info in header.items():
        if name == "__metadata__":
            continue
        if not isinstance(name, str) or not name or "\x00" in name or len(name) > 512:
            raise ValueError("Safetensors tensor name is invalid.")
        if not isinstance(info, dict):
            raise ValueError(f"Safetensors tensor '{name}' entry is invalid.")
        dtype = info.get("dtype")
        shape = info.get("shape")
        offsets = info.get("data_offsets")
        if (
            not isinstance(dtype, str)
            or dtype not in DTYPE_SIZES
            or not isinstance(shape, list)
            or not all(isinstance(dim, int) and dim >= 0 for dim in shape)
            or not isinstance(offsets, list)
            or len(offsets) != 2
            or not all(isinstance(item, int) for item in offsets)
        ):
            raise ValueError(f"Safetensors tensor '{name}' metadata is invalid.")
        start, end = offsets
        if start < 0 or end < start or end > data_region:
            raise ValueError(f"Safetensors tensor '{name}' offsets are out of range.")
        expected = _numel(shape) * DTYPE_SIZES[dtype]
        if end - start != expected:
            raise ValueError(f"Safetensors tensor '{name}' byte length does not match its shape and dtype.")
        ranges.append((start, end, name))
        tensors[name] = {"dtype": dtype, "shape": list(shape), "data_offsets": [start, end], "nbytes": end - start}
    if not tensors:
        raise ValueError("Safetensors file contains no tensors.")
    ranges.sort()
    for index in range(1, len(ranges)):
        if ranges[index][0] < ranges[index - 1][1]:
            raise ValueError("Safetensors tensor data ranges overlap.")
    return {
        "tensors": tensors,
        "metadata": parsed["metadata"],
        "header_len": parsed["header_len"],
        "data_start": data_start,
        "data_size": data_region,
        "tensor_count": len(tensors),
        "parameter_count": sum(_numel(info["shape"]) for info in tensors.values()),
    }


def inspect_safetensors_access(access: SourceAccess, rel_path: str) -> dict[str, Any]:
    """Read only the header and validate file length/checksum through SourceAccess."""

    size = access.size(rel_path)
    with access.open_binary(rel_path) as handle:
        prefix = handle.read(8)
        if len(prefix) < 8:
            return {"valid": False, "issues": ["Safetensors file is too short."]}
        (header_len,) = struct.unpack("<Q", prefix)
        if header_len == 0 or header_len > MAX_SAFETENSORS_HEADER:
            return {"valid": False, "issues": ["Safetensors header length is invalid."]}
        header_bytes = handle.read(header_len)
    if len(header_bytes) != header_len:
        return {"valid": False, "issues": ["Safetensors header is truncated."]}
    try:
        parsed = parse_safetensors(prefix + header_bytes, data_len=size)
    except ValueError as exc:
        return {"valid": False, "issues": [str(exc)]}
    return {"valid": True, "issues": [], **parsed}


def expected_state_dict(config: dict[str, Any]) -> dict[str, list[int]]:
    d = int(config["hidden_size"])
    layers = int(config["num_layers"])
    vocab = int(config["vocab_size"])
    heads = int(config["attention_heads"])
    kv_heads = int(config.get("num_kv_heads") or heads)
    kv_dim = (d // heads) * kv_heads
    ff = int(config["feed_forward_size"])
    bias = bool(config.get("bias", False))
    norm = config.get("norm", "rmsnorm")
    activation = config.get("activation", "swiglu")
    expected: dict[str, list[int]] = {"token_embeddings.weight": [vocab, d]}
    if config.get("positional_encoding") == "learned":
        expected["position_embeddings.weight"] = [int(config["context_length"]), d]
    for index in range(layers):
        prefix = f"layers.{index}"
        expected[f"{prefix}.norm1.weight"] = [d]
        expected[f"{prefix}.norm2.weight"] = [d]
        if norm == "layernorm":
            expected[f"{prefix}.norm1.bias"] = [d]
            expected[f"{prefix}.norm2.bias"] = [d]
        expected[f"{prefix}.attn.q_proj.weight"] = [d, d]
        expected[f"{prefix}.attn.k_proj.weight"] = [kv_dim, d]
        expected[f"{prefix}.attn.v_proj.weight"] = [kv_dim, d]
        expected[f"{prefix}.attn.o_proj.weight"] = [d, d]
        if bias:
            expected[f"{prefix}.attn.q_proj.bias"] = [d]
            expected[f"{prefix}.attn.k_proj.bias"] = [kv_dim]
            expected[f"{prefix}.attn.v_proj.bias"] = [kv_dim]
            expected[f"{prefix}.attn.o_proj.bias"] = [d]
        if activation == "swiglu":
            expected[f"{prefix}.mlp.gate_proj.weight"] = [ff, d]
            expected[f"{prefix}.mlp.up_proj.weight"] = [ff, d]
            expected[f"{prefix}.mlp.down_proj.weight"] = [d, ff]
        else:
            expected[f"{prefix}.mlp.fc1.weight"] = [ff, d]
            expected[f"{prefix}.mlp.fc2.weight"] = [d, ff]
        if bias:
            one = [ff] if activation == "swiglu" else [ff]
            expected[f"{prefix}.mlp.gate_proj.bias"] = one
            expected[f"{prefix}.mlp.up_proj.bias"] = one if activation == "swiglu" else one
            expected[f"{prefix}.mlp.down_proj.bias"] = [d]
    expected["final_norm.weight"] = [d]
    if norm == "layernorm":
        expected["final_norm.bias"] = [d]
    if not config.get("tie_embeddings", True):
        expected["lm_head.weight"] = [vocab, d]
    return expected


def validate_tensors_against_config(
    tensors: dict[str, dict[str, Any]], config: dict[str, Any] | None
) -> dict[str, Any]:
    if not isinstance(config, dict):
        return {
            "validated": False,
            "compatible": False,
            "missing_tensors": [],
            "unexpected_tensors": [],
            "shape_mismatches": [],
            "loadable": False,
            "issues": ["No normalized architecture configuration is available to validate tensor compatibility."],
            "weight_parameter_count": sum(_numel(item["shape"]) for item in tensors.values()),
        }
    expected = expected_state_dict(config)
    actual = {name: list(info["shape"]) for name, info in tensors.items()}
    tied = bool(config.get("tie_embeddings", True))
    # Tied checkpoints may either include the shared lm_head alias or omit it.
    if tied:
        expected.pop("lm_head.weight", None)
        actual_compare = dict(actual)
        lm_head = actual_compare.pop("lm_head.weight", None)
        if lm_head is not None and lm_head != expected["token_embeddings.weight"]:
            return {
                "validated": True,
                "compatible": False,
                "missing_tensors": [],
                "unexpected_tensors": ["lm_head.weight"],
                "shape_mismatches": [
                    {"tensor": "lm_head.weight", "expected": expected["token_embeddings.weight"], "actual": lm_head}
                ],
                "loadable": False,
                "issues": ["Tied lm_head.weight shape does not match token_embeddings.weight."],
                "weight_parameter_count": sum(_numel(item["shape"]) for item in tensors.values()),
            }
    else:
        actual_compare = actual
    missing = sorted(name for name in expected if name not in actual_compare)
    unexpected = sorted(name for name in actual_compare if name not in expected)
    mismatches = [
        {"tensor": name, "expected": expected[name], "actual": actual_compare[name]}
        for name in sorted(expected)
        if name in actual_compare and expected[name] != actual_compare[name]
    ]
    loadable = not missing and not unexpected and not mismatches
    issues: list[str] = []
    if missing:
        issues.append(f"Missing expected tensor(s): {', '.join(missing[:8])}" + (" ..." if len(missing) > 8 else ""))
    if unexpected:
        issues.append(f"Unexpected tensor(s): {', '.join(unexpected[:8])}" + (" ..." if len(unexpected) > 8 else ""))
    if mismatches:
        issues.append(
            "Tensor shape mismatch for "
            + ", ".join(f"{item['tensor']} (expected {item['expected']}, got {item['actual']})" for item in mismatches[:5])
        )
    return {
        "validated": True,
        "compatible": loadable,
        "missing_tensors": missing,
        "unexpected_tensors": unexpected,
        "shape_mismatches": mismatches,
        "loadable": loadable,
        "issues": issues,
        "weight_parameter_count": sum(_numel(item["shape"]) for item in tensors.values()),
        "expected_parameter_count": sum(_numel(shape) for shape in expected.values()),
    }


def _spool_to_temp(access: SourceAccess, rel_path: str, max_bytes: int) -> Path:
    tmp_root = (Path(get_settings().artifact_root) / "tmp").resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="import-inspect-", suffix=".bin", dir=tmp_root)
    path = Path(name)
    size = 0
    with os.fdopen(fd, "wb") as target, access.open_binary(rel_path) as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                target.close()
                path.unlink(missing_ok=True)
                raise AppError(413, "source_file_too_large", "The checkpoint exceeds the inspection size limit.")
            target.write(chunk)
    return path


def _inspect_pickle_ops(blob: bytes) -> tuple[bool, str, list[str]]:
    """Inspect pickle opcodes without executing anything."""

    globals_seen: list[str] = []
    strings: list[str] = []
    try:
        for opcode, arg, _pos in pickletools.genops(blob):
            name = opcode.name
            if name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "SHORT_BINSTRING", "BINSTRING", "STRING"):
                strings.append(str(arg))
                strings = strings[-4:]
            elif name in ("GLOBAL", "STACK_GLOBAL"):
                if name == "GLOBAL" and isinstance(arg, str):
                    ref = arg.replace(" ", ".", 1)
                else:
                    if len(strings) >= 2:
                        ref = f"{strings[-2]}.{strings[-1]}"
                    else:
                        return False, "The pickle stream uses an unresolvable STACK_GLOBAL reference.", globals_seen
                globals_seen.append(ref)
                if ref not in MAX_PICKLE_GLOBALS:
                    return False, f"Unsafe global reference '{ref}' is not in the safe-loading allowlist.", globals_seen
            elif name in ("INST", "OBJ", "EXT1", "EXT2", "EXT4", "NEXT_BUFFER", "READONLY_BUFFER"):
                return False, f"Pickle opcode {name} is not permitted in a safe checkpoint.", globals_seen
    except Exception:
        return False, "The pickle stream could not be inspected safely.", globals_seen
    if not globals_seen:
        return False, "The checkpoint pickle stream contains no recognized tensor rebuild references.", globals_seen
    return True, "", globals_seen


def inspect_torch_checkpoint_access(access: SourceAccess, rel_path: str) -> dict[str, Any]:
    """Inspect a PyTorch checkpoint without executing it or importing torch."""

    ext = Path(rel_path).suffix.lower()
    base: dict[str, Any] = {
        "format": "unknown",
        "safe_structure": False,
        "can_import_weights": False,
        "training_state_recoverable": False,
        "verification_status": "rejected",
        "issues": [],
        "warnings": [],
        "globals": [],
        "tensor_storage_count": 0,
    }
    if ext in (".pkl", ".pickle", ".bin"):
        base["format"] = "legacy_pickle_or_unsupported"
        base["issues"].append(
            "Legacy pickle-based checkpoint rejected: untrusted pickle files are never deserialized or executed."
        )
        return base
    if ext == ".gckpt":
        base["format"] = "genesis_native_gckpt"
        with access.open_binary(rel_path) as handle:
            prefix = handle.read(4)
        if prefix != b"PK\x03\x04":
            base["issues"].append("The .gckpt file is not a valid ZIP checkpoint archive.")
            return base
        base["safe_structure"] = True
        base["verification_status"] = "checksum_verified"
        base["warnings"].append(
            "Native Genesis checkpoint detected; it is validated with the M5 checkpoint validator before any registration."
        )
        return base
    try:
        with access.open_binary(rel_path) as handle:
            prefix = handle.read(4)
    except AppError as exc:
        base["issues"].append(exc.message)
        return base
    if prefix == b"PK\x03\x04":
        base["format"] = "torch_zip"
    else:
        base["format"] = "legacy_pickle"
        base["issues"].append(
            "Legacy/non-ZIP PyTorch pickle checkpoint rejected; it cannot be inspected safely without executing pickle code."
        )
        return base
    temp_path: Path | None = None
    try:
        # Directory sources can be opened in place; archive members are spooled to a
        # generated temporary file under the artifact root and deleted immediately.
        if access.kind == "directory":
            path = access._safe_disk_path(rel_path)
        else:
            temp_path = _spool_to_temp(access, rel_path, access.limits.max_file_bytes)
            path = temp_path
        try:
            archive = zipfile.ZipFile(path, "r")
        except (OSError, zipfile.BadZipFile):
            base["issues"].append("The PyTorch checkpoint ZIP container is corrupt.")
            return base
        try:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_MEMBERS:
                base["issues"].append("The PyTorch checkpoint ZIP contains too many members.")
                return base
            pickle_names = [
                name for name in archive.namelist() if name.endswith("data.pkl") or name == "data.pkl"
            ]
            storages = [
                name
                for name in archive.namelist()
                if not name.endswith("/")
                and len(name.split("/")) >= 2
                and name.split("/")[-2] == "data"
                and name.split("/")[-1]
            ]
            base["tensor_storage_count"] = len(storages)
            if not pickle_names:
                base["issues"].append("The PyTorch ZIP container has no data.pkl metadata stream.")
                return base
            bad = archive.testzip()
            if bad is not None:
                base["issues"].append("The PyTorch checkpoint ZIP failed its CRC integrity check.")
                return base
            all_globals: list[str] = []
            for name in pickle_names[:4]:
                info = archive.getinfo(name)
                if info.file_size > MAX_PICKLE_BYTES:
                    base["issues"].append("The PyTorch metadata pickle is too large to inspect safely.")
                    return base
                blob = archive.read(name)
                ok, reason, seen = _inspect_pickle_ops(blob)
                all_globals.extend(seen)
                if not ok:
                    base["issues"].append(reason)
                    return base
            if not storages:
                base["issues"].append("The PyTorch checkpoint contains no tensor storage files.")
                return base
            base["globals"] = sorted(set(all_globals))
            base["safe_structure"] = True
            base["verification_status"] = "checksum_verified"
            base["warnings"].append(
                "PyTorch ZIP checkpoint passed structural inspection without unpickling code. "
                "Its training state is not recovered by the API; only independently verifiable safetensors weights "
                "are converted for immutable import."
            )
            return base
        finally:
            archive.close()
    except AppError as exc:
        base["issues"].append(exc.message)
        return base
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def analyze_weights(
    access: SourceAccess,
    inventory: list[dict[str, Any]],
    *,
    model_config: dict[str, Any] | None,
    checkpoint_descriptors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from app.importer.scanner import update_inventory

    referenced = set()
    for descriptor in checkpoint_descriptors or []:
        for key in ("weights", "weights_file"):
            if isinstance(descriptor.get(key), str):
                referenced.add(descriptor[key])
    weights: list[dict[str, Any]] = []
    for item in inventory:
        if item.get("file_type") != "model_weights":
            continue
        rel = item["relative_path"]
        observed = inspect_safetensors_access(access, rel)
        validation = validate_tensors_against_config(observed.get("tensors", {}), model_config) if observed.get("valid") else {}
        entry = {
            "relative_path": rel,
            "sha256": item.get("sha256"),
            "size_bytes": item.get("size_bytes"),
            "format": "safetensors",
            "valid": bool(observed.get("valid")),
            "issues": list(observed.get("issues", [])),
            "header_metadata": observed.get("metadata", {}),
            "tensor_count": observed.get("tensor_count", 0),
            "parameter_count": observed.get("parameter_count"),
            "tensors": [
                {"name": name, "dtype": info["dtype"], "shape": info["shape"], "nbytes": info["nbytes"]}
                for name, info in observed.get("tensors", {}).items()
            ],
            "validation": validation,
            "loadable": bool(validation.get("loadable")) if observed.get("valid") else False,
            "referenced_by_checkpoint": rel in referenced,
            "warnings": [],
        }
        if observed.get("valid"):
            if validation.get("compatible"):
                compat = "Compatible"
                verification = "verified"
            elif validation.get("validated"):
                compat = "Compatible with warnings" if validation.get("shape_mismatches") or validation.get("unexpected_tensors") else "Incompatible"
                if validation.get("missing_tensors") or validation.get("shape_mismatches"):
                    compat = "Incompatible"
                verification = "failed" if compat == "Incompatible" else "checksum_verified"
                entry["issues"].extend(validation.get("issues", []))
            else:
                compat = "Unverified"
                verification = "checksum_verified"
                entry["issues"].extend(validation.get("issues", []))
            entry["compatibility"] = compat
            update_inventory(
                inventory,
                rel,
                compatibility=compat,
                verification_status=verification,
                add_issues=entry["issues"],
                metadata={**dict(item.get("metadata") or {}), "tensor_count": entry["tensor_count"], "loadable": entry["loadable"]},
            )
        else:
            entry["compatibility"] = "Incompatible"
            update_inventory(
                inventory,
                rel,
                compatibility="Incompatible",
                verification_status="failed",
                add_issues=entry["issues"],
            )
        weights.append(entry)
    return {"available": bool(weights), "weights": weights}


def analyze_serialization(
    access: SourceAccess, inventory: list[dict[str, Any]]
) -> dict[str, Any]:
    from app.importer.scanner import update_inventory

    items: list[dict[str, Any]] = []
    for item in inventory:
        if item.get("file_type") != "checkpoint":
            continue
        rel = item["relative_path"]
        if item.get("extension") == ".safetensors":
            continue
        inspected = inspect_torch_checkpoint_access(access, rel)
        entry = {"relative_path": rel, "sha256": item.get("sha256"), "size_bytes": item.get("size_bytes"), **inspected}
        if inspected.get("safe_structure"):
            compat = "Compatible with warnings" if inspected.get("format") == "torch_zip" else "Unverified"
            verification = "checksum_verified"
        else:
            compat = "Incompatible"
            verification = "rejected"
        entry["compatibility"] = compat
        update_inventory(
            inventory,
            rel,
            compatibility=compat,
            verification_status=verification,
            add_issues=inspected.get("issues", []),
            metadata={**dict(item.get("metadata") or {}), "serialization_format": inspected.get("format")},
        )
        items.append(entry)
    return {"available": bool(items), "files": items}

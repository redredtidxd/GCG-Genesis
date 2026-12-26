"""Safe checkpoint serialization: safetensors + typed JSON, never pickle.

Model weights and tensor state use safetensors. Optimizer, scheduler, scaler,
RNG, progress, and metrics use a strict JSON encoding with explicit markers for
tensors, tuples, dictionaries with non-string keys, bytes, and NumPy arrays.
Loading rejects unexpected markers and never executes code from files.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from app.engine.checkpointing.manifest import (
    MODEL_FILE,
    STATE_FILE,
    STATE_TENSORS_FILE,
    CheckpointFileInfo,
)
from app.engine.checkpointing.registry import CheckpointRegistry

TAG = "__genesis_type__"


class CheckpointSerializationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_info(name: str, data: bytes) -> CheckpointFileInfo:
    return CheckpointFileInfo(name=name, sha256=_sha256_bytes(data), size_bytes=len(data))


class CheckpointSerializer:
    """Encodes and decodes checkpoint payloads using only safe formats."""

    @staticmethod
    def _encode_value(value: Any, tensors: dict[str, Any], counter: list[int]) -> Any:
        import torch  # type: ignore

        if value is None or isinstance(value, (bool, int, str)):
            return value
        if isinstance(value, float):
            if math.isfinite(value):
                return value
            return {TAG: "float", "value": repr(value)}
        if isinstance(value, torch.Tensor):
            tensor = value.detach().cpu().contiguous()
            key = f"t{counter[0]}"
            counter[0] += 1
            tensors[key] = tensor
            return {
                TAG: "tensor",
                "key": key,
                "dtype": str(tensor.dtype).replace("torch.", ""),
                "shape": list(tensor.shape),
            }
        try:
            import numpy as np  # type: ignore
        except Exception:  # pragma: no cover - optional dependency
            np = None  # type: ignore
        if np is not None and isinstance(value, np.ndarray):
            return {
                TAG: "ndarray",
                "dtype": str(value.dtype),
                "shape": list(value.shape),
                "data": value.reshape(-1).tolist(),
            }
        if isinstance(value, bytes):
            return {TAG: "bytes", "data": base64.b64encode(value).decode("ascii")}
        if isinstance(value, dict):
            return {
                TAG: "dict",
                "items": [
                    [
                        CheckpointSerializer._encode_value(key, tensors, counter),
                        CheckpointSerializer._encode_value(item, tensors, counter),
                    ]
                    for key, item in value.items()
                ],
            }
        if isinstance(value, list):
            return [CheckpointSerializer._encode_value(item, tensors, counter) for item in value]
        if isinstance(value, tuple):
            return {
                TAG: "tuple",
                "items": [
                    CheckpointSerializer._encode_value(item, tensors, counter) for item in value
                ],
            }
        raise CheckpointSerializationError(
            "checkpoint_serialize_unsupported",
            f"Unsupported checkpoint state type '{type(value).__name__}'.",
        )

    @staticmethod
    def encode_state(value: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return a JSON-safe typed structure and the extracted CPU tensors.

        Top-level string-keyed objects stay readable JSON objects so the
        manifest validator can check required training-state fields without
        importing PyTorch or executing deserialization. Nested values still use
        explicit typed markers.
        """

        tensors: dict[str, Any] = {}
        counter = [0]
        if isinstance(value, dict) and all(isinstance(key, str) for key in value):
            encoded = {
                key: CheckpointSerializer._encode_value(item, tensors, counter)
                for key, item in value.items()
            }
        else:
            encoded = {TAG: "root", "value": CheckpointSerializer._encode_value(value, tensors, counter)}
        return encoded, tensors

    @staticmethod
    def _decode_value(value: Any, tensors: dict[str, Any]) -> Any:
        import torch  # type: ignore

        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, list):
            return [CheckpointSerializer._decode_value(item, tensors) for item in value]
        if not isinstance(value, dict):
            raise CheckpointSerializationError(
                "checkpoint_state_invalid", "Checkpoint state contains an unexpected JSON value."
            )
        kind = value.get(TAG)
        if kind == "root":
            return CheckpointSerializer._decode_value(value.get("value"), tensors)
        if kind == "float":
            text = value.get("value")
            if text in ("nan", "'nan'"):
                return float("nan")
            if text in ("inf", "'inf'"):
                return float("inf")
            if text in ("-inf", "'-inf'"):
                return float("-inf")
            raise CheckpointSerializationError("checkpoint_state_invalid", "Invalid encoded float.")
        if kind == "tensor":
            key = value.get("key")
            if not isinstance(key, str) or key not in tensors:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Checkpoint tensor reference is missing."
                )
            tensor = tensors[key]
            shape = value.get("shape")
            if not isinstance(shape, list) or list(tensor.shape) != [int(item) for item in shape]:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Checkpoint tensor shape does not match its manifest payload."
                )
            return tensor
        if kind == "ndarray":
            try:
                import numpy as np  # type: ignore
            except Exception:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid",
                    "NumPy is required to restore a checkpoint with NumPy RNG state.",
                ) from None
            dtype = value.get("dtype")
            shape = value.get("shape")
            data = value.get("data")
            if not isinstance(dtype, str) or not isinstance(shape, list) or not isinstance(data, list):
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Invalid encoded NumPy array."
                )
            try:
                return np.asarray(data, dtype=np.dtype(dtype)).reshape([int(x) for x in shape])
            except Exception:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Encoded NumPy array could not be restored."
                ) from None
        if kind == "bytes":
            try:
                return base64.b64decode(str(value.get("data")), validate=True)
            except Exception:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Invalid encoded bytes value."
                ) from None
        if kind == "list":
            return [CheckpointSerializer._decode_value(item, tensors) for item in value.get("items", [])]
        if kind == "tuple":
            items = value.get("items")
            if not isinstance(items, list):
                raise CheckpointSerializationError("checkpoint_state_invalid", "Invalid tuple marker.")
            return tuple(CheckpointSerializer._decode_value(item, tensors) for item in items)
        if kind == "dict":
            items = value.get("items")
            if not isinstance(items, list):
                raise CheckpointSerializationError("checkpoint_state_invalid", "Invalid dict marker.")
            result: dict[Any, Any] = {}
            for pair in items:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise CheckpointSerializationError(
                        "checkpoint_state_invalid", "Invalid dict entry marker."
                    )
                key = CheckpointSerializer._decode_value(pair[0], tensors)
                item = CheckpointSerializer._decode_value(pair[1], tensors)
                try:
                    result[key] = item
                except TypeError:
                    raise CheckpointSerializationError(
                        "checkpoint_state_invalid", "Checkpoint dictionary key is not hashable."
                    ) from None
            return result
        raise CheckpointSerializationError(
            "checkpoint_state_invalid", "Checkpoint state contains an unknown typed marker."
        )

    @staticmethod
    def decode_state(encoded: Any, tensors: dict[str, Any]) -> Any:
        if isinstance(encoded, dict) and TAG not in encoded:
            return {
                key: CheckpointSerializer._decode_value(item, tensors)
                for key, item in encoded.items()
            }
        return CheckpointSerializer._decode_value(encoded, tensors)

    @classmethod
    def serialize_bundle(
        cls,
        directory: Path,
        *,
        model_state: dict[str, Any],
        state_payload: dict[str, Any] | None,
    ) -> dict[str, CheckpointFileInfo]:
        import torch  # type: ignore
        from safetensors.torch import save_file  # type: ignore

        directory.mkdir(parents=True, exist_ok=True)
        if not model_state:
            raise CheckpointSerializationError(
                "checkpoint_model_state_empty", "Cannot save a checkpoint without model weights."
            )
        clean_weights: dict[str, Any] = {}
        for key, value in model_state.items():
            if not isinstance(key, str) or not isinstance(value, torch.Tensor):
                raise CheckpointSerializationError(
                    "checkpoint_model_state_invalid",
                    "Model weights must be named PyTorch tensors.",
                )
            clean_weights[key] = value.detach().cpu().contiguous().clone()
        model_path = directory / MODEL_FILE
        save_file(clean_weights, str(model_path))
        files: dict[str, CheckpointFileInfo] = {
            MODEL_FILE: _file_info(MODEL_FILE, model_path.read_bytes())
        }
        if state_payload is not None:
            encoded, tensors = cls.encode_state(state_payload)
            state_bytes = json.dumps(
                encoded,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            (directory / STATE_FILE).write_bytes(state_bytes)
            files[STATE_FILE] = _file_info(STATE_FILE, state_bytes)
            if tensors:
                tensor_path = directory / STATE_TENSORS_FILE
                save_file(tensors, str(tensor_path))
                files[STATE_TENSORS_FILE] = _file_info(
                    STATE_TENSORS_FILE, tensor_path.read_bytes()
                )
        return files

    @classmethod
    def verify_directory(
        cls, directory: Path, files: dict[str, CheckpointFileInfo]
    ) -> list[str]:
        """Verify serialized payload files (size, SHA-256, parseable structures)."""

        errors: list[str] = []
        for name, info in files.items():
            if name not in CheckpointRegistry.allowed_members or name == "manifest.json":
                errors.append(f"Unexpected serialized file '{name}'.")
                continue
            path = directory / name
            if not path.is_file():
                errors.append(f"Serialized file '{name}' is missing.")
                continue
            data = path.read_bytes()
            if len(data) != info.size_bytes:
                errors.append(f"Serialized file '{name}' size mismatch.")
            if _sha256_bytes(data) != info.sha256:
                errors.append(f"Serialized file '{name}' checksum mismatch.")
            if name == MODEL_FILE:
                if not data:
                    errors.append("Serialized model weights file is empty.")
                else:
                    try:
                        from safetensors import safe_open  # type: ignore

                        with safe_open(str(path), framework="pt") as handle:
                            if not list(handle.keys()):
                                errors.append("Serialized model weights contain no tensors.")
                    except Exception:
                        errors.append("Serialized model weights file is not valid safetensors.")
            elif name == STATE_FILE:
                try:
                    parsed = json.loads(data.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        errors.append("Serialized training state is not a JSON object.")
                except Exception:
                    errors.append("Serialized training state is not valid UTF-8 JSON.")
            elif name == STATE_TENSORS_FILE:
                try:
                    from safetensors import safe_open  # type: ignore

                    with safe_open(str(path), framework="pt") as handle:
                        list(handle.keys())
                except Exception:
                    errors.append("Serialized state tensors file is not valid safetensors.")
        return errors

    @classmethod
    def load_model_weights(cls, model_bytes: bytes) -> dict[str, Any]:
        try:
            from safetensors.torch import load as load_safetensors  # type: ignore

            weights = load_safetensors(model_bytes)
        except Exception:
            raise CheckpointSerializationError(
                "checkpoint_state_invalid", "Model weights are not valid safetensors data."
            ) from None
        if not isinstance(weights, dict) or not weights:
            raise CheckpointSerializationError(
                "checkpoint_state_invalid", "Checkpoint model weights are empty."
            )
        return weights

    @classmethod
    def load_state_payload(
        cls,
        state_bytes: bytes,
        state_tensor_bytes: bytes | None,
    ) -> Any:
        try:
            encoded = json.loads(state_bytes.decode("utf-8"))
        except Exception:
            raise CheckpointSerializationError(
                "checkpoint_state_invalid", "Training state is not valid UTF-8 JSON."
            ) from None
        tensors: dict[str, Any] = {}
        if state_tensor_bytes is not None:
            try:
                from safetensors.torch import load as load_safetensors  # type: ignore

                tensors = load_safetensors(state_tensor_bytes)
            except Exception:
                raise CheckpointSerializationError(
                    "checkpoint_state_invalid", "Training state tensors are not valid safetensors data."
                ) from None
        decoded = cls.decode_state(encoded, tensors)
        if not isinstance(decoded, dict):
            raise CheckpointSerializationError(
                "checkpoint_state_invalid", "Training state payload is not an object."
            )
        return decoded

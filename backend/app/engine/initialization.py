"""Worker-side model initialization interface.

Only execution-worker code imports this module. It imports torch lazily so the API
process can import schemas and services that reference initialization provenance
without installing PyTorch or CUDA.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.engine.registry import ArchitectureContractError, ArchitectureRegistry, default_registry
from app.schemas.model import ModelConfig
from app.services.model_params import estimate_parameters

SUPPORTED_DTYPES = ("float32", "bfloat16", "float16")
SUPPORTED_DEVICE_PREFIXES = ("cpu", "cuda")

_INITIALIZATION_ASSUMPTIONS = (
    "Weights are initialized in memory only. No model artifacts or checkpoints are written.",
    "Initialization consumes the explicit seed through torch.manual_seed inside a forked RNG scope.",
    "dtype and device are applied as requested; unsupported devices or dtypes fail instead of falling back.",
)


class InitializationError(ValueError):
    """Raised when a model cannot be initialized as requested."""


@dataclass(frozen=True)
class InitializationResult:
    model: Any
    estimated_param_count: int
    actual_param_count: int
    param_breakdown: dict[str, int]
    config_hash: str
    architecture_metadata: dict[str, Any]
    provenance: dict[str, Any]


def _torch_dtype(torch: Any, name: str) -> Any:
    if name not in SUPPORTED_DTYPES:
        raise InitializationError(
            f"Unsupported dtype '{name}'. Choose one of: {', '.join(SUPPORTED_DTYPES)}."
        )
    return getattr(torch, name)


def _validate_device(torch: Any, device: str) -> None:
    if not isinstance(device, str) or not device:
        raise InitializationError("A device string is required (for example 'cpu' or 'cuda:0').")
    prefix = device.split(":", 1)[0]
    if prefix not in SUPPORTED_DEVICE_PREFIXES:
        raise InitializationError(
            f"Unsupported device '{device}'. Supported device families: cpu, cuda."
        )
    if device.count(":") > 1:
        raise InitializationError(f"Invalid device string '{device}'.")
    if prefix == "cuda":
        index = device.split(":", 1)[1] if ":" in device else "0"
        if not index.isdigit():
            raise InitializationError(f"Invalid CUDA device string '{device}'.")
        if not torch.cuda.is_available():
            raise InitializationError(
                "CUDA was requested but is not available. Use device='cpu' explicitly."
            )
        if int(index) >= torch.cuda.device_count():
            raise InitializationError(f"CUDA device '{device}' is not available on this worker.")


def _validate_seed(seed: int) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise InitializationError("seed must be an integer.")
    if seed < 0 or seed > 2**63 - 1:
        raise InitializationError("seed must be between 0 and 2^63 - 1.")
    return seed


def initialize_model(
    config: ModelConfig | dict[str, Any],
    *,
    seed: int,
    device: str = "cpu",
    dtype: str = "float32",
    registry: ArchitectureRegistry | None = None,
) -> InitializationResult:
    """Validate, build and initialize a model, then compare actual vs estimated counts."""

    registry = registry or default_registry
    seed = _validate_seed(seed)
    if not isinstance(device, str) or not device.strip():
        raise InitializationError("device is required.")
    device = device.strip()

    try:
        parsed = config if isinstance(config, ModelConfig) else ModelConfig.model_validate(config)
    except Exception as exc:  # pydantic ValidationError and similar
        raise InitializationError(f"Invalid model configuration: {exc}") from exc

    try:
        registry.get(parsed.architecture)
        contract_errors = registry.validate_contract(parsed)
    except Exception as exc:
        raise InitializationError(str(exc)) from exc
    if contract_errors:
        raise InitializationError("; ".join(contract_errors))

    try:
        import torch
    except ImportError as exc:  # pragma: no cover - depends on worker environment
        raise InitializationError(
            "PyTorch is not installed. Install the worker dependencies before initializing models."
        ) from exc

    dtype_name = dtype.lower() if isinstance(dtype, str) else ""
    torch_dtype = _torch_dtype(torch, dtype_name)
    _validate_device(torch, device)

    estimate = estimate_parameters(parsed)
    if estimate.total <= 0:  # defensive: schema bounds should prevent this
        raise InitializationError("Estimated parameter count must be positive.")

    try:
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            model = registry.build(parsed)
            model = model.to(device=device, dtype=torch_dtype)
    except ArchitectureContractError as exc:
        raise InitializationError(str(exc)) from exc

    if not hasattr(model, "parameters"):
        raise InitializationError("The architecture builder did not return a parameterized model.")

    breakdown_method = getattr(model, "parameter_breakdown", None)
    if callable(breakdown_method):
        actual_breakdown = breakdown_method()
    else:
        actual_breakdown = {"total": sum(p.numel() for p in model.parameters())}

    actual_total = int(sum(p.numel() for p in model.parameters()))
    estimated_breakdown = estimate.model_dump()
    mismatch: list[str] = []
    for group in ("embedding", "attention", "feed_forward", "norm", "output_head"):
        actual_value = actual_breakdown.get(group)
        if actual_value != estimated_breakdown[group]:
            mismatch.append(
                f"{group}: estimated {estimated_breakdown[group]:,}, actual {actual_value}"
            )
    if actual_total != estimate.total:
        mismatch.append(f"total: estimated {estimate.total:,}, actual {actual_total:,}")
    if mismatch:
        raise InitializationError(
            "Instantiated model does not match the parameter estimator: " + "; ".join(mismatch)
        )

    spec = registry.get(parsed.architecture)
    config_payload = parsed.model_dump(mode="json")
    config_hash = getattr(parsed, "config_hash", None)
    if not isinstance(config_hash, str) or not config_hash:
        import hashlib
        import json

        config_hash = hashlib.sha256(
            json.dumps(config_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    initialized_at = datetime.now(timezone.utc)
    normalized_breakdown = {
        "embedding": actual_breakdown["embedding"],
        "attention": actual_breakdown["attention"],
        "feed_forward": actual_breakdown["feed_forward"],
        "norm": actual_breakdown["norm"],
        "output_head": actual_breakdown["output_head"],
        "total": actual_total,
    }
    architecture_metadata = {
        "registry_key": spec.key,
        "display_name": spec.display_name,
        "description": spec.description,
        "builder": spec.builder,
        "contract_version": spec.contract_version,
        "families": list(spec.families),
        "family_notes": dict(spec.family_notes),
        "model_config": config_payload,
        "config_hash": config_hash,
        "parameter_count_scope": "trainable_and_non_trainable_model_parameters",
    }
    provenance = {
        "seed": seed,
        "device": device,
        "dtype": dtype_name,
        "torch_version": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "initialized_at": initialized_at.isoformat(),
        "weights_persisted": False,
        "rng": "torch.manual_seed inside torch.random.fork_rng",
        "assumptions": list(_INITIALIZATION_ASSUMPTIONS),
    }

    return InitializationResult(
        model=model,
        estimated_param_count=estimate.total,
        actual_param_count=actual_total,
        param_breakdown=normalized_breakdown,
        config_hash=config_hash,
        architecture_metadata=architecture_metadata,
        provenance=provenance,
    )

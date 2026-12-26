"""Device selection and memory checks that never hide a device transition."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from app.engine.config import TrainingConfig
from app.engine.training.errors import TrainingEngineError
from app.engine.training.hardware import HardwareInfo, detect_hardware
from app.engine.training.precision import PrecisionManager
from app.schemas.model import ModelConfig


@dataclass(frozen=True)
class DeviceSelection:
    requested_device: str
    assigned_device: str
    device_type: str
    precision: str
    cpu_fallback_used: bool
    fallback_reason: str | None
    selection_reason: str
    torch_version: str | None
    cuda_version: str | None
    cuda_available: bool
    memory_estimate: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def estimate_memory_mb(
    model_config: ModelConfig, training_config: TrainingConfig
) -> dict[str, int]:
    """Conservative training memory estimate in decimal megabytes.

    It includes FP32 weights, gradients, AdamW first/second moments, and an
    activation allowance. This is a start-time guard, not a measurement.
    """

    params = model_config.vocab_size * model_config.hidden_size
    params += model_config.num_layers * (
        2 * model_config.hidden_size * model_config.hidden_size
        + 2 * model_config.hidden_size * (
            model_config.hidden_size
            // model_config.attention_heads
            * (model_config.num_kv_heads or model_config.attention_heads)
        )
    )
    params += model_config.num_layers * 3 * model_config.hidden_size * model_config.feed_forward_size
    params += (model_config.num_layers * 2 + 1) * model_config.hidden_size

    # Mixed precision keeps FP32 master weights. 4 bytes weights + 4 gradients
    # + 8 AdamW moments = 16 bytes per parameter.
    parameter_bytes = params * 16
    # Activation allowance scales with microbatch, sequence, width, and depth.
    activation_bytes = (
        training_config.micro_batch_size
        * training_config.sequence_length
        * model_config.hidden_size
        * model_config.num_layers
        * 16
    )
    total_bytes = parameter_bytes + activation_bytes
    return {
        "estimated_total_mb": max(1, (total_bytes + 999_999) // 1_000_000),
        "estimated_parameter_state_mb": max(1, (parameter_bytes + 999_999) // 1_000_000),
        "estimated_activation_mb": max(1, (activation_bytes + 999_999) // 1_000_000),
    }


class DeviceManager:
    """Resolve the requested device, validate precision, and check VRAM."""

    def hardware(self) -> HardwareInfo:
        return detect_hardware()

    def resolve(
        self,
        requested_device: str,
        precision: str,
        *,
        allow_cpu_fallback: bool,
        model_config: ModelConfig,
        training_config: TrainingConfig,
    ) -> DeviceSelection:
        hardware = self.hardware()
        if not hardware.torch_installed:
            raise TrainingEngineError(
                "training_worker_dependency_missing",
                "PyTorch is not installed on this worker. Install the worker extra before training.",
            )

        requested = requested_device.strip().lower()
        fallback_used = False
        fallback_reason: str | None = None
        reason: str

        if requested == "auto":
            if hardware.cuda_available and hardware.cuda_device_count > 0:
                assigned = "cuda:0"
                reason = "Automatic detection selected the first available CUDA device."
            else:
                assigned = "cpu"
                reason = "Automatic detection found no available CUDA device and selected CPU."
        elif requested == "cpu":
            assigned = "cpu"
            reason = "CPU was requested explicitly."
        else:
            index = int(requested.split(":", 1)[1]) if ":" in requested else 0
            if hardware.cuda_available and index < hardware.cuda_device_count:
                assigned = f"cuda:{index}"
                reason = f"CUDA device cuda:{index} was requested explicitly."
            else:
                if allow_cpu_fallback:
                    assigned = "cpu"
                    fallback_used = True
                    fallback_reason = (
                        f"Requested device '{requested}' is not available on this worker; "
                        "CPU fallback was explicitly enabled."
                    )
                    reason = fallback_reason
                elif not hardware.cuda_available:
                    raise TrainingEngineError(
                        "training_cuda_unavailable",
                        "CUDA was requested but is not available on this worker. "
                        "Choose CPU explicitly or enable CPU fallback.",
                    )
                else:
                    raise TrainingEngineError(
                        "training_device_unavailable",
                        f"Requested CUDA device '{requested}' does not exist on this worker.",
                    )

        # Validate precision on the resolved device before touching model state.
        PrecisionManager(assigned, precision)

        memory = estimate_memory_mb(model_config, training_config)
        if assigned.startswith("cuda"):
            import torch  # type: ignore

            index = int(assigned.split(":", 1)[1]) if ":" in assigned else 0
            try:
                free_bytes, _total = torch.cuda.mem_get_info(index)
                free_mb = int(free_bytes // 1_000_000)
            except Exception as exc:
                raise TrainingEngineError(
                    "training_device_init_failed",
                    f"CUDA device '{assigned}' could not be queried: {type(exc).__name__}.",
                ) from None
            memory["available_vram_mb"] = free_mb
            if free_mb < memory["estimated_total_mb"]:
                raise TrainingEngineError(
                    "training_insufficient_vram",
                    (
                        f"Not enough free VRAM on {assigned}: estimated "
                        f"{memory['estimated_total_mb']:,} MB needed, {free_mb:,} MB free. "
                        "Reduce batch size, sequence length, or choose CPU."
                    ),
                    details=memory,
                )
            try:
                torch.cuda.set_device(index)
            except Exception as exc:
                raise TrainingEngineError(
                    "training_device_init_failed",
                    f"CUDA device '{assigned}' could not be initialized: {type(exc).__name__}.",
                ) from None
        else:
            memory["available_vram_mb"] = None

        return DeviceSelection(
            requested_device=requested,
            assigned_device=assigned,
            device_type="cuda" if assigned.startswith("cuda") else "cpu",
            precision=precision,
            cpu_fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            selection_reason=reason,
            torch_version=hardware.torch_version,
            cuda_version=hardware.cuda_version,
            cuda_available=hardware.cuda_available,
            memory_estimate=memory,
        )

"""Precision management: FP32, BF16 autocast, and FP16 with gradient scaling."""

from __future__ import annotations

from typing import Any

from app.engine.training.errors import TrainingEngineError

PRECISION_OPTIONS = ("fp32", "bf16", "fp16")


class PrecisionManager:
    """Validate and apply the requested numeric precision on one device.

    Weights stay in FP32 for mixed-precision training. BF16 and FP16 use
    autocast, and FP16 on CUDA uses gradient scaling. Unsupported combinations
    fail before training instead of silently changing precision.
    """

    def __init__(self, device: str, precision: str) -> None:
        import torch  # type: ignore

        self._torch = torch
        self.device = device
        self.precision = precision
        self.device_type = "cuda" if device.startswith("cuda") else "cpu"
        self.amp_dtype = self._validate(precision, device, torch)
        self.enabled = precision != "fp32"
        self.scaler = None
        if precision == "fp16":
            self.scaler = self._make_scaler(torch)

    @staticmethod
    def _validate(precision: str, device: str, torch: Any) -> Any:
        if precision not in PRECISION_OPTIONS:
            raise TrainingEngineError(
                "training_precision_unsupported",
                f"Unsupported precision '{precision}'. Choose fp32, bf16, or fp16.",
            )
        if precision == "fp32":
            return torch.float32
        if device.startswith("cuda"):
            if not torch.cuda.is_available():
                raise TrainingEngineError(
                    "training_cuda_unavailable",
                    "CUDA precision was requested but CUDA is not available on this worker.",
                )
            if precision == "bf16":
                supported = getattr(torch.cuda, "is_bf16_supported", None)
                if callable(supported) and not supported():
                    raise TrainingEngineError(
                        "training_precision_unsupported",
                        "BF16 was requested but this CUDA device does not support BF16.",
                    )
                return torch.bfloat16
            return torch.float16
        # CPU
        if precision == "fp16":
            raise TrainingEngineError(
                "training_precision_unsupported",
                "FP16 is not supported on CPU. Choose fp32, bf16, or a CUDA device.",
            )
        if precision == "bf16":
            try:
                autocast_available = torch.amp.autocast_mode.is_autocast_available("cpu")
            except Exception:
                autocast_available = False
            if not autocast_available:
                raise TrainingEngineError(
                    "training_precision_unsupported",
                    "BF16 autocast is not supported by this PyTorch CPU build.",
                )
            return torch.bfloat16
        return torch.float32

    def _make_scaler(self, torch: Any) -> Any:
        if self.device_type != "cuda":
            return None
        try:
            return torch.amp.GradScaler("cuda", enabled=True)
        except TypeError:  # pragma: no cover - older torch compatibility
            return torch.cuda.amp.GradScaler(enabled=True)

    def autocast(self):
        torch = self._torch
        return torch.amp.autocast(
            device_type=self.device_type,
            dtype=self.amp_dtype,
            enabled=self.enabled,
        )

    def backward(self, loss: Any) -> None:
        if self.scaler is not None:
            self.scaler.scale(loss).backward()
        else:
            loss.backward()

    def unscale(self, optimizer: Any) -> None:
        if self.scaler is not None:
            self.scaler.unscale_(optimizer)

    def step(self, optimizer: Any) -> None:
        if self.scaler is not None:
            self.scaler.step(optimizer)
            self.scaler.update()
        else:
            optimizer.step()

    def metadata(self) -> dict[str, Any]:
        return {
            "precision": self.precision,
            "autocast": self.enabled,
            "amp_dtype": str(self.amp_dtype).replace("torch.", ""),
            "gradient_scaler": self.scaler is not None,
            "weights_dtype": "float32",
            "device": self.device,
            "torch_version": str(getattr(self._torch, "__version__", "")),
            "cuda_version": (
                str(self._torch.version.cuda)
                if getattr(getattr(self._torch, "version", None), "cuda", None)
                else None
            ),
        }

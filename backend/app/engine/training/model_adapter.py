"""Model adapter that builds trainable models through M1 initialization."""

from __future__ import annotations

from typing import Any

from app.engine.training.errors import TrainingEngineError
from app.schemas.model import ModelConfig


class ModelAdapter:
    """Bridge the architecture registry and M1 initialization to training."""

    def __init__(self, config: ModelConfig, *, seed: int, device: str) -> None:
        self.config = config
        self.seed = seed
        self.device = device
        self.result: Any = None
        self.model: Any = None

    def build(self) -> Any:
        # Lazy imports keep API modules free of PyTorch and architecture builders.
        from app.engine.initialization import InitializationError, initialize_model
        from app.engine.registry import ArchitectureError

        try:
            result = initialize_model(
                self.config, seed=self.seed, device=self.device, dtype="float32"
            )
        except (InitializationError, ArchitectureError) as exc:
            message = str(exc).strip().splitlines()[0] if str(exc).strip() else "Model initialization failed."
            raise TrainingEngineError("training_model_init_failed", message[:300]) from None
        self.result = result
        self.model = result.model
        if not hasattr(self.model, "parameters"):
            raise TrainingEngineError(
                "training_model_init_failed", "The model builder did not return a parameterized model."
            )
        return self.model

    def summary(self) -> dict[str, Any]:
        if self.result is None:
            return {}
        provenance = dict(self.result.provenance)
        provenance["precision_note"] = (
            "M1 initialized weights in float32 on the selected device; precision management "
            "applies autocast/gradient scaling without modifying M1 provenance."
        )
        return {
            "actual_param_count": self.result.actual_param_count,
            "estimated_param_count": self.result.estimated_param_count,
            "param_breakdown": dict(self.result.param_breakdown),
            "config_hash": self.result.config_hash,
            "architecture_metadata": dict(self.result.architecture_metadata),
            "initialization_provenance": provenance,
        }

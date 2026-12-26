"""WorkerCapabilities: collect, validate, and inspect worker capability reports."""

from __future__ import annotations

from typing import Any

from app.schemas.worker import WorkerCapabilitiesPayload, WorkerUtilizationPayload
from app.worker.resource_monitor import WorkerResourceMonitor


class WorkerCapabilities:
    """Validated capabilities for one worker. Never stores arbitrary untrusted JSON."""

    def __init__(self, monitor: WorkerResourceMonitor | None = None) -> None:
        self.monitor = monitor or WorkerResourceMonitor()

    def collect(self) -> WorkerCapabilitiesPayload:
        raw = self.monitor.collect_capabilities()
        return WorkerCapabilitiesPayload.model_validate(raw)

    def validate(self, payload: dict[str, Any]) -> WorkerCapabilitiesPayload:
        return WorkerCapabilitiesPayload.model_validate(payload)

    def validate_utilization(self, payload: dict[str, Any]) -> WorkerUtilizationPayload:
        return WorkerUtilizationPayload.model_validate(payload)

    @staticmethod
    def supports(
        capabilities: WorkerCapabilitiesPayload,
        *,
        architecture: str,
        strategy: str,
        precision: str,
        gpu_required: bool = False,
    ) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if not capabilities.torch_installed:
            reasons.append("PyTorch is not installed on this worker.")
        if architecture not in capabilities.supported_architectures:
            reasons.append(f"Architecture '{architecture}' is not supported.")
        if strategy not in capabilities.supported_strategies:
            reasons.append(f"Strategy '{strategy}' is not supported.")
        if precision not in capabilities.precisions:
            reasons.append(f"Precision '{precision}' is not supported.")
        if gpu_required:
            if not capabilities.cuda_available:
                reasons.append("CUDA is not available on this worker.")
            elif not any(gpu.available for gpu in capabilities.gpu_info):
                reasons.append("No available GPU is reported by this worker.")
        return (not reasons, reasons)

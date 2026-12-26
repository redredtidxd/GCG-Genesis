"""Hardware detection for the Training Center.

This module is import-safe without PyTorch installed. PyTorch is imported only
inside :func:`detect_hardware`, so the ordinary API process keeps starting
without worker dependencies.
"""

from __future__ import annotations

import platform
import socket
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class DeviceInfo:
    device: str
    kind: str
    name: str
    total_memory_mb: int | None = None
    free_memory_mb: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class HardwareInfo:
    torch_installed: bool
    torch_version: str | None = None
    cuda_available: bool = False
    cuda_version: str | None = None
    cuda_device_count: int = 0
    devices: list[DeviceInfo] = field(default_factory=list)
    message: str = ""
    hostname: str = ""

    def as_dict(self) -> dict:
        return {
            "torch_installed": self.torch_installed,
            "torch_version": self.torch_version,
            "cuda_available": self.cuda_available,
            "cuda_version": self.cuda_version,
            "cuda_device_count": self.cuda_device_count,
            "devices": [device.as_dict() for device in self.devices],
            "message": self.message,
            "hostname": self.hostname,
        }


def _safe_hostname() -> str:
    try:
        return socket.gethostname()[:120]
    except OSError:  # pragma: no cover - platform defensive
        return ""


def detect_hardware() -> HardwareInfo:
    """Return detected and currently available compute devices.

    CPU is always listed as available when PyTorch can be imported. CUDA devices
    are listed only when PyTorch reports CUDA available and the device query
    succeeds. Detection never changes device state or starts work.
    """

    hostname = _safe_hostname()
    cpu_name = platform.processor() or platform.machine() or "CPU"
    try:
        import torch  # type: ignore
    except ImportError:
        return HardwareInfo(
            torch_installed=False,
            devices=[],
            message=(
                "PyTorch is not installed in this process. Install the worker extra "
                "to execute training jobs on this machine."
            ),
            hostname=hostname,
        )

    devices: list[DeviceInfo] = [
        DeviceInfo(device="cpu", kind="cpu", name=cpu_name)
    ]
    cuda_available = False
    cuda_device_count = 0
    cuda_version: str | None = None
    try:
        cuda_version = getattr(torch.version, "cuda", None)
        cuda_available = bool(torch.cuda.is_available())
        if cuda_available:
            cuda_device_count = int(torch.cuda.device_count())
            for index in range(cuda_device_count):
                try:
                    props = torch.cuda.get_device_properties(index)
                    total_mb = int(props.total_memory // (1024 * 1024))
                    free_mb: int | None = None
                    try:
                        free_bytes, _total = torch.cuda.mem_get_info(index)
                        free_mb = int(free_bytes // (1024 * 1024))
                    except Exception:
                        free_mb = None
                    devices.append(
                        DeviceInfo(
                            device=f"cuda:{index}",
                            kind="cuda",
                            name=str(props.name),
                            total_memory_mb=total_mb,
                            free_memory_mb=free_mb,
                        )
                    )
                except Exception:
                    continue
    except Exception:
        cuda_available = False
        cuda_device_count = 0

    message = (
        f"PyTorch {torch.__version__} detected. CUDA is available with "
        f"{cuda_device_count} device(s)."
        if cuda_available
        else f"PyTorch {torch.__version__} detected. CUDA is not available; CPU is available."
    )
    return HardwareInfo(
        torch_installed=True,
        torch_version=str(torch.__version__),
        cuda_available=cuda_available,
        cuda_version=str(cuda_version) if cuda_version else None,
        cuda_device_count=cuda_device_count,
        devices=devices,
        message=message,
        hostname=hostname,
    )

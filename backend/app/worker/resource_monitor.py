"""WorkerResourceMonitor: real host resource measurements.

Missing measurements are returned as ``None`` and never as zero. GPU detection
uses ``nvidia-smi`` when available; GPU availability still requires PyTorch CUDA
to be enabled, so a detected GPU is never reported as available on its own.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def _windows_memory() -> tuple[int | None, int | None]:
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None, None
        total_mb = int(status.ullTotalPhys // (1024 * 1024))
        available_mb = int(status.ullAvailPhys // (1024 * 1024))
        used_mb = max(0, total_mb - available_mb)
        return used_mb, total_mb
    except Exception:
        return None, None


def _linux_memory() -> tuple[int | None, int | None]:
    try:
        values: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                if ":" not in line:
                    continue
                key, rest = line.split(":", 1)
                parts = rest.strip().split()
                if parts and parts[0].isdigit():
                    values[key] = int(parts[0]) // 1024
        total = values.get("MemTotal")
        available = values.get("MemAvailable")
        if total is None:
            return None, None
        used = max(0, total - available) if available is not None else None
        return used, total
    except Exception:
        return None, None


def memory_usage_mb() -> tuple[int | None, int | None, int | None]:
    """Return (used_mb, available_mb, total_mb), with None where unavailable."""

    used = available = total = None
    if sys.platform.startswith("win"):
        used, total = _windows_memory()
        if used is not None and total is not None:
            available = max(0, total - used)
    elif sys.platform.startswith("linux"):
        used, total = _linux_memory()
        if used is not None and total is not None:
            available = max(0, total - used)
    if total is None:
        try:
            import psutil  # type: ignore

            vm = psutil.virtual_memory()
            total = int(vm.total // (1024 * 1024))
            available = int(vm.available // (1024 * 1024))
            used = int(vm.used // (1024 * 1024))
        except Exception:
            pass
    return used, available, total


def _windows_cpu_times() -> tuple[int, int, int] | None:
    try:
        idle = ctypes.c_ulonglong()
        kernel = ctypes.c_ulonglong()
        user = ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return None
        return int(idle.value), int(kernel.value), int(user.value)
    except Exception:
        return None


def _linux_cpu_times() -> tuple[int, int, int] | None:
    try:
        with open("/proc/stat", "r", encoding="utf-8") as handle:
            first = handle.readline().strip().split()
        if not first or first[0] != "cpu":
            return None
        values = [int(item) for item in first[1:9]]
        while len(values) < 8:
            values.append(0)
        idle = values[3] + values[4]
        total = sum(values[:8])
        return idle, 0, total
    except Exception:
        return None


def cpu_utilization_percent(sample_seconds: float = 0.1) -> float | None:
    """Measure real CPU utilization over a short interval, or return None."""

    def read() -> tuple[int, int, int] | None:
        if sys.platform.startswith("win"):
            return _windows_cpu_times()
        if sys.platform.startswith("linux"):
            return _linux_cpu_times()
        return None

    first = read()
    if first is None:
        try:
            import psutil  # type: ignore

            return round(float(psutil.cpu_percent(interval=sample_seconds)), 1)
        except Exception:
            return None
    time.sleep(max(0.02, min(sample_seconds, 0.5)))
    second = read()
    if second is None:
        return None
    idle_delta = second[0] - first[0]
    if sys.platform.startswith("win"):
        kernel_delta = second[1] - first[1]
        user_delta = second[2] - first[2]
        total_delta = kernel_delta + user_delta
        if total_delta <= 0:
            return None
        return round(max(0.0, min(100.0, (1.0 - idle_delta / total_delta) * 100.0)), 1)
    # Linux tuple stores (idle, 0, total)
    total_delta = second[2] - first[2]
    if total_delta <= 0:
        return None
    return round(max(0.0, min(100.0, (1.0 - idle_delta / total_delta) * 100.0)), 1)


def disk_usage_mb(path: str | Path | None = None) -> tuple[int | None, int | None]:
    try:
        target = Path(path) if path else Path.cwd()
        usage = shutil.disk_usage(target)
        return int(usage.free // (1024 * 1024)), int(usage.total // (1024 * 1024))
    except Exception:
        return None, None


def _nvidia_smi_rows() -> list[dict[str, Any]] | None:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None
    query = (
        "index,name,memory.total,memory.used,utilization.gpu,temperature.gpu"
    )
    try:
        completed = subprocess.run(
            [
                executable,
                f"--query-gpu={query}",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    rows: list[dict[str, Any]] = []
    for line in completed.stdout.splitlines():
        parts = [item.strip() for item in line.split(",")]
        if len(parts) < 6:
            continue
        try:
            index = int(parts[0])
            name = parts[1][:120] or f"GPU {index}"
            total_mb = int(float(parts[2]))
            used_raw = parts[3]
            util_raw = parts[4]
            temp_raw = parts[5]
            used_mb = None if used_raw.upper().startswith("[") else int(float(used_raw))
            util = None if util_raw.upper().startswith("[") else float(util_raw)
            temp = None if temp_raw.upper().startswith("[") else float(temp_raw)
        except (ValueError, IndexError):
            continue
        if total_mb <= 0:
            continue
        if used_mb is not None and used_mb > total_mb:
            used_mb = total_mb
        if util is not None:
            util = max(0.0, min(100.0, util))
        if temp is not None and not (-40 <= temp <= 150):
            temp = None
        rows.append(
            {
                "index": index,
                "name": name,
                "memory_total_mb": total_mb,
                "memory_used_mb": used_mb,
                "utilization_percent": util,
                "temperature_c": temp,
            }
        )
    return rows


def _torch_cuda_state() -> dict[str, Any]:
    state: dict[str, Any] = {
        "torch_installed": False,
        "torch_version": None,
        "cuda_available": False,
        "cuda_version": None,
        "cuda_device_count": 0,
        "capabilities": {},
    }
    try:
        import torch  # type: ignore
    except Exception:
        return state
    state["torch_installed"] = True
    state["torch_version"] = str(getattr(torch, "__version__", ""))[:32] or None
    try:
        state["cuda_version"] = (
            str(torch.version.cuda)[:32] if getattr(torch.version, "cuda", None) else None
        )
        cuda_available = bool(torch.cuda.is_available())
        state["cuda_available"] = cuda_available
        if cuda_available:
            count = int(torch.cuda.device_count())
            state["cuda_device_count"] = count
            for index in range(count):
                try:
                    major, minor = torch.cuda.get_device_capability(index)
                    state["capabilities"][index] = f"{int(major)}.{int(minor)}"
                except Exception:
                    pass
    except Exception:
        state["cuda_available"] = False
    return state


class WorkerResourceMonitor:
    """Collect validated worker capability and utilization structures."""

    def __init__(self, *, disk_path: str | Path | None = None) -> None:
        self.disk_path = disk_path or os.getcwd()

    def collect_capabilities(self) -> dict[str, Any]:
        from app import __version__
        from app.engine.registry import default_registry
        from app.engine.training.registries import training_strategy_catalog

        memory_used, memory_available, memory_total = memory_usage_mb()
        if memory_total is None or memory_total < 128:
            raise RuntimeError(
                "Worker could not measure total system RAM for capability validation."
            )
        cuda = _torch_cuda_state()
        gpu_rows = _nvidia_smi_rows() or []
        gpus: list[dict[str, Any]] = []
        for row in gpu_rows:
            index = int(row["index"])
            cuda_capability = cuda["capabilities"].get(index)
            gpus.append(
                {
                    **row,
                    "cuda_capability": cuda_capability,
                    "available": bool(cuda["cuda_available"] and index < cuda["cuda_device_count"]),
                }
            )
        precisions: list[str] = []
        if cuda["torch_installed"]:
            precisions.append("fp32")
            try:
                import torch  # type: ignore

                if cuda["cuda_available"]:
                    if bool(getattr(torch.cuda, "is_bf16_supported", lambda: False)()):
                        precisions.append("bf16")
                    precisions.append("fp16")
                else:
                    try:
                        if torch.amp.autocast_mode.is_autocast_available("cpu"):
                            precisions.append("bf16")
                    except Exception:
                        pass
            except Exception:
                pass
        capabilities = {
            "worker_version": __version__,
            "os_name": (platform.system() or "unknown")[:64],
            "os_version": (platform.release() or "")[:64],
            "architecture": (platform.machine() or "unknown")[:32],
            "cpu_model": (platform.processor() or "")[:160],
            "cpu_count": int(os.cpu_count() or 1),
            "ram_total_mb": int(memory_total),
            "gpu_info": gpus,
            "cuda_available": bool(cuda["cuda_available"]),
            "cuda_version": cuda["cuda_version"],
            "cuda_capability": cuda["capabilities"].get(0),
            "torch_installed": bool(cuda["torch_installed"]),
            "torch_version": cuda["torch_version"],
            "precisions": precisions,
            "supported_architectures": sorted(default_registry.keys()),
            "supported_strategies": sorted(
                str(item["key"]) for item in training_strategy_catalog()
            ),
        }
        from app.schemas.worker import WorkerCapabilitiesPayload

        return WorkerCapabilitiesPayload.model_validate(capabilities).model_dump(mode="json")

    def collect_utilization(
        self,
        *,
        process_status: str = "idle",
        sample_cpu: bool = True,
    ) -> dict[str, Any]:
        cpu = cpu_utilization_percent() if sample_cpu else None
        ram_used, ram_available, _ram_total = memory_usage_mb()
        disk_free, disk_total = disk_usage_mb(self.disk_path)
        cuda = _torch_cuda_state()
        gpu_rows = _nvidia_smi_rows()
        gpus: list[dict[str, Any]] = []
        for row in gpu_rows or []:
            index = int(row["index"])
            gpus.append(
                {
                    "index": index,
                    "utilization_percent": row.get("utilization_percent"),
                    "memory_used_mb": row.get("memory_used_mb"),
                    "memory_total_mb": row.get("memory_total_mb"),
                    "temperature_c": row.get("temperature_c"),
                    "available": bool(cuda["cuda_available"] and index < cuda["cuda_device_count"]),
                }
            )
        payload = {
            "cpu_utilization_percent": cpu,
            "ram_used_mb": ram_used,
            "ram_available_mb": ram_available,
            "disk_free_mb": disk_free,
            "disk_total_mb": disk_total,
            "gpus": gpus,
            "process_status": process_status,
        }
        from app.schemas.worker import WorkerUtilizationPayload

        return WorkerUtilizationPayload.model_validate(payload).model_dump(mode="json")

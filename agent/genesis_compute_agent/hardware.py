"""Real hardware and runtime detection. Missing values are None, never invented."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import AGENT_VERSION


# ----------------------------------------------------------------------
# OS / CPU / RAM
# ----------------------------------------------------------------------
def os_info() -> dict[str, str]:
    system = platform.system() or sys.platform
    if system == "Windows":
        name = "Windows"
        version = platform.version()
        release = platform.release()
        os_version = f"{release} (build {version})"[:64]
    elif system == "Linux":
        name = "Linux"
        release = platform.release()
        version = ""
        try:
            for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
                if line.startswith("PRETTY_NAME="):
                    version = line.split("=", 1)[1].strip().strip('"')
                    break
        except OSError:
            pass
        os_version = f"{version} {release}".strip()[:64] if version else release[:64]
    elif system == "Darwin":
        name = "macOS"
        os_version = f"{platform.mac_ver()[0]} ({platform.release()})"[:64]
    else:
        name = system[:64]
        os_version = platform.release()[:64]
    arch = (platform.machine() or "unknown")[:32]
    return {"os_name": name, "os_version": os_version, "architecture": arch}


def _windows_cpu_model() -> str:
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            value, _kind = winreg.QueryValueEx(key, "ProcessorNameString")
            return str(value).strip()
    except Exception:
        return ""


def _linux_cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith(("model name", "hardware", "processor\t")) and ":" in line:
                value = line.split(":", 1)[1].strip()
                if value and not value.isdigit():
                    return value
    except OSError:
        pass
    return ""


def _windows_physical_cores() -> int | None:
    try:
        kernel32 = ctypes.windll.kernel32
        GetLogicalProcessorInformationEx = kernel32.GetLogicalProcessorInformationEx
        GetLogicalProcessorInformationEx.argtypes = [
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ulong),
        ]
        GetLogicalProcessorInformationEx.restype = ctypes.c_int
        length = ctypes.c_ulong(0)
        GetLogicalProcessorInformationEx(0, None, ctypes.byref(length))
        if length.value > 0:
            buffer = (ctypes.c_byte * length.value)()
            actual = ctypes.c_ulong(length.value)
            if GetLogicalProcessorInformationEx(0, buffer, ctypes.byref(actual)):
                raw = bytes(buffer)
                offset = 0
                cores = 0
                while offset + 8 <= len(raw):
                    relationship = int.from_bytes(raw[offset : offset + 4], "little")
                    size = int.from_bytes(raw[offset + 4 : offset + 8], "little")
                    if size <= 0:
                        break
                    if relationship == 0:
                        cores += 1
                    offset += size
                if cores > 0:
                    return cores
    except Exception:
        pass
    # Real PowerShell/CIM fallback (e.g. if the Win32 call is unavailable).
    try:
        output = _run_quiet(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum",
            ],
            timeout=12,
        )
        value = int(str(output or "").strip().splitlines()[0])
        return value if value > 0 else None
    except Exception:
        return None


def _linux_physical_cores() -> int | None:
    try:
        cores: set[tuple[str, str]] = set()
        physical = core = None
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip():
                if physical is not None and core is not None:
                    cores.add((physical, core))
                physical = core = None
                continue
            if line.startswith("physical id"):
                physical = line.split(":", 1)[1].strip()
            elif line.startswith("core id"):
                core = line.split(":", 1)[1].strip()
        if physical is not None and core is not None:
            cores.add((physical, core))
        return len(cores) or None
    except OSError:
        return None


def cpu_info() -> dict[str, Any]:
    model = ""
    if sys.platform.startswith("win"):
        model = _windows_cpu_model()
    elif sys.platform.startswith("linux"):
        model = _linux_cpu_model()
    if not model:
        model = platform.processor() or platform.machine() or ""
    logical = os.cpu_count() or 1
    physical = None
    if sys.platform.startswith("win"):
        physical = _windows_physical_cores()
    elif sys.platform.startswith("linux"):
        physical = _linux_physical_cores()
    return {
        "cpu_model": model.strip()[:160],
        "cpu_count": int(logical),
        "cpu_physical_cores": int(physical) if physical else None,
    }


def memory_info() -> dict[str, Any]:
    total_mb: int | None = None
    available_mb: int | None = None
    if sys.platform.startswith("win"):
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
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total_mb = int(status.ullTotalPhys // (1024 * 1024))
                available_mb = int(status.ullAvailPhys // (1024 * 1024))
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        try:
            values: dict[str, int] = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if ":" not in line:
                    continue
                key, rest = line.split(":", 1)
                parts = rest.strip().split()
                if parts and parts[0].isdigit():
                    values[key] = int(parts[0]) // 1024
            total_mb = values.get("MemTotal")
            available_mb = values.get("MemAvailable")
        except OSError:
            pass
    used_mb = (
        max(0, total_mb - available_mb)
        if total_mb is not None and available_mb is not None
        else None
    )
    return {
        "ram_total_mb": int(total_mb) if total_mb else None,
        "ram_available_mb": int(available_mb) if available_mb is not None else None,
        "ram_used_mb": int(used_mb) if used_mb is not None else None,
    }


def cpu_utilization_percent(sample_seconds: float = 0.1) -> float | None:
    def read_times() -> tuple[int, int] | None:
        if sys.platform.startswith("win"):
            try:
                idle = ctypes.c_ulonglong()
                kernel = ctypes.c_ulonglong()
                user = ctypes.c_ulonglong()
                if not ctypes.windll.kernel32.GetSystemTimes(
                    ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
                ):
                    return None
                return int(idle.value), int(kernel.value + user.value)
            except Exception:
                return None
        if sys.platform.startswith("linux"):
            try:
                line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
                parts = [int(value) for value in line.split()[1:9]]
                while len(parts) < 8:
                    parts.append(0)
                idle = parts[3] + parts[4]
                return idle, sum(parts)
            except Exception:
                return None
        return None

    first = read_times()
    if first is None:
        try:
            import psutil  # type: ignore

            return round(float(psutil.cpu_percent(interval=sample_seconds)), 1)
        except Exception:
            return None
    import time

    time.sleep(max(0.02, min(sample_seconds, 0.5)))
    second = read_times()
    if second is None:
        return None
    idle_delta = second[0] - first[0]
    total_delta = second[1] - first[1]
    if total_delta <= 0:
        return None
    return round(max(0.0, min(100.0, (1.0 - idle_delta / total_delta) * 100.0)), 1)


def disk_info(path: str | Path | None = None) -> dict[str, int | None]:
    try:
        usage = shutil.disk_usage(str(path) if path else str(Path.home()))
        return {
            "disk_free_mb": int(usage.free // (1024 * 1024)),
            "disk_total_mb": int(usage.total // (1024 * 1024)),
        }
    except OSError:
        return {"disk_free_mb": None, "disk_total_mb": None}


# ----------------------------------------------------------------------
# GPU via nvidia-smi (no invented values) and optional WMI fallback
# ----------------------------------------------------------------------
def _run_quiet(command: list[str], timeout: int = 8) -> str | None:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            return None
        return completed.stdout
    except (OSError, subprocess.SubprocessError):
        return None


def nvidia_gpus() -> list[dict[str, Any]]:
    executable = shutil.which("nvidia-smi")
    if not executable and sys.platform.startswith("win"):
        candidate = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        return []
    fields = "index,name,memory.total,memory.used,utilization.gpu,temperature.gpu,driver_version,compute_cap"
    output = _run_quiet(
        [executable, f"--query-gpu={fields}", "--format=csv,noheader,nounits"]
    )
    if not output:
        return []

    def _number(value: str) -> float | None:
        try:
            return float(value.strip())
        except ValueError:
            return None

    gpus: list[dict[str, Any]] = []
    for line in output.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 8 or not parts[0].isdigit():
            continue
        try:
            total = int(float(parts[2]))
        except ValueError:
            continue
        if total <= 0:
            continue
        used = _number(parts[3])
        util = _number(parts[4])
        temp = _number(parts[5])
        compute_cap = parts[7] if parts[7] and parts[7] not in ("[N/A]", "N/A") else None
        if compute_cap and not compute_cap.replace(".", "").isdigit():
            compute_cap = None
        gpus.append(
            {
                "index": int(parts[0]),
                "name": parts[1][:120] or "NVIDIA GPU",
                "memory_total_mb": total,
                "memory_used_mb": int(used) if used is not None else None,
                "utilization_percent": util,
                "temperature_c": temp,
                "cuda_capability": compute_cap,
                "driver_version": parts[6][:32] if parts[6] not in ("N/A", "[N/A]") else None,
                "available": False,
            }
        )
    return sorted(gpus, key=lambda item: item["index"])


def _windows_wmi_gpus() -> list[dict[str, Any]]:
    if not sys.platform.startswith("win"):
        return []
    script = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress"
    )
    output = _run_quiet(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout=12
    )
    if not output:
        return []
    try:
        data = json.loads(output)
    except ValueError:
        return []
    items = data if isinstance(data, list) else [data]
    gpus: list[dict[str, Any]] = []
    index = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        if not name:
            continue
        # Filter virtual display adapters without real compute relevance only when
        # their name is clearly a basic display driver.
        lower = name.lower()
        if any(token in lower for token in ("basic display", "remote display", "virtual desktop")):
            continue
        adapter_ram = item.get("AdapterRAM")
        try:
            ram_mb = int(adapter_ram) // (1024 * 1024) if adapter_ram else 0
        except (TypeError, ValueError):
            ram_mb = 0
        if ram_mb <= 0:
            # WMI AdapterRAM is unreliable/zero for many modern GPUs; do not invent VRAM.
            continue
        gpus.append(
            {
                "index": index,
                "name": name[:120],
                "memory_total_mb": ram_mb,
                "memory_used_mb": None,
                "utilization_percent": None,
                "temperature_c": None,
                "cuda_capability": None,
                "driver_version": str(item.get("DriverVersion") or "")[:32] or None,
                "available": False,
            }
        )
        index += 1
    return gpus


# ----------------------------------------------------------------------
# Optional PyTorch runtime probe (separate Python interpreter)
# ----------------------------------------------------------------------
_RUNTIME_PROBE = r"""
import json, platform
result = {"torch_installed": False, "torch_version": None, "cuda_available": False,
          "cuda_version": None, "cuda_capability": None, "bf16_supported": False,
          "devices": [], "python_version": platform.python_version()}
try:
    import torch
    result["torch_installed"] = True
    result["torch_version"] = str(torch.__version__)
    result["python_version"] = platform.python_version()
    result["cuda_capability"] = None
    if torch.cuda.is_available():
        result["cuda_available"] = True
        result["cuda_version"] = getattr(torch.version, "cuda", None)
        try:
            result["bf16_supported"] = bool(torch.cuda.is_bf16_supported())
        except Exception:
            result["bf16_supported"] = False
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            result["devices"].append({
                "index": index,
                "name": str(props.name)[:120],
                "memory_total_mb": int(props.total_memory // (1024 * 1024)),
                "cuda_capability": f"{props.major}.{props.minor}",
            })
        if result["devices"]:
            result["cuda_capability"] = result["devices"][0]["cuda_capability"]
except Exception as exc:
    result["error"] = type(exc).__name__
print("GENESIS_RUNTIME_JSON=" + json.dumps(result))
"""


def default_runtime_python(configured: str = "") -> str:
    candidate = (configured or os.environ.get("GENESIS_AGENT_PYTHON", "")).strip()
    if candidate:
        return candidate
    if getattr(sys, "frozen", False):
        return ""
    return sys.executable


def probe_runtime(python_executable: str) -> dict[str, Any]:
    base: dict[str, Any] = {
        "runtime_python": python_executable or None,
        "torch_installed": False,
        "torch_version": None,
        "cuda_available": False,
        "cuda_version": None,
        "cuda_capability": None,
        "bf16_supported": False,
        "devices": [],
        "python_version": None,
    }
    if not python_executable:
        return base
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "WINDIR": os.environ.get("WINDIR", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        completed = subprocess.run(
            [python_executable, "-c", _RUNTIME_PROBE],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        base["error"] = "runtime_probe_failed"
        return base
    for line in (completed.stdout or "").splitlines():
        if line.startswith("GENESIS_RUNTIME_JSON="):
            try:
                parsed = json.loads(line.split("=", 1)[1])
                if isinstance(parsed, dict):
                    base.update({key: parsed.get(key, base[key]) for key in base})
                    base["runtime_python"] = python_executable
            except ValueError:
                pass
            break
    else:
        if completed.returncode != 0:
            base["error"] = "runtime_probe_failed"
    return base


def detect_gpus(runtime: dict[str, Any]) -> list[dict[str, Any]]:
    gpus = nvidia_gpus()
    if not gpus:
        gpus = _windows_wmi_gpus()
    cuda_devices = runtime.get("devices") or []
    if cuda_devices and not gpus:
        gpus = [
            {
                "index": int(device["index"]),
                "name": device["name"],
                "memory_total_mb": int(device["memory_total_mb"]),
                "memory_used_mb": None,
                "utilization_percent": None,
                "temperature_c": None,
                "cuda_capability": device.get("cuda_capability"),
                "driver_version": None,
                "available": False,
            }
            for device in cuda_devices
        ]
    torch_cuda = bool(runtime.get("cuda_available")) and bool(runtime.get("torch_installed"))
    verified_names = {str(device.get("name", "")).lower() for device in cuda_devices}
    for gpu in gpus:
        verified = torch_cuda and (not verified_names or gpu["name"].lower() in verified_names)
        util = gpu.get("utilization_percent")
        used = gpu.get("memory_used_mb")
        total = gpu.get("memory_total_mb") or 0
        idle_enough = (util is None or util <= 10.0) and (
            used is None or total <= 0 or (used / total) <= 0.10
        )
        gpu["available"] = bool(verified and idle_enough)
        if not verified:
            gpu["available"] = False
    return gpus


def detect_hardware(python_runtime: str = "") -> dict[str, Any]:
    runtime_python = default_runtime_python(python_runtime)
    runtime = probe_runtime(runtime_python)
    gpus = detect_gpus(runtime)
    cpu = cpu_info()
    memory = memory_info()
    os_data = os_info()
    torch_installed = bool(runtime.get("torch_installed"))
    cuda_available = bool(runtime.get("cuda_available")) and torch_installed
    precisions: list[str] = []
    strategies: list[str] = []
    if torch_installed:
        precisions.append("fp32")
        strategies.append("cpu")
        if cuda_available:
            precisions.append("fp16")
            strategies.append("cuda")
            if runtime.get("bf16_supported"):
                precisions.append("bf16")
    capabilities = {
        "worker_version": AGENT_VERSION,
        "os_name": os_data["os_name"],
        "os_version": os_data["os_version"],
        "architecture": os_data["architecture"],
        "cpu_model": cpu["cpu_model"],
        "cpu_count": max(1, int(cpu["cpu_count"])),
        "ram_total_mb": int(memory["ram_total_mb"]) if memory["ram_total_mb"] else None,
        "gpu_info": gpus,
        "cuda_available": cuda_available,
        "cuda_version": runtime.get("cuda_version") or None,
        "cuda_capability": runtime.get("cuda_capability") or None,
        "torch_installed": torch_installed,
        "torch_version": runtime.get("torch_version") or None,
        "precisions": precisions,
        "supported_architectures": ["decoder_only_transformer"] if torch_installed else [],
        "supported_strategies": strategies,
    }
    return {
        "capabilities": capabilities,
        "runtime": runtime,
        "cpu_physical_cores": cpu.get("cpu_physical_cores"),
        "ram_available_mb": memory.get("ram_available_mb"),
        "python_runtime": runtime_python or None,
    }


def collect_utilization(process_status: str = "idle", work_path: str | None = None) -> dict[str, Any]:
    memory = memory_info()
    disk = disk_info(work_path)
    gpus = nvidia_gpus()
    return {
        "cpu_utilization_percent": cpu_utilization_percent(),
        "ram_used_mb": memory.get("ram_used_mb"),
        "ram_available_mb": memory.get("ram_available_mb"),
        "disk_free_mb": disk.get("disk_free_mb"),
        "disk_total_mb": disk.get("disk_total_mb"),
        "gpus": [
            {
                "index": gpu["index"],
                "utilization_percent": gpu.get("utilization_percent"),
                "memory_used_mb": gpu.get("memory_used_mb"),
                "memory_total_mb": gpu.get("memory_total_mb"),
                "temperature_c": gpu.get("temperature_c"),
                "available": gpu.get("utilization_percent") is None
                or gpu.get("utilization_percent") <= 10.0,
            }
            for gpu in gpus
        ],
        "process_status": process_status,
    }

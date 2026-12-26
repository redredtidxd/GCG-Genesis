"""CPU test worker executed in an isolated child process of the agent.

The child receives a work directory containing only spec.json, runs the fixed
SHA-256 benchmark, and writes status.json/result.json. It never receives the
worker credential or any Genesis URL.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import time
from pathlib import Path


def _atomic_write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _peak_memory_mb() -> int | None:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb
            ):
                return int(counters.PeakWorkingSetSize // (1024 * 1024))
            return None
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return int(usage // (1024 * 1024))
        return int(usage // 1024)
    except Exception:
        return None


def run_cpu_job(workdir: Path) -> int:
    workdir = workdir.resolve()
    status_path = workdir / "status.json"
    result_path = workdir / "result.json"
    try:
        spec = json.loads((workdir / "spec.json").read_text(encoding="utf-8"))
        if spec.get("mode") != "cpu_probe":
            raise RuntimeError("Unsupported job mode.")
        limits = spec.get("limits") or {}
        duration = max(1.0, min(60.0, float(limits.get("duration_seconds") or 5)))
        timeout = max(1.0, min(60.0, float(limits.get("timeout_seconds") or duration)))
        run_seconds = min(duration, timeout)
        try:
            threads = max(1, min(4, int(limits.get("cpu_threads") or 1)))
            os.sched_setaffinity(0, set(range(min(threads, os.cpu_count() or 1))))
        except Exception:
            pass
        started = time.monotonic()
        deadline = started + run_seconds
        digest = hashlib.sha256()
        iterations = 0
        progress = 5
        while True:
            for _ in range(512):
                digest.update(hashlib.sha256(f"genesis-compute-{iterations}".encode()).digest())
                iterations += 1
            now = time.monotonic()
            elapsed = now - started
            new_progress = 5 + int(60 * min(1.0, elapsed / run_seconds))
            if new_progress != progress:
                progress = new_progress
                _atomic_write(status_path, {"progress": progress, "message": "CPU SHA-256 benchmark"})
            if now >= deadline:
                break
        sample = digest.hexdigest()
        elapsed = time.monotonic() - started
        result = {
            "test_passed": bool(iterations > 0 and len(sample) == 64 and elapsed >= 0),
            "duration_ms": round(elapsed * 1000, 2),
            "cpu_iterations": int(iterations),
            "sha256_sample": sample,
            "device": "cpu",
            "torch_used": False,
            "torch_version": None,
            "gpu_name": None,
            "memory_peak_mb": _peak_memory_mb(),
        }
        _atomic_write(status_path, {"progress": 65, "message": "CPU benchmark finished"})
        _atomic_write(result_path, result)
        return 0
    except Exception as exc:
        _atomic_write(result_path, {"error": f"{type(exc).__name__}: {exc}"[:300], "test_passed": False})
        return 1


def main() -> int:
    if len(sys.argv) < 2:
        return 2
    return run_cpu_job(Path(sys.argv[1]))


if __name__ == "__main__":
    raise SystemExit(main())

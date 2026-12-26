"""Standalone PyTorch helper script written into the job work directory.

This script is executed by the user's configured Python runtime (which owns
PyTorch). It receives only the fixed allowlisted job spec, never a Genesis
token, and runs with the job work directory as its working directory and temp
directory.
"""

from __future__ import annotations

TORCH_WORKER_SOURCE = r'''"""Isolated PyTorch job helper for Genesis Compute Agent (fixed operations only)."""
import json
import math
import os
import stat
import sys
import time
from pathlib import Path


def atomic_write(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)


def main() -> int:
    workdir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd().resolve()
    spec = json.loads((workdir / "spec.json").read_text(encoding="utf-8"))
    mode = spec.get("mode")
    limits = spec.get("limits") or {}
    status_path = workdir / "torch_status.json"
    result_path = workdir / "torch_result.json"
    try:
        import torch

        threads = max(1, min(4, int(limits.get("cpu_threads") or 1)))
        try:
            torch.set_num_threads(threads)
        except Exception:
            pass
        requested = str(limits.get("device") or "auto")
        if mode == "hardware_probe":
            use_cuda = requested == "cuda" or (requested == "auto" and torch.cuda.is_available())
            if requested == "cuda" and not torch.cuda.is_available():
                raise RuntimeError("CUDA is not available in the configured PyTorch runtime.")
            device = "cuda" if (use_cuda and torch.cuda.is_available()) else "cpu"
            if requested == "cuda" and device != "cuda":
                raise RuntimeError("CUDA was requested but cannot be used.")
            started = time.monotonic()
            size = 128 if device == "cuda" else 64
            a = torch.randn(size, size, device=device)
            b = torch.randn(size, size, device=device)
            iterations = 24 if device == "cuda" else 8
            value = None
            for index in range(iterations):
                value = a @ b
                if device == "cuda":
                    torch.cuda.synchronize()
                atomic_write(status_path, {"progress": 40 + int(40 * (index + 1) / iterations), "message": "PyTorch " + device + " probe"})
            # Touch the result so the computation is not optimised away.
            checksum = float(value.sum().item()) if value is not None else 0.0
            if not math.isfinite(checksum):
                raise RuntimeError("PyTorch probe produced a non-finite result.")
            gpu_name = None
            if device == "cuda":
                gpu_name = str(torch.cuda.get_device_name(0))[:120]
            atomic_write(result_path, {
                "torch_used": True,
                "torch_version": str(torch.__version__)[:32],
                "gpu_name": gpu_name,
                "device": device,
                "test_passed": True,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
            })
            return 0
        if mode == "training_smoke":
            if requested == "cuda" and not torch.cuda.is_available():
                raise RuntimeError("CUDA was requested but is not available in this PyTorch runtime.")
            device = "cuda" if (requested in ("auto", "cuda") and torch.cuda.is_available()) else "cpu"
            steps = max(1, min(200, int(limits.get("steps") or 20)))
            timeout = max(1.0, float(limits.get("timeout_seconds") or 30))
            started = time.monotonic()
            torch.manual_seed(42)
            input_dim, hidden_dim, batch = 16, 32, 64
            weights = torch.randn(input_dim, 1, device=device)
            features = torch.randn(batch, input_dim, device=device)
            targets = features @ weights
            model = torch.nn.Sequential(
                torch.nn.Linear(input_dim, hidden_dim),
                torch.nn.ReLU(),
                torch.nn.Linear(hidden_dim, 1),
            ).to(device)
            optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
            loss_fn = torch.nn.MSELoss()
            losses = []
            completed = 0
            for step in range(steps):
                if time.monotonic() - started > timeout:
                    raise TimeoutError("Training probe exceeded its time limit.")
                optimizer.zero_grad()
                output = model(features)
                loss = loss_fn(output, targets)
                loss.backward()
                optimizer.step()
                if device == "cuda":
                    torch.cuda.synchronize()
                value = float(loss.item())
                if not math.isfinite(value):
                    raise RuntimeError("Training probe produced a non-finite loss.")
                losses.append(value)
                completed = step + 1
                atomic_write(status_path, {"progress": 5 + int(90 * completed / steps), "message": f"Training probe step {completed}/{steps}"})
            atomic_write(result_path, {
                "test_passed": bool(completed == steps and losses and all(math.isfinite(v) for v in losses)),
                "steps_completed": completed,
                "loss_start": float(losses[0]),
                "loss_end": float(losses[-1]),
                "device": device,
                "torch_version": str(torch.__version__)[:32],
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "parameter_count": int(sum(p.numel() for p in model.parameters())),
            })
            return 0
        raise RuntimeError("Unsupported torch operation.")
    except Exception as exc:
        atomic_write(result_path, {"test_passed": False, "error": f"{type(exc).__name__}: {exc}"[:300]})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

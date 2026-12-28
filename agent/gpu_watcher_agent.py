#!/usr/bin/env python3
"""Official GCG Genesis GPU Watcher agent.

Run this inside a compute runtime you control, such as a Google Colab notebook.
It pairs with Genesis using a one-time code that you enter, receives a temporary
agent token, and sends periodic heartbeats with hardware and runtime status.

What it does:
- Calls nvidia-smi to read GPU names, memory and utilization.
- Reports only that hardware/runtime information to your configured Genesis URL.

What it never does:
- It does not log in to Google, read private account data, or bypass Colab rules.
- It does not accept remote commands, start training jobs, or read user files.
- It does not persist the agent token on disk.

Environment variables:
  GENESIS_API_URL       Genesis base URL (for example https://genesis.example.com)
  GENESIS_PAIRING_CODE  One-time pairing code from the Genesis GPU Watcher page
  GENESIS_AGENT_INTERVAL Optional heartbeat seconds (minimum 5, otherwise server value)
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

AGENT_VERSION = "0.1.0"
DEFAULT_TIMEOUT_SECONDS = 10


class AgentError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def build_endpoint(api_url: str, path: str) -> str:
    base = api_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise AgentError("Genesis API URL must start with http:// or https://.")
    if not base.endswith("/api/v1"):
        base = f"{base}/api/v1"
    return f"{base}{path}"


def _request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "User-Agent": f"genesis-gpu-watcher/{AGENT_VERSION}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        message = f"HTTP {exc.code}"
        try:
            body = json.loads(exc.read().decode("utf-8"))
            error = body.get("error", {})
            if isinstance(error, dict) and isinstance(error.get("message"), str):
                message = f"{message}: {error['message']}"
        except Exception:
            pass
        raise AgentError(message, status=exc.code) from None
    except urllib.error.URLError as exc:
        raise AgentError(f"Cannot reach Genesis: {exc.reason}") from None
    except TimeoutError:
        raise AgentError("Genesis request timed out.") from None
    except json.JSONDecodeError:
        raise AgentError("Genesis returned a response that was not valid JSON.") from None


def parse_nvidia_smi(output: str) -> list[dict[str, Any]]:
    """Parse ``index, name, memory.total, memory.used, utilization.gpu`` CSV rows.

    Unavailable values (``[N/A]``, ``[Not Supported]``) become None so the server
    treats GPU availability as Unknown rather than guessing.
    """

    gpus: list[dict[str, Any]] = []
    seen_indexes: set[int] = set()
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            index = int(parts[0])
            total = int(float(parts[2]))
        except ValueError:
            continue
        if index < 0 or index > 15 or index in seen_indexes or total < 128:
            continue

        def optional_number(raw: str, *, integer: bool) -> int | float | None:
            if raw.startswith("[") or raw.lower() in {"n/a", "na", "none", ""}:
                return None
            try:
                value = float(raw) if not integer else int(float(raw))
            except ValueError:
                return None
            return value

        used = optional_number(parts[3], integer=True)
        utilization = optional_number(parts[4], integer=False)
        if used is not None:
            used = max(0, min(int(used), total))
        if utilization is not None:
            utilization = max(0.0, min(float(utilization), 100.0))
        seen_indexes.add(index)
        gpus.append(
            {
                "device_index": index,
                "name": parts[1][:120] or f"GPU {index}",
                "memory_total_mb": total,
                "memory_used_mb": used,
                "utilization_percent": utilization,
            }
        )
    return sorted(gpus, key=lambda item: item["device_index"])


def detect_gpus() -> list[dict[str, Any]]:
    """Return real GPU data from nvidia-smi, or an empty list when no tool/GPU exists."""

    executable = shutil.which("nvidia-smi")
    if executable is None:
        return []
    try:
        result = subprocess.run(
            [
                executable,
                "--query-gpu=index,name,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return parse_nvidia_smi(result.stdout)


def pair(api_url: str, pairing_code: str) -> dict[str, Any]:
    return _request_json(
        "POST",
        build_endpoint(api_url, "/compute/agent/pair"),
        {"pairing_code": pairing_code, "agent_version": AGENT_VERSION},
    )


def send_heartbeat(
    api_url: str,
    token: str,
    *,
    workload_kind: str = "idle",
) -> dict[str, Any]:
    payload = {
        "agent_version": AGENT_VERSION,
        "runtime_status": "active",
        "workload": {"kind": workload_kind},
        "gpus": detect_gpus(),
    }
    return _request_json(
        "POST",
        build_endpoint(api_url, "/compute/agent/heartbeat"),
        payload,
        token=token,
    )


def send_disconnect(api_url: str, token: str, reason: str) -> None:
    _request_json(
        "POST",
        build_endpoint(api_url, "/compute/agent/disconnect"),
        {"reason": reason, "runtime_status": "terminated"},
        token=token,
        timeout=5,
    )


def run(args: argparse.Namespace) -> int:
    api_url = args.api_url or os.environ.get("GENESIS_API_URL", "").strip()
    if not api_url:
        print("Set --api-url or GENESIS_API_URL to your Genesis URL.", file=sys.stderr)
        return 2
    pairing_code = (
        args.pairing_code or os.environ.get("GENESIS_PAIRING_CODE", "").strip()
    )
    if not pairing_code:
        pairing_code = getpass.getpass("Genesis pairing code: ").strip()
    if not pairing_code:
        print("A pairing code is required.", file=sys.stderr)
        return 2
    if pairing_code.startswith("gcg_wkr_enroll_") or pairing_code.startswith("gcg_wkr_"):
        print(
            "This is a Workers pairing code. GPU Watcher needs a code from GPU Watcher → "
            "Add environment; use Genesis Compute Agent with Workers codes instead.",
            file=sys.stderr,
        )
        return 2

    try:
        paired = pair(api_url, pairing_code)
    except AgentError as exc:
        print(f"Pairing failed: {exc}", file=sys.stderr)
        return 1
    token = paired["agent_token"]
    print(f"Paired with Genesis environment '{paired['environment_name']}'.")
    if args.once:
        gpus = detect_gpus()
        print(f"Detected {len(gpus)} GPU(s): {', '.join(gpu['name'] for gpu in gpus) or 'none'}")
    interval = int(paired.get("heartbeat_interval_seconds", 15))
    override = args.interval or os.environ.get("GENESIS_AGENT_INTERVAL")
    if override:
        try:
            interval = max(5, int(override))
        except ValueError:
            print("Ignoring invalid GENESIS_AGENT_INTERVAL / --interval value.", file=sys.stderr)

    try:
        while True:
            try:
                result = send_heartbeat(api_url, token, workload_kind=args.workload_kind)
                print(
                    f"{result.get('server_time', '')} heartbeat accepted "
                    f"(status={result.get('environment_status')})"
                )
            except AgentError as exc:
                if exc.status in (401, 403):
                    print(f"Genesis rejected the agent token: {exc}. Generate a new pairing code.", file=sys.stderr)
                    return 1
                if exc.status == 429:
                    print("Heartbeat rate limited; slowing down.", file=sys.stderr)
                else:
                    print(f"Heartbeat failed (will retry): {exc}", file=sys.stderr)
            if args.once:
                return 0
            time.sleep(interval)
    except KeyboardInterrupt:
        print("Stopping agent…")
        try:
            send_disconnect(api_url, token, "agent_stopped")
        except AgentError:
            pass
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Official GCG Genesis GPU Watcher agent")
    parser.add_argument("--api-url", help="Genesis base URL (or set GENESIS_API_URL)")
    parser.add_argument(
        "--pairing-code", help="One-time pairing code (or set GENESIS_PAIRING_CODE)"
    )
    parser.add_argument(
        "--interval", type=float, help="Seconds between heartbeats (minimum 5; default from server)"
    )
    parser.add_argument(
        "--workload-kind",
        choices=["idle", "unknown"],
        default="idle",
        help="Reported workload kind. This agent never starts jobs, so default is idle.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Send one heartbeat, print the detected hardware, and exit.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())

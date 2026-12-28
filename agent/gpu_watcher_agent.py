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
import urllib.parse
import urllib.request
from typing import Any

AGENT_VERSION = "0.1.0"
DEFAULT_TIMEOUT_SECONDS = 10


class AgentError(RuntimeError):
    def __init__(
        self, message: str, status: int | None = None, retry_after: int | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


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
        retry_after = None
        try:
            raw_retry = exc.headers.get("Retry-After") if exc.headers else None
            if raw_retry and raw_retry.strip().isdigit():
                retry_after = max(1, int(raw_retry.strip()))
        except Exception:
            retry_after = None
        try:
            body = json.loads(exc.read().decode("utf-8"))
            error = body.get("error", {})
            if isinstance(error, dict) and isinstance(error.get("message"), str):
                message = f"{message}: {error['message']}"
        except Exception:
            pass
        raise AgentError(message, status=exc.code, retry_after=retry_after) from None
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


def list_datasets(api_url: str, token: str) -> list[dict[str, Any]]:
    """List dataset versions owned by the account that paired this agent."""

    payload = _request_json(
        "GET", build_endpoint(api_url, "/compute/agent/datasets"), token=token
    )
    items = payload.get("items") if isinstance(payload, dict) else None
    return items if isinstance(items, list) else []


def download_dataset(
    api_url: str,
    token: str,
    dataset_id: str,
    version_id: str = "",
    *,
    target_dir: str = "genesis_dataset",
) -> str:
    """Download one authorized dataset version into the local runtime."""

    query = f"?version_id={urllib.parse.quote(version_id)}" if version_id else ""
    url = build_endpoint(
        api_url,
        f"/compute/agent/datasets/{urllib.parse.quote(dataset_id)}/download{query}",
    )
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": f"genesis-gpu-watcher/{AGENT_VERSION}",
            "Authorization": f"Bearer {token}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            filename = "dataset"
            disposition = response.headers.get("Content-Disposition", "")
            if "filename=" in disposition:
                filename = disposition.split("filename=", 1)[1].strip().strip('"')[:200]
            safe_name = "".join(
                char for char in os.path.basename(filename) if char.isalnum() or char in "._-"
            ) or "dataset"
            data = response.read()
    except urllib.error.HTTPError as exc:
        retry_after = None
        try:
            raw_retry = exc.headers.get("Retry-After") if exc.headers else None
            if raw_retry and raw_retry.strip().isdigit():
                retry_after = max(1, int(raw_retry.strip()))
        except Exception:
            retry_after = None
        raise AgentError(
            f"Dataset download failed with HTTP {exc.code}.",
            status=exc.code,
            retry_after=retry_after,
        ) from None
    except urllib.error.URLError as exc:
        raise AgentError(f"Cannot reach Genesis: {exc.reason}") from None
    folder = os.path.join(target_dir, dataset_id[:64] or "dataset")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, safe_name)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def select_dataset(api_url: str, token: str, selector: str) -> tuple[str, str]:
    """Resolve 'dataset_id' or 'dataset_id/version_id' or a list index."""

    items = list_datasets(api_url, token)
    if not items:
        raise AgentError("No datasets are available for this Genesis account.")
    selector = selector.strip()
    if selector.isdigit():
        index = int(selector) - 1
        if 0 <= index < len(items):
            chosen = items[index]
            return str(chosen["dataset_id"]), str(chosen["version_id"])
    dataset_id, _, version_id = selector.partition("/")
    matches = [item for item in items if str(item.get("dataset_id")) == dataset_id]
    if version_id:
        matches = [item for item in matches if str(item.get("version_id")) == version_id]
    if not matches:
        matches = [
            item
            for item in items
            if str(item.get("dataset_id")) == selector
            or str(item.get("version")) == selector
        ]
    if not matches:
        raise AgentError("The selected dataset was not found for this Genesis account.")
    chosen = matches[0]
    return str(chosen["dataset_id"]), str(chosen["version_id"])


def prompt_dataset(api_url: str, token: str) -> str:
    """Interactively choose an optional dataset when running in a notebook/terminal."""

    try:
        if not sys.stdin or not sys.stdin.isatty():
            return ""
        items = list_datasets(api_url, token)
        if not items:
            return ""
        print("Datasets available in your Genesis account (optional):")
        for index, item in enumerate(items, start=1):
            print(
                f"  {index}. {item.get('dataset_name')} {item.get('version')} "
                f"({item.get('format')}, {item.get('record_count')} records, "
                f"id {item.get('dataset_id')}/{item.get('version_id')})"
            )
        answer = input(
            "Download a dataset into this runtime? Enter number, dataset id, or Enter to skip: "
        ).strip()
        if not answer:
            return ""
        dataset_id, version_id = select_dataset(api_url, token, answer)
        path = download_dataset(api_url, token, dataset_id, version_id)
        print(f"Dataset saved locally at {path}")
        return path
    except (AgentError, EOFError, OSError) as exc:
        print(f"Dataset selection skipped: {exc}", file=sys.stderr)
        return ""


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

    dataset_selector = (
        args.dataset or os.environ.get("GENESIS_DATASET_ID", "").strip()
    )
    if dataset_selector:
        try:
            dataset_id, version_id = select_dataset(api_url, token, dataset_selector)
            saved = download_dataset(api_url, token, dataset_id, version_id)
            print(f"Dataset saved locally at {saved}")
        except AgentError as exc:
            print(f"Dataset download skipped: {exc}", file=sys.stderr)
    elif args.list_datasets:
        try:
            for item in list_datasets(api_url, token):
                print(
                    f"{item.get('dataset_id')}/{item.get('version_id')} "
                    f"{item.get('dataset_name')} {item.get('version')} "
                    f"({item.get('format')}, {item.get('record_count')} records)"
                )
        except AgentError as exc:
            print(f"Could not list datasets: {exc}", file=sys.stderr)
        if args.list_datasets and not args.once:
            print("Dataset list complete. Run the agent again with --dataset or pairing code to monitor.")
            return 0
    elif not args.no_dataset_prompt and not args.once:
        prompt_dataset(api_url, token)

    failures = 0
    try:
        while True:
            try:
                result = send_heartbeat(api_url, token, workload_kind=args.workload_kind)
                failures = 0
                print(
                    f"{result.get('server_time', '')} heartbeat accepted "
                    f"(status={result.get('environment_status')})"
                )
                wait_seconds = interval
            except AgentError as exc:
                if exc.status in (401, 403):
                    print(f"Genesis rejected the agent token: {exc}. Generate a new pairing code.", file=sys.stderr)
                    return 1
                if exc.status is not None and 400 <= exc.status < 500 and exc.status not in (408, 429):
                    print(f"Genesis rejected this heartbeat: {exc}", file=sys.stderr)
                    return 1
                failures = min(8, failures + 1)
                if failures >= 8:
                    print(
                        "Heartbeat failed 8 consecutive times; stopping this agent. "
                        "Check the Genesis URL or create a new pairing code and re-run.",
                        file=sys.stderr,
                    )
                    return 1
                wait_seconds = min(300.0, interval * (2 ** failures))
                if exc.retry_after:
                    wait_seconds = max(wait_seconds, float(exc.retry_after))
                if exc.status == 429:
                    print(
                        f"Heartbeat rate limited; waiting {int(wait_seconds)}s before retrying "
                        f"(attempt {failures}/8).",
                        file=sys.stderr,
                    )
                else:
                    print(
                        f"Heartbeat failed (will retry, attempt {failures}/8): {exc}",
                        file=sys.stderr,
                    )
            if args.once:
                return 0
            time.sleep(wait_seconds)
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
        "--dataset",
        help=(
            "Optional dataset to download after pairing: dataset_id, "
            "dataset_id/version_id, or list number. Also read from GENESIS_DATASET_ID."
        ),
    )
    parser.add_argument(
        "--list-datasets",
        action="store_true",
        help="Print datasets available to this paired account and exit.",
    )
    parser.add_argument(
        "--no-dataset-prompt",
        action="store_true",
        help="Do not ask interactively for an optional dataset download.",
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

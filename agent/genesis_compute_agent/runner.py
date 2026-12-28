"""Connection loop, authenticated protocol, and isolated job execution for the agent."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import AGENT_VERSION
from .api import AgentApi, AgentApiError
from .config import (
    append_history,
    app_home,
    load_config,
    log_path,
    normalize_api_url,
    save_config,
    work_root,
)
from .hardware import collect_utilization, detect_hardware
from .sandbox import directory_size_bytes, process_memory_mb, spawn_isolated, terminate_process
from .torch_worker_source import TORCH_WORKER_SOURCE

ALLOWED_OPERATIONS = ("hardware_test", "training_smoke")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_version(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for token in re.split(r"[^0-9]+", str(value or ""))[:4]:
        if token:
            try:
                parts.append(int(token))
            except ValueError:
                parts.append(0)
    return tuple(parts) or (0,)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _clamp(value: Any, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def _agent_entry() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    candidate = Path(sys.argv[0]).resolve()
    if candidate.suffix.lower() == ".py" and candidate.name != "<stdin>":
        return candidate
    return Path(__file__).resolve().parents[1] / "run_agent.py"


def _is_local_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(host in lowered for host in ("://localhost", "://127.0.0.1", "://[::1]"))


def validate_result(kind: str, result: dict[str, Any]) -> tuple[bool, str]:
    def number(name: str, minimum: float, maximum: float) -> bool:
        value = result.get(name)
        return isinstance(value, (int, float)) and not isinstance(value, bool) and minimum <= value <= maximum

    if kind == "hardware_test":
        ok = (
            isinstance(result.get("test_passed"), bool)
            and number("duration_ms", 0, 600_000)
            and isinstance(result.get("cpu_iterations"), int)
            and not isinstance(result.get("cpu_iterations"), bool)
            and 0 <= result.get("cpu_iterations", -1) <= 10_000_000_000
            and isinstance(result.get("sha256_sample"), str)
            and len(result.get("sha256_sample", "")) == 64
            and re.fullmatch(r"[0-9a-f]{64}", result.get("sha256_sample", "")) is not None
            and isinstance(result.get("device"), str)
            and 1 <= len(result.get("device", "")) <= 24
            and isinstance(result.get("torch_used", False), bool)
            and (result.get("torch_version") is None or (isinstance(result.get("torch_version"), str) and len(result["torch_version"]) <= 32))
            and (result.get("gpu_name") is None or (isinstance(result.get("gpu_name"), str) and len(result["gpu_name"]) <= 120))
        )
        if result.get("memory_peak_mb") is not None:
            ok = ok and isinstance(result["memory_peak_mb"], int) and result["memory_peak_mb"] >= 0
        return (ok, "" if ok else "hardware_test result failed local validation")
    if kind == "training_smoke":
        ok = (
            isinstance(result.get("test_passed"), bool)
            and isinstance(result.get("steps_completed"), int)
            and not isinstance(result.get("steps_completed"), bool)
            and 0 <= result.get("steps_completed", -1) <= 1000
            and number("loss_start", -1e18, 1e18)
            and number("loss_end", -1e18, 1e18)
            and isinstance(result.get("device"), str)
            and 1 <= len(result.get("device", "")) <= 24
            and isinstance(result.get("torch_version"), str)
            and 1 <= len(result.get("torch_version", "")) <= 32
            and number("duration_ms", 0, 600_000)
        )
        return (ok, "" if ok else "training_smoke result failed local validation")
    return (False, "unsupported operation")


class AgentCore:
    def __init__(self, *, on_log=None) -> None:
        self._lock = threading.RLock()
        self._commands: queue.Queue[tuple[str, tuple[Any, ...]]] = queue.Queue()
        self._stop = threading.Event()
        self._logs: list[str] = []
        self._api: AgentApi | None = None
        self._token: str | None = None
        self._connected = False
        self._paused = False
        self._revoked = False
        self._worker: dict[str, Any] | None = None
        self._detected: dict[str, Any] | None = None
        self._active_job: dict[str, Any] | None = None
        self._latest_release: dict[str, Any] | None = None
        self._next_heartbeat = 0.0
        self._next_poll = 0.0
        self._heartbeat_interval = 15.0
        self._heartbeat_failures = 0
        self._poll_failures = 0
        self._last_heartbeat_fail_log = 0.0
        self._last_progress_sent = 0.0
        self._last_progress_value = -1
        self._on_log = on_log
        config = load_config()
        self._state: dict[str, Any] = {
            "status": "disconnected",
            "message": "Not connected.",
            "error": None,
            "api_url": config.get("api_url") or "",
            "paused": False,
            "worker": None,
            "hardware": None,
            "runtime": None,
            "active_job": None,
            "history": [],
            "update": None,
            "update_download": None,
            "last_heartbeat": None,
            "python_runtime": config.get("python_runtime") or "",
            "max_cpu_threads": config.get("max_cpu_threads"),
            "max_memory_mb": config.get("max_memory_mb"),
            "version": AGENT_VERSION,
            "utilization": None,
        }
        self._refresh_history_state()

    # ------------------------------------------------------------------
    # State and logging
    # ------------------------------------------------------------------
    def log(self, message: str) -> None:
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {message}"
        with self._lock:
            self._logs.append(line)
            if len(self._logs) > 400:
                del self._logs[:100]
        try:
            with log_path().open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass
        if self._on_log is not None:
            try:
                self._on_log(line)
            except Exception:
                pass

    def logs(self) -> list[str]:
        with self._lock:
            return list(self._logs)

    def _set(self, **changes: Any) -> None:
        with self._lock:
            self._state.update(changes)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            data = dict(self._state)
            data["active_job"] = dict(self._active_job) if self._active_job else None
            data["logs"] = list(self._logs[-200:])
            return data

    # ------------------------------------------------------------------
    # Commands (GUI / CLI)
    # ------------------------------------------------------------------
    def request_connect(self, api_url: str, pairing_code: str = "") -> None:
        self._commands.put(("connect", (api_url, pairing_code)))

    def request_disconnect(self) -> None:
        self._commands.put(("disconnect", ()))

    def request_pause(self, paused: bool) -> None:
        self._commands.put(("pause", (paused,)))

    def request_stop(self) -> None:
        self._commands.put(("stop", ()))

    def request_check_update(self) -> None:
        self._commands.put(("check_update", ()))

    def request_download_update(self) -> None:
        self._commands.put(("download_update", ()))

    def _handle_command(self, name: str, args: tuple[Any, ...]) -> bool:
        if name == "connect":
            self._cmd_connect(*args)
        elif name == "disconnect":
            self._cmd_disconnect()
        elif name == "pause":
            self._cmd_pause(bool(args[0]))
        elif name == "stop":
            self._cmd_stop()
            return False
        elif name == "check_update":
            self._cmd_check_update()
        elif name == "download_update":
            self._cmd_download_update()
        return True

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------
    def connect(self, api_url: str, pairing_code: str = "") -> bool:
        self._handle_command("connect", (api_url, pairing_code))
        return self._connected

    def _cmd_connect(self, api_url: str, pairing_code: str = "") -> None:
        code = (pairing_code or "").strip()
        config = load_config()
        url_value = (api_url or "").strip() or str(config.get("api_url") or "")
        try:
            url = normalize_api_url(url_value)
        except ValueError as exc:
            self._set(status="error", error=str(exc), message=str(exc))
            self.log(f"Connect failed: {exc}")
            return
        insecure = bool(config.get("allow_insecure_http")) or _is_local_url(url)
        self._api = AgentApi(url, allow_insecure_http=insecure)
        self._revoked = False
        self._connected = False
        self._heartbeat_failures = 0
        self._poll_failures = 0
        self._set(status="connecting", error=None, message="Detecting hardware and connecting...", api_url=url)
        self.log(f"Connecting to {url}...")
        if code.startswith("gcg_pair_"):
            message = (
                "That is a GPU Watcher pairing code. Genesis Compute Agent only accepts a "
                "Workers pairing code from Workers → Add Worker. Open Workers in Genesis, "
                "create a worker, and paste its code here."
            )
            self._set(status="error", error=message, message=message)
            self.log(f"Connect failed: {message}")
            return
        try:
            detected = detect_hardware(str(config.get("python_runtime") or ""))
            capabilities = self._build_capabilities(detected)
            self._detected = detected
            self._set(
                hardware=self._hardware_view(detected),
                runtime=detected.get("runtime"),
                python_runtime=detected.get("python_runtime") or "",
            )
            self.log(
                "Hardware: "
                f"{capabilities['os_name']} {capabilities['architecture']}, "
                f"CPU {capabilities['cpu_count']} logical cores, "
                f"RAM {capabilities['ram_total_mb']} MB, "
                f"{len(capabilities['gpu_info'])} GPU(s), "
                f"PyTorch {'yes' if capabilities['torch_installed'] else 'no'}, "
                f"CUDA {'yes' if capabilities['cuda_available'] else 'no'}."
            )
            token = None
            if code:
                result = self._api.enroll(code, capabilities)
                token = str(result["worker_token"])
                save_config(
                    {
                        **config,
                        "api_url": url,
                        "worker_id": result.get("worker_id"),
                        "worker_name": result.get("name"),
                        "worker_token": token,
                        "python_runtime": config.get("python_runtime") or "",
                    }
                )
                self.log(f"Paired as worker '{result.get('name')}' ({result.get('worker_id')}).")
            else:
                token = str(config.get("worker_token") or "") or None
                if not token:
                    raise AgentApiError("Enter a pairing code from Genesis to connect this computer.")
                if not config.get("worker_id"):
                    config = load_config()
            self._token = token
            worker = self._api.me(token)
            self._worker = worker
            self._connected = True
            self._set(worker=worker, status="pausing" if self._paused else "online", message="Connected. Waiting for heartbeats...")
            self._send_heartbeat(force=True)
            if self._connected:
                self._set(status="paused" if self._paused else "online", message="Connected to Genesis.")
                self._next_poll = 0.0
                self.log("Connected. Agent is online and waiting for owner-authorized jobs.")
                self._refresh_worker_state()
        except AgentApiError as exc:
            self._connected = False
            if exc.status == 401 and exc.code == "worker_enrollment_invalid":
                message = "Pairing code expired or already used. Generate a new code in Genesis and try again."
                self._set(status="error", error=message, message=message)
                self.log(f"Pairing failed: {message}")
            elif exc.status == 401:
                message = "Credentials are invalid, expired, or revoked. Generate a new pairing code in Genesis."
                self._set(status="revoked", error=message, message=message)
                self.log(f"Connect failed: {message}")
            else:
                self._set(status="error", error=exc.message, message=exc.message)
                self.log(f"Connect failed: {exc.message}")
        except Exception as exc:
            message = f"Unexpected connect error: {type(exc).__name__}: {exc}"
            self._set(status="error", error=message, message=message)
            self.log(message)

    def _build_capabilities(self, detected: dict[str, Any]) -> dict[str, Any]:
        capabilities = dict(detected["capabilities"])
        if not capabilities.get("ram_total_mb") or int(capabilities.get("ram_total_mb") or 0) < 128:
            raise AgentApiError("Could not detect this computer's RAM. Enrollment needs a real RAM measurement.")
        if not capabilities.get("ram_total_mb"):
            raise AgentApiError("Could not detect RAM on this computer.")
        capabilities["ram_total_mb"] = int(capabilities["ram_total_mb"])
        capabilities["gpu_info"] = [
            {
                "index": int(gpu["index"]),
                "name": str(gpu["name"])[:120],
                "memory_total_mb": int(gpu["memory_total_mb"]),
                "memory_used_mb": gpu.get("memory_used_mb"),
                "utilization_percent": gpu.get("utilization_percent"),
                "temperature_c": gpu.get("temperature_c"),
                "cuda_capability": gpu.get("cuda_capability"),
                "driver_version": gpu.get("driver_version"),
                "available": bool(gpu.get("available")),
            }
            for gpu in capabilities.get("gpu_info", [])
        ]
        return capabilities

    def _hardware_view(self, detected: dict[str, Any]) -> dict[str, Any]:
        capabilities = detected["capabilities"]
        runtime = detected.get("runtime") or {}
        return {
            "os_name": capabilities.get("os_name"),
            "os_version": capabilities.get("os_version"),
            "architecture": capabilities.get("architecture"),
            "cpu_model": capabilities.get("cpu_model"),
            "cpu_count": capabilities.get("cpu_count"),
            "cpu_physical_cores": detected.get("cpu_physical_cores"),
            "ram_total_mb": capabilities.get("ram_total_mb"),
            "ram_available_mb": detected.get("ram_available_mb"),
            "gpus": capabilities.get("gpu_info") or [],
            "cuda_available": capabilities.get("cuda_available"),
            "cuda_version": capabilities.get("cuda_version"),
            "cuda_capability": capabilities.get("cuda_capability"),
            "torch_installed": capabilities.get("torch_installed"),
            "torch_version": capabilities.get("torch_version"),
            "precisions": capabilities.get("precisions") or [],
            "supported_strategies": capabilities.get("supported_strategies") or [],
            "python_runtime": runtime.get("runtime_python"),
            "python_version": runtime.get("python_version"),
            "driver_version": next(
                (gpu.get("driver_version") for gpu in capabilities.get("gpu_info") or [] if gpu.get("driver_version")),
                None,
            ),
        }

    def _refresh_worker_state(self) -> None:
        if not (self._api and self._token):
            return
        try:
            worker = self._api.me(self._token)
            self._worker = worker
            self._set(worker=worker)
        except AgentApiError:
            pass

    def _cmd_pause(self, paused: bool) -> None:
        self._paused = paused
        self._set(paused=paused)
        if self._connected:
            self._set(status="paused" if paused else "online", message="Paused. No new jobs will be accepted." if paused else "Connected to Genesis.")
            self._next_heartbeat = 0.0
            self.log("Agent paused: no new jobs will be accepted." if paused else "Agent resumed.")
        else:
            self.log("Paused." if paused else "Resumed.")

    def _cmd_disconnect(self) -> None:
        self.log("Disconnect requested. Removing this computer's credential...")
        if self._active_job is not None:
            self._abort_job("cancelled", error_code="agent_disconnected", error_message="The collaborator disconnected the agent.")
        if self._active_job is not None:
            self._discard_job()
        if self._api and self._token and self._connected:
            try:
                self._api.offline(self._token, "agent_disconnected")
            except AgentApiError:
                pass
        config = load_config()
        save_config({**config, "worker_id": None, "worker_name": None, "worker_token": None})
        self._token = None
        self._connected = False
        self._revoked = False
        self._worker = None
        self._set(status="disconnected", paused=self._paused, worker=None, active_job=None, message="Disconnected. Credentials removed from this computer.")
        self._refresh_history_state()
        self.log("Disconnected from Genesis.")

    def _cmd_stop(self) -> None:
        self.log("Stopping agent...")
        if self._active_job is not None:
            self._abort_job("cancelled", error_code="agent_stopped", error_message="The collaborator stopped the agent.")
        if self._active_job is not None:
            self._discard_job()
        if self._api and self._token and self._connected:
            try:
                self._api.offline(self._token, "agent_stopped")
            except AgentApiError:
                pass
        self._connected = False
        self._set(status="disconnected", message="Agent stopped.", active_job=None)
        self._stop.set()

    def shutdown(self) -> None:
        """Stop the loop without clearing saved credentials (used by GUI close)."""
        self._cmd_stop()

    def detach(self) -> None:
        """Hand off to a background process without marking the worker offline."""
        if self._active_job is not None:
            self._discard_job()
        self._connected = False
        self._stop.set()
        self._set(status="disconnected", message="Running in background.")

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run_forever(self, max_seconds: float | None = None) -> None:
        started = time.monotonic()
        while not self._stop.is_set():
            if max_seconds is not None and time.monotonic() - started >= max_seconds:
                self._cmd_stop()
                break
            try:
                while True:
                    name, args = self._commands.get_nowait()
                    if not self._handle_command(name, args):
                        return
            except queue.Empty:
                pass
            except Exception:
                self.log(f"Command error: {traceback.format_exc(limit=2).strip().splitlines()[-1]}")
            try:
                self._tick()
            except Exception:
                self.log(f"Agent error: {traceback.format_exc(limit=2).strip().splitlines()[-1]}")
            time.sleep(0.1)
        self._stop.clear()

    def _tick(self) -> None:
        if not self._connected or not (self._api and self._token):
            return
        now = time.monotonic()
        if now >= self._next_heartbeat:
            self._send_heartbeat()
        if not self._connected:
            return
        if self._active_job is not None:
            self._monitor_job()
        elif not self._paused and now >= self._next_poll and self._state["status"] in ("online", "reconnecting"):
            self._next_poll = now + 1.0
            self._poll_next_job()

    def _send_heartbeat(self, force: bool = False) -> None:
        if not (self._api and self._token):
            return
        now = time.monotonic()
        if not force and now < self._next_heartbeat:
            return
        try:
            active = self._active_job
            process_status = "busy" if active else ("disabled" if self._paused else "idle")
            utilization = collect_utilization(process_status=process_status, work_path=str(work_root()))
            response = self._api.heartbeat(
                self._token,
                utilization,
                current_job_id=active["id"] if active else None,
                current_task_kind="remote_job" if active else None,
            )
        except AgentApiError as exc:
            if exc.status == 401:
                self._connected = False
                self._revoked = True
                message = "This worker was revoked or its credential expired. Generate a new pairing code in Genesis and connect again."
                self._set(status="revoked", error=message, message=message)
                self.log(message)
                if self._active_job is not None:
                    self._abort_job("cancelled", error_code="agent_revoked", error_message="The worker credential was revoked.", submit=False)
                return
            base_interval = max(3.0, min(self._heartbeat_interval, 15.0))
            self._heartbeat_failures = min(8, self._heartbeat_failures + 1)
            if self._heartbeat_failures >= 8:
                self._connected = False
                message = (
                    "Genesis rejected or did not answer 8 heartbeats in a row. "
                    "The agent stopped retrying; check the URL or reconnect manually."
                )
                self._set(status="error", error=message, message=message)
                self.log(message)
                return
            if exc.status == 429:
                interval = base_interval * (2 ** self._heartbeat_failures)
                if exc.retry_after:
                    interval = max(interval, float(exc.retry_after))
            elif exc.status is not None and exc.status >= 500:
                interval = min(300.0, base_interval * (2 ** self._heartbeat_failures))
            else:
                interval = base_interval
            self._next_heartbeat = now + interval
            if self._state["status"] != "paused":
                if self._state["status"] != "reconnecting":
                    self._set(
                        status="reconnecting",
                        message=(
                            f"Connection lost; retrying ({self._heartbeat_failures}/8) "
                            f"({exc.message})"
                        ),
                    )
                if now - self._last_heartbeat_fail_log > 30:
                    self._last_heartbeat_fail_log = now
                    self.log(f"Heartbeat failed: {exc.message}")
            return
        self._heartbeat_failures = 0
        self._heartbeat_interval = max(1.0, min(300.0, float(response.get("heartbeat_interval_seconds") or 15)))
        self._next_heartbeat = now + self._heartbeat_interval
        if self._state["status"] == "reconnecting":
            self.log("Connection restored.")
        self._set(
            last_heartbeat=_utc_iso(),
            status="paused" if self._paused else "online",
            message="Paused. No new jobs will be accepted." if self._paused else "Connected to Genesis.",
            error=None,
            utilization=utilization,
        )
        if response.get("cancel_requested_for_current_job") and self._active_job is not None:
            self._active_job["cancel_requested"] = True
        if response.get("maintenance_mode") and not self._state.get("maintenance_logged"):
            self._set(maintenance_logged=True)
            self.log("Genesis placed this worker in maintenance mode; new jobs are blocked by the server.")

    def _poll_next_job(self) -> None:
        if not (self._api and self._token):
            return
        try:
            assignment = self._api.next_job(self._token)
        except AgentApiError as exc:
            if exc.status == 401:
                self._connected = False
                self._revoked = True
                message = "This worker was revoked or its credential expired."
                self._set(status="revoked", error=message, message=message)
                self.log(message)
            else:
                self._poll_failures = min(8, self._poll_failures + 1)
                if self._poll_failures >= 8:
                    self._connected = False
                    message = (
                        "Could not poll Genesis for jobs 8 times in a row. The agent stopped "
                        "retrying; check the URL or reconnect manually."
                    )
                    self._set(status="error", error=message, message=message)
                    self.log(message)
                    return
                delay = float(exc.retry_after or 0)
                if delay <= 0:
                    delay = min(120.0, 5.0 * (2 ** (self._poll_failures - 1)))
                self._next_poll = time.monotonic() + max(2.0, min(120.0, delay))
            return
        self._poll_failures = 0
        if assignment:
            self._start_job(assignment)

    # ------------------------------------------------------------------
    # Job execution
    # ------------------------------------------------------------------
    def _job_dir(self, job_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", job_id)[:64] or "job"
        base = (work_root() / "jobs").resolve()
        base.mkdir(parents=True, exist_ok=True)
        path = (base / safe).resolve()
        if path.parent != base:
            raise RuntimeError("Invalid job identifier.")
        return path

    def _start_job(self, assignment: dict[str, Any]) -> None:
        job_id = str(assignment.get("id") or "")
        kind = str(assignment.get("kind") or "")
        payload = assignment.get("payload") or {}
        limits = payload.get("limits") or {}
        if not job_id or kind not in ALLOWED_OPERATIONS or payload.get("operation") != kind:
            self.log("Rejected a job with an unsupported operation.")
            try:
                if job_id and self._api and self._token:
                    self._api.job_result(
                        self._token,
                        job_id,
                        status="failed",
                        error_code="unsupported_operation",
                        error_message="The job is not in the agent allowlist.",
                    )
            except AgentApiError:
                pass
            return
        config = load_config()
        timeout = _clamp(min(config["max_timeout_seconds"], limits.get("timeout_seconds")), 1, 300, 30)
        memory_limit = _clamp(min(config["max_memory_mb"], limits.get("memory_limit_mb")), 128, 4096, 1024)
        disk_limit = _clamp(min(config["max_disk_mb"], limits.get("disk_limit_mb")), 16, 2048, 256)
        threads = _clamp(min(config["max_cpu_threads"], limits.get("cpu_threads")), 1, 8, 1)
        duration = _clamp(limits.get("duration_seconds"), 1, min(60, timeout), 5)
        steps = _clamp(limits.get("steps"), 1, 200, 20)
        device = str(limits.get("device") or "auto")
        if device not in ("auto", "cpu", "cuda"):
            device = "auto"
        workdir = self._job_dir(job_id)
        shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True, exist_ok=True)
        job = {
            "id": job_id,
            "kind": kind,
            "limits": {
                "timeout_seconds": timeout,
                "memory_limit_mb": memory_limit,
                "disk_limit_mb": disk_limit,
                "cpu_threads": threads,
                "duration_seconds": duration,
                "steps": steps,
                "device": device,
            },
            "workdir": workdir,
            "processes": [],
            "phase": None,
            "phase_dir": None,
            "started": time.monotonic(),
            "deadline": time.monotonic() + timeout,
            "progress": 1,
            "message": "Starting isolated job",
            "cpu_result": None,
            "cancel_requested": False,
            "pending_result": None,
            "last_monitor": 0.0,
            "log_handle": None,
        }
        self._active_job = job
        self._last_progress_value = 1
        self._last_progress_sent = 0.0
        self._set(active_job=self._public_job(job))
        self.log(f"Accepted isolated {kind} job {job_id[:8]} (timeout {timeout}s, memory cap {memory_limit} MB).")
        try:
            if kind == "hardware_test":
                self._start_cpu_phase(job)
            else:
                self._start_torch_phase(job, "training_smoke")
        except Exception as exc:
            self._finish_job("failed", error_code="agent_start_failed", error_message=f"{type(exc).__name__}: {exc}")

    def _public_job(self, job: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": job["id"],
            "kind": job["kind"],
            "progress": int(job.get("progress") or 0),
            "message": job.get("message") or "",
            "phase": job.get("phase"),
            "limits": job.get("limits"),
        }

    def _log_handle(self, job: dict[str, Any]):
        if job.get("log_handle") is None:
            try:
                job["log_handle"] = (job["workdir"] / "job.log").open("a", encoding="utf-8")
            except OSError:
                job["log_handle"] = None
        return job["log_handle"]

    def _start_cpu_phase(self, job: dict[str, Any]) -> None:
        phase_dir = job["workdir"] / "cpu"
        phase_dir.mkdir(parents=True, exist_ok=True)
        _write_json(
            phase_dir / "spec.json",
            {
                "mode": "cpu_probe",
                "limits": {
                    "duration_seconds": job["limits"]["duration_seconds"],
                    "timeout_seconds": job["limits"]["timeout_seconds"],
                    "cpu_threads": job["limits"]["cpu_threads"],
                },
            },
        )
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--job-dir", str(phase_dir), "--job-mode", "cpu"]
        else:
            command = [sys.executable, str(_agent_entry()), "--job-dir", str(phase_dir), "--job-mode", "cpu"]
        process = spawn_isolated(command, phase_dir, log_handle=self._log_handle(job))
        job["processes"] = [process]
        job["phase"] = "cpu"
        job["phase_dir"] = phase_dir
        job["message"] = "Running CPU benchmark"
        job["progress"] = 5
        self._set(active_job=self._public_job(job))

    def _start_torch_phase(self, job: dict[str, Any], mode: str) -> None:
        runtime = (self._detected or {}).get("runtime") or {}
        python = runtime.get("runtime_python")
        if not python or not runtime.get("torch_installed"):
            raise RuntimeError(
                "PyTorch runtime is not available. Configure a Python interpreter with PyTorch before connecting."
            )
        phase_dir = job["workdir"] / "torch"
        phase_dir.mkdir(parents=True, exist_ok=True)
        script = phase_dir / "torch_worker.py"
        script.write_text(TORCH_WORKER_SOURCE, encoding="utf-8")
        _write_json(
            phase_dir / "spec.json",
            {
                "mode": mode,
                "limits": {
                    "steps": job["limits"]["steps"],
                    "device": job["limits"]["device"],
                    "cpu_threads": job["limits"]["cpu_threads"],
                    "timeout_seconds": max(1, int(job["deadline"] - time.monotonic())),
                },
            },
        )
        process = spawn_isolated([str(python), str(script), str(phase_dir)], phase_dir, log_handle=self._log_handle(job))
        job["processes"] = [process]
        job["phase"] = "torch"
        job["phase_dir"] = phase_dir
        job["message"] = "Running PyTorch probe" if job["kind"] == "hardware_test" else "Running isolated training probe"
        job["progress"] = max(job["progress"], 66 if job["kind"] == "hardware_test" else 3)
        self._set(active_job=self._public_job(job))

    def _phase_status(self, job: dict[str, Any]) -> dict[str, Any]:
        phase_dir = job.get("phase_dir")
        if not phase_dir:
            return {}
        name = "torch_status.json" if job["phase"] == "torch" else "status.json"
        return _read_json(Path(phase_dir) / name) or {}

    def _phase_result(self, job: dict[str, Any]) -> dict[str, Any] | None:
        phase_dir = job.get("phase_dir")
        if not phase_dir:
            return None
        name = "torch_result.json" if job["phase"] == "torch" else "result.json"
        return _read_json(Path(phase_dir) / name)

    def _monitor_job(self) -> None:
        job = self._active_job
        if job is None:
            return
        if job.get("pending_result") is not None:
            self._deliver_pending(job)
            return
        now = time.monotonic()
        if job.get("cancel_requested"):
            self._abort_job("cancelled", error_code="cancelled_by_owner", error_message="Cancelled by the owner.")
            return
        if now > job["deadline"]:
            self._finish_job("failed", error_code="job_timeout", error_message=f"Job exceeded its {job['limits']['timeout_seconds']}s time limit.")
            return
        # Resource limits: inspect live child memory and work directory size.
        if now - float(job.get("last_monitor") or 0) >= 0.5:
            job["last_monitor"] = now
            live = [proc for proc in job["processes"] if proc.poll() is None]
            memory = 0
            for proc in live:
                value = process_memory_mb(proc.pid)
                if value is not None:
                    memory += value
            if memory > job["limits"]["memory_limit_mb"] + 128:
                self._finish_job("failed", error_code="memory_limit_exceeded", error_message=f"Job exceeded its {job['limits']['memory_limit_mb']} MB memory limit.")
                return
            size = directory_size_bytes(job["workdir"])
            if size > job["limits"]["disk_limit_mb"] * 1024 * 1024:
                self._finish_job("failed", error_code="disk_limit_exceeded", error_message=f"Job exceeded its {job['limits']['disk_limit_mb']} MB disk limit.")
                return
        status = self._phase_status(job)
        if status:
            progress = _clamp(status.get("progress"), 1, 95, job["progress"])
            if progress > job["progress"]:
                job["progress"] = progress
                self._set(active_job=self._public_job(job))
            message = str(status.get("message") or "")[:200]
            if message:
                job["message"] = message
        if job["progress"] != self._last_progress_value and now - self._last_progress_sent >= 0.8:
            if self._report_progress(job, job["progress"], job["message"]):
                self._last_progress_value = job["progress"]
                self._last_progress_sent = now
                self._set(active_job=self._public_job(job))
        processes = job["processes"]
        if not processes:
            self._finish_job("failed", error_code="agent_internal_error", error_message="Job has no running process.")
            return
        if all(proc.poll() is not None for proc in processes):
            self._phase_completed(job)

    def _report_progress(self, job: dict[str, Any], progress: int, message: str) -> bool:
        if not (self._api and self._token):
            return False
        try:
            self._api.job_progress(self._token, job["id"], progress, message)
            return True
        except AgentApiError as exc:
            if exc.status == 401:
                self._connected = False
                self._revoked = True
                self._set(status="revoked", error="Worker credential revoked or expired.", message="Worker credential revoked or expired.")
                self._abort_job("cancelled", error_code="agent_revoked", error_message="Credential revoked.", submit=False)
            elif exc.status == 409:
                self.log("Server reports the job is no longer running; stopping local execution.")
                self._discard_job()
            return False

    def _phase_completed(self, job: dict[str, Any]) -> None:
        result = self._phase_result(job)
        phase = job["phase"]
        processes = job["processes"]
        return_codes = [proc.poll() for proc in processes]
        failed_process = any(code not in (0, None) for code in return_codes)
        if phase == "cpu":
            if failed_process or not result or not result.get("sha256_sample"):
                error = (result or {}).get("error") or "CPU benchmark failed."
                self._finish_job("failed", error_code="cpu_probe_failed", error_message=str(error)[:300])
                return
            job["cpu_result"] = result
            runtime = (self._detected or {}).get("runtime") or {}
            remaining = job["deadline"] - time.monotonic()
            if runtime.get("torch_installed") and runtime.get("runtime_python") and remaining >= 3:
                try:
                    self._start_torch_phase(job, "hardware_probe")
                except Exception as exc:
                    if job["limits"]["device"] == "cuda":
                        self._finish_job("failed", error_code="torch_runtime_missing", error_message=str(exc)[:300])
                    else:
                        self.log(f"PyTorch probe could not start ({exc}); reporting CPU-only result.")
                        self._complete_with_result(job, dict(result))
                return
            if job["limits"]["device"] == "cuda":
                self._finish_job(
                    "failed",
                    error_code="torch_runtime_missing",
                    error_message="CUDA was requested but no PyTorch runtime is configured on this agent.",
                )
                return
            self._complete_with_result(job, dict(result))
            return
        # PyTorch phase
        if failed_process or not result or not result.get("test_passed"):
            error = (result or {}).get("error") or "PyTorch probe failed."
            if job["kind"] == "hardware_test" and job["limits"]["device"] != "cuda" and job.get("cpu_result"):
                self.log(f"PyTorch probe failed ({error}); reporting CPU-only result.")
                self._complete_with_result(job, dict(job["cpu_result"]))
            else:
                code = "gpu_probe_failed" if job["kind"] == "hardware_test" else "training_probe_failed"
                self._finish_job("failed", error_code=code, error_message=str(error)[:300])
            return
        if job["kind"] == "training_smoke":
            self._complete_with_result(job, dict(result))
            return
        if job["limits"]["device"] == "cuda" and result.get("device") != "cuda":
            self._finish_job("failed", error_code="gpu_probe_failed", error_message="CUDA was requested but the PyTorch probe ran on CPU.")
            return
        merged = dict(job.get("cpu_result") or {})
        merged.update(
            {
                "torch_used": bool(result.get("torch_used")),
                "torch_version": result.get("torch_version"),
                "gpu_name": result.get("gpu_name"),
                "device": result.get("device") or "cpu",
                "duration_ms": round(float(merged.get("duration_ms") or 0) + float(result.get("duration_ms") or 0), 2),
                "test_passed": bool(merged.get("test_passed")) and bool(result.get("test_passed")),
            }
        )
        self._complete_with_result(job, merged)

    def _complete_with_result(self, job: dict[str, Any], result: dict[str, Any]) -> None:
        ok, reason = validate_result(job["kind"], result)
        if not ok:
            self._finish_job("failed", error_code="invalid_agent_result", error_message=reason)
            return
        self._finish_job("completed", result=result)

    def _finish_job(
        self,
        status: str,
        *,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        submit: bool = True,
    ) -> None:
        job = self._active_job
        if job is None:
            return
        for proc in job["processes"]:
            terminate_process(proc)
        job["progress"] = 100 if status == "completed" else job["progress"]
        job["message"] = {"completed": "Completed", "failed": "Failed", "cancelled": "Cancelled"}.get(status, status)
        self._set(active_job=self._public_job(job))
        if not submit:
            self._finalize_job(job, status, error_code=error_code, result=result)
            return
        job["pending_result"] = {
            "status": status,
            "result": result,
            "error_code": error_code,
            "error_message": error_message,
        }
        self._deliver_pending(job)

    def _abort_job(
        self,
        status: str,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
        submit: bool = True,
    ) -> None:
        self._finish_job(
            status,
            error_code=error_code,
            error_message=error_message,
            submit=submit,
        )

    def _deliver_pending(self, job: dict[str, Any]) -> None:
        pending = job.get("pending_result")
        if not pending or not (self._api and self._token):
            self._discard_job()
            return
        try:
            self._api.job_result(
                self._token,
                job["id"],
                status=pending["status"],
                result=pending.get("result"),
                error_code=pending.get("error_code"),
                error_message=pending.get("error_message"),
            )
        except AgentApiError as exc:
            if exc.status == 401:
                self._connected = False
                self._revoked = True
                self._set(status="revoked", error="Worker credential revoked or expired.", message="Worker credential revoked or expired.")
                self._discard_job()
                return
            if exc.status == 409:
                self.log("Server reports the job already finished; discarding local result.")
                self._discard_job()
                return
            if exc.status == 422 and pending["status"] == "completed":
                self.log("Genesis rejected the job result schema; reporting the job as failed.")
                job["pending_result"] = {
                    "status": "failed",
                    "result": None,
                    "error_code": "invalid_agent_result",
                    "error_message": "Genesis rejected the reported result schema.",
                }
                return
            self.log(f"Could not deliver job result yet ({exc.message}); retrying.")
            return
        self._finalize_job(
            job,
            pending["status"],
            error_code=pending.get("error_code"),
            result=pending.get("result"),
            error_message=pending.get("error_message"),
        )

    def _finalize_job(
        self,
        job: dict[str, Any],
        status: str,
        *,
        error_code: str | None = None,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> None:
        self._cleanup_job(job)
        entry = {
            "id": job["id"],
            "kind": job["kind"],
            "status": status,
            "started_at": _utc_iso(),
            "duration_seconds": round(time.monotonic() - job["started"], 2),
            "error_code": error_code,
            "error_message": error_message,
            "result": result,
        }
        try:
            history = append_history(entry)
        except Exception:
            history = [entry] + list(self._state.get("history") or [])[:49]
        self._active_job = None
        self._set(active_job=None, history=history)
        self.log(f"Isolated {job['kind']} job {job['id'][:8]} finished with status '{status}'.")
        self._next_poll = 0.0
        self._refresh_worker_state()

    def _discard_job(self) -> None:
        job = self._active_job
        if job is None:
            return
        for proc in job["processes"]:
            terminate_process(proc)
        self._cleanup_job(job)
        self._active_job = None
        self._set(active_job=None)
        self._next_poll = 0.0

    def _cleanup_job(self, job: dict[str, Any]) -> None:
        handle = job.get("log_handle")
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
            job["log_handle"] = None
        shutil.rmtree(job["workdir"], ignore_errors=True)

    def _refresh_history_state(self) -> None:
        from .config import load_history

        self._set(history=load_history())

    # ------------------------------------------------------------------
    # Updates
    # ------------------------------------------------------------------
    def _release_api(self) -> AgentApi:
        config = load_config()
        url = str(self._state.get("api_url") or config.get("api_url") or "").strip()
        if not url:
            raise AgentApiError("Enter the Genesis URL before checking for updates.")
        url = normalize_api_url(url)
        insecure = bool(config.get("allow_insecure_http")) or _is_local_url(url)
        return AgentApi(url, allow_insecure_http=insecure)

    def _cmd_check_update(self) -> None:
        try:
            api = self._release_api()
            release = api.latest_release()
        except (AgentApiError, ValueError) as exc:
            message = exc.message if isinstance(exc, AgentApiError) else str(exc)
            self._set(update={"error": message, "current_version": AGENT_VERSION})
            self.log(f"Update check failed: {message}")
            return
        latest = str(release.get("version") or "0.0.0")
        available = parse_version(latest) > parse_version(AGENT_VERSION)
        assets = [
            asset
            for asset in release.get("assets") or []
            if self._asset_matches_platform(asset) and asset.get("available")
        ]
        update = {
            "current_version": AGENT_VERSION,
            "latest_version": latest,
            "released_at": release.get("released_at"),
            "update_available": available,
            "release_page": release.get("release_page"),
            "changelog": release.get("changelog") or [],
            "notes": release.get("notes") or [],
            "assets": assets,
            "error": None,
        }
        self._latest_release = release
        self._set(update=update, update_download=None)
        if available:
            self.log(f"Update available: {AGENT_VERSION} -> {latest}.")
        else:
            self.log(f"Agent is up to date (version {AGENT_VERSION}).")

    def _asset_matches_platform(self, asset: dict[str, Any]) -> bool:
        os_name = str(asset.get("os") or "")
        arch = str(asset.get("arch") or "")
        if sys.platform.startswith("win"):
            return os_name == "windows" and arch in ("x64", "amd64")
        if sys.platform.startswith("linux"):
            return os_name == "linux" and arch in ("x64", "amd64")
        if sys.platform == "darwin":
            return os_name == "macos"
        return False

    def _cmd_download_update(self) -> None:
        release = self._latest_release
        update = self._state.get("update") or {}
        if not release or not update.get("update_available"):
            self._set(update_download={"error": "No newer release is available."})
            return
        assets = [
            asset
            for asset in release.get("assets") or []
            if self._asset_matches_platform(asset) and asset.get("available")
        ]
        if not assets:
            # Prefer portable zip/executable for Windows and deb/tar for Linux.
            self._set(
                update_download={
                    "error": "No update artifact is hosted by this Genesis server. Publish the GitHub release or install artifacts in the server agent directory."
                }
            )
            self.log("Update could not be downloaded: no artifact is hosted by the server.")
            return
        # Prefer the official installer/deb package, then the portable archive.
        preferred = (
            "windows-x64-installer",
            "windows-x64-zip",
            "windows-x64-exe",
            "linux-amd64-deb",
            "linux-amd64-tar",
        )
        assets.sort(key=lambda item: preferred.index(str(item.get("key"))) if str(item.get("key")) in preferred else 99)
        asset = assets[0]
        self._set(update_download={"status": "downloading", "filename": asset.get("filename"), "error": None})
        try:
            api = self._release_api()
            response = api.download_asset(str(asset.get("download_url")))
        except (AgentApiError, ValueError) as exc:
            message = exc.message if isinstance(exc, AgentApiError) else str(exc)
            self._set(update_download={"status": "error", "error": message, "filename": asset.get("filename")})
            self.log(f"Update download failed: {message}")
            return
        payload = response.get("payload") or b""
        digest = hashlib.sha256(payload).hexdigest()
        expected = str(asset.get("sha256") or "").strip().lower()
        header_digest = str(response.get("sha256_header") or "").strip().lower()
        artifact_header = str(response.get("artifact_header") or "").strip()
        expected_name = str(asset.get("filename") or "")
        if (
            len(expected) != 64
            or any(ch not in "0123456789abcdef" for ch in expected)
            or digest != expected
            or (header_digest and header_digest != digest)
            or (artifact_header and expected_name and artifact_header != expected_name)
        ):
            self._set(update_download={"status": "error", "error": "Update verification failed (SHA-256 or artifact identity mismatch). The download was discarded.", "filename": asset.get("filename")})
            self.log("Update rejected: integrity or artifact identity verification failed.")
            return
        updates_dir = app_home() / "updates"
        updates_dir.mkdir(parents=True, exist_ok=True)
        filename = re.sub(r"[^A-Za-z0-9._-]", "_", expected_name or "update.bin")
        target = (updates_dir / filename).resolve()
        if target.parent != updates_dir.resolve():
            self._set(update_download={"status": "error", "error": "Invalid update filename.", "filename": filename})
            return
        target.write_bytes(payload)
        self._set(
            update_download={
                "status": "verified",
                "filename": filename,
                "path": str(target),
                "sha256": digest,
                "size_bytes": len(payload),
                "error": None,
                "next_step": "The file was verified against the release manifest SHA-256 from your Genesis server and saved without running it. Close Genesis Compute Agent and open the downloaded installer or package yourself to update.",
            }
        )
        self.log(f"Update {asset.get('filename')} downloaded and verified (SHA-256 {digest[:12]}...). Close the agent and open {target} yourself to update.")

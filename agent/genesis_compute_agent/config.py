"""Local configuration, logs, and history for Genesis Compute Agent.

The worker credential is stored only in the per-user configuration directory
with restrictive permissions. Pairing codes are never persisted.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "api_url": "",
    "worker_id": None,
    "worker_name": None,
    "worker_token": None,
    "python_runtime": "",
    "max_cpu_threads": 2,
    "max_memory_mb": 1024,
    "max_disk_mb": 256,
    "max_timeout_seconds": 60,
    "allow_insecure_http": False,
}

_CONFIG_LOCK = threading.Lock()


def app_home() -> Path:
    override = os.environ.get("GENESIS_AGENT_HOME", "").strip()
    if override:
        path = Path(override).expanduser()
    elif sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / "GenesisComputeAgent"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "GenesisComputeAgent"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        path = Path(base) / "genesis-compute-agent"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return app_home() / "config.json"


def logs_dir() -> Path:
    path = app_home() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_path() -> Path:
    return logs_dir() / "agent.log"


def work_root() -> Path:
    path = app_home() / "work"
    path.mkdir(parents=True, exist_ok=True)
    return path


def history_path() -> Path:
    return app_home() / "history.json"


def pid_path() -> Path:
    return app_home() / "agent.pid"


def _secure_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        if not sys.platform.startswith("win"):
            try:
                os.chmod(tmp_name, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def load_config() -> dict[str, Any]:
    with _CONFIG_LOCK:
        data = dict(DEFAULTS)
        path = config_path()
        if path.is_file():
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    for key in DEFAULTS:
                        if key in stored:
                            data[key] = stored[key]
            except (OSError, ValueError):
                pass
        return data


def save_config(config: dict[str, Any]) -> dict[str, Any]:
    with _CONFIG_LOCK:
        data = dict(DEFAULTS)
        data.update({key: config.get(key, DEFAULTS[key]) for key in DEFAULTS})
        # Validate numeric limits so a local edit cannot expand the sandbox.
        data["max_cpu_threads"] = max(1, min(8, int(data.get("max_cpu_threads") or 2)))
        data["max_memory_mb"] = max(256, min(4096, int(data.get("max_memory_mb") or 1024)))
        data["max_disk_mb"] = max(32, min(2048, int(data.get("max_disk_mb") or 256)))
        data["max_timeout_seconds"] = max(5, min(300, int(data.get("max_timeout_seconds") or 60)))
        _secure_write(config_path(), json.dumps(data, indent=2))
        return data


def update_config(**changes: Any) -> dict[str, Any]:
    config = load_config()
    config.update(changes)
    return save_config(config)


def normalize_api_url(value: str) -> str:
    url = (value or "").strip().rstrip("/")
    if not url:
        raise ValueError("Genesis URL is required.")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("Genesis URL must start with http:// or https://")
    if url.endswith("/api/v1"):
        url = url[: -len("/api/v1")]
    return url


def load_history() -> list[dict[str, Any]]:
    path = history_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def append_history(entry: dict[str, Any], limit: int = 50) -> list[dict[str, Any]]:
    with _CONFIG_LOCK:
        items = load_history()
        items.insert(0, entry)
        items = items[:limit]
        try:
            _secure_write(history_path(), json.dumps(items, indent=2))
        except OSError:
            pass
        return items

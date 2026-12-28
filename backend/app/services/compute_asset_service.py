"""Public GPU Watcher agent files served from the application repository."""

from __future__ import annotations

from pathlib import Path

from app.core.config import BACKEND_DIR
from app.core.errors import AppError

REPO_ROOT = BACKEND_DIR.parent
AGENT_DIR = (REPO_ROOT / "agent").resolve()

_PUBLIC_FILES: dict[str, tuple[str, str]] = {
    "gpu_watcher_agent.py": ("text/x-python; charset=utf-8", "gpu_watcher_agent.py"),
    "colab_genesis_agent.ipynb": (
        "application/x-ipynb+json",
        "colab_genesis_agent.ipynb",
    ),
}


def resolve_public_agent_file(name: str) -> tuple[Path, str, str]:
    """Return the verified repository path, media type and download filename."""

    entry = _PUBLIC_FILES.get(name)
    if entry is None:
        raise AppError(status_code=404, code="agent_file_not_found", message="Agent file not found.")
    path = (AGENT_DIR / name).resolve()
    if path.parent != AGENT_DIR or not path.is_file():
        raise AppError(
            status_code=404,
            code="agent_file_unavailable",
            message="This agent file is not installed on this server.",
        )
    media_type, filename = entry
    return path, media_type, filename

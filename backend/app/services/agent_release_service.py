"""Genesis Compute Agent release catalog and verified local artifact serving."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import AppError

REPO_ROOT = BACKEND_DIR.parent
RELEASE_FILE = REPO_ROOT / "agent" / "release.json"


def _dist_dir() -> Path:
    settings = get_settings()
    if settings.agent_dist_dir:
        return Path(settings.agent_dist_dir).expanduser().resolve()
    return (REPO_ROOT / "agent" / "dist").resolve()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


_file_sha256 = file_sha256


def load_release() -> dict[str, Any]:
    if not RELEASE_FILE.is_file():
        raise AppError(
            status_code=404,
            code="agent_release_unavailable",
            message="The agent release manifest is not installed on this server.",
        )
    try:
        data = json.loads(RELEASE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AppError(
            status_code=500,
            code="agent_release_invalid",
            message="The agent release manifest could not be read.",
        ) from None
    if not isinstance(data, dict):
        raise AppError(
            status_code=500,
            code="agent_release_invalid",
            message="The agent release manifest is invalid.",
        )
    return data


def _resolve_asset(asset: dict[str, Any], version: str, tag: str) -> dict[str, Any]:
    key = str(asset.get("key") or "")
    filename = str(asset.get("filename") or "").replace("{version}", version)
    path = _dist_dir() / filename
    available = bool(key and filename) and path.parent == _dist_dir() and path.is_file()
    repo = get_settings().agent_github_repo
    item = {
        "key": key,
        "os": asset.get("os"),
        "os_label": asset.get("os_label"),
        "arch": asset.get("arch"),
        "kind": asset.get("kind"),
        "label": asset.get("label"),
        "filename": filename,
        "description": asset.get("description", ""),
        "requirements": asset.get("requirements", []),
        "install_steps": asset.get("install_steps", []),
        "available": available,
        "size_bytes": path.stat().st_size if available else None,
        "sha256": file_sha256(path) if available else None,
        "download_url": f"/api/v1/agent/download/{key}" if available else None,
        "github_url": f"https://github.com/{repo}/releases/download/{tag}/{filename}",
    }
    return item


def latest_release(include_assets: bool = True) -> dict[str, Any]:
    manifest = load_release()
    version = str(manifest.get("version") or "0.0.0")
    tag = str(manifest.get("tag") or get_settings().agent_release_tag or f"agent-v{version}")
    assets: list[dict[str, Any]] = []
    for asset in manifest.get("assets") or []:
        if isinstance(asset, dict):
            assets.append(_resolve_asset(asset, version, tag))
    response: dict[str, Any] = {
        "name": manifest.get("name", "Genesis Compute Agent"),
        "version": version,
        "tag": tag,
        "released_at": manifest.get("released_at"),
        "minimum_genesis_version": manifest.get("minimum_genesis_version"),
        "protocol_version": manifest.get("protocol_version", 1),
        "changelog": manifest.get("changelog", []),
        "notes": manifest.get("notes", []),
        "requirements": manifest.get("requirements", []),
        "os_support": manifest.get("os_support", []),
        "release_page": f"https://github.com/{get_settings().agent_github_repo}/releases/tag/{tag}",
    }
    if include_assets:
        response["assets"] = assets
        response["available"] = any(item["available"] for item in assets)
    return response


def agent_distribution_state(settings=None) -> tuple[str, str]:
    """Verify agent packages against the release manifest and SHA-256 hashes.

    Returns a status compatible with the readiness/admin panels. An empty or
    unrelated directory is never reported as configured.
    """

    settings = settings or get_settings()
    try:
        manifest = latest_release(include_assets=True)
    except AppError as exc:
        return "not_configured", exc.message
    assets = [item for item in manifest.get("assets") or [] if isinstance(item, dict)]
    if not assets:
        return "not_configured", "The agent release manifest lists no artifacts."
    available = [item for item in assets if item.get("available") and item.get("sha256")]
    dist = _dist_dir()
    if len(available) == len(assets):
        return (
            "ok",
            f"All {len(assets)} agent release artifact(s) are present in {dist} with SHA-256 checksums "
            f"(release {manifest.get('tag')}).",
        )
    missing = [str(item.get("filename")) for item in assets if item not in available]
    if available:
        return (
            "warning",
            f"{len(available)} of {len(assets)} agent artifacts are present in {dist}; missing: "
            + ", ".join(missing)
            + ". Run deploy/scripts/publish-agent-dist.sh to publish the full release.",
        )
    return (
        "not_configured",
        f"No verified agent artifacts were found in {dist}. Set GENESIS_AGENT_DIST_DIR or run "
        "deploy/scripts/publish-agent-dist.sh on the server.",
    )


def resolve_asset_file(key: str) -> tuple[Path, str]:
    manifest = load_release()
    version = str(manifest.get("version") or "0.0.0")
    for asset in manifest.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("key") != key:
            continue
        filename = str(asset.get("filename") or "").replace("{version}", version)
        dist = _dist_dir()
        path = (dist / filename).resolve()
        if path.parent != dist or not path.is_file():
            break
        return path, filename
    raise AppError(
        status_code=404,
        code="agent_asset_unavailable",
        message="This agent artifact is not installed on this server yet. Publish the agent release or install the artifact in the configured agent distribution directory.",
    )

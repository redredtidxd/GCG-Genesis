"""Public Genesis Compute Agent release catalog and artifact downloads."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.services import agent_release_service

router = APIRouter(prefix="/agent", tags=["Compute Agent"])


@router.get(
    "/releases/latest",
    summary="Latest official Genesis Compute Agent release, requirements, checksums, and availability",
)
def latest_agent_release() -> dict:
    return agent_release_service.latest_release()


@router.get(
    "/download/{asset_key}",
    summary="Download a compiled Genesis Compute Agent artifact from this server",
)
def download_agent_artifact(asset_key: str) -> FileResponse:
    path, filename = agent_release_service.resolve_asset_file(asset_key)
    digest = agent_release_service.file_sha256(path)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Agent-Artifact": filename,
            "X-Checksum-SHA256": digest,
        },
    )

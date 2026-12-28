from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import FileResponse

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.compute import (
    AgentDatasetListResponse,
    AgentDisconnectRequest,
    AgentDisconnectResponse,
    AgentHeartbeatRequest,
    AgentHeartbeatResponse,
    AgentPairRequest,
    AgentPairResponse,
    ComputeEnvironmentCreate,
    ComputeEnvironmentListResponse,
    ComputeEnvironmentResponse,
    ComputeEventListResponse,
    ComputeSummaryResponse,
    PairingCodeResponse,
)
from app.services import compute_asset_service, compute_service

router = APIRouter(prefix="/compute", tags=["GPU Watcher"])


def _public_agent_file(name: str) -> FileResponse:
    path, media_type, filename = compute_asset_service.resolve_public_agent_file(name)
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/agent/script/gpu_watcher_agent.py",
    include_in_schema=False,
    summary="Download the public GPU Watcher agent script",
)
def download_gpu_watcher_script() -> FileResponse:
    return _public_agent_file("gpu_watcher_agent.py")


@router.get(
    "/agent/notebook/colab_genesis_agent.ipynb",
    include_in_schema=False,
    summary="Download the public GPU Watcher notebook for Colab or Kaggle",
)
def download_colab_notebook() -> FileResponse:
    return _public_agent_file("colab_genesis_agent.ipynb")


def _agent_token(authorization: str | None) -> str:
    if not authorization:
        return ""
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    return credentials.strip()


# ---------------------------------------------------------------------------
# Agent protocol (temporary bearer tokens, no browser session or CSRF)
# ---------------------------------------------------------------------------


@router.post(
    "/agent/pair",
    response_model=AgentPairResponse,
    summary="Exchange a one-time pairing code for a temporary agent token",
)
def pair_agent(payload: AgentPairRequest, request: Request, db: DbSession) -> AgentPairResponse:
    client_key = request.client.host if request.client is not None else "unknown"
    return compute_service.pair_agent(db, payload, client_key=client_key)


@router.post(
    "/agent/heartbeat",
    response_model=AgentHeartbeatResponse,
    summary="Report agent runtime, workload and GPU status",
)
def agent_heartbeat(
    payload: AgentHeartbeatRequest,
    db: DbSession,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AgentHeartbeatResponse:
    return compute_service.heartbeat_agent(db, _agent_token(authorization), payload)


@router.post(
    "/agent/disconnect",
    response_model=AgentDisconnectResponse,
    summary="Report that the agent or runtime is stopping",
)
def agent_disconnect(
    payload: AgentDisconnectRequest,
    db: DbSession,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AgentDisconnectResponse:
    return compute_service.disconnect_agent(db, _agent_token(authorization), payload)


@router.get(
    "/agent/datasets",
    response_model=AgentDatasetListResponse,
    include_in_schema=False,
    summary="List dataset versions owned by the account that paired the agent",
)
def agent_datasets(
    db: DbSession,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AgentDatasetListResponse:
    return compute_service.list_agent_datasets(db, _agent_token(authorization))


@router.get(
    "/agent/datasets/{dataset_id}/download",
    include_in_schema=False,
    summary="Download one authorized dataset version into the paired GPU runtime",
)
def agent_dataset_download(
    dataset_id: str,
    db: DbSession,
    version_id: str | None = Query(default=None, max_length=64),
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> FileResponse:
    path, filename = compute_service.resolve_agent_dataset_file(
        db, _agent_token(authorization), dataset_id, version_id=version_id
    )
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename[:200] or "dataset.txt",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


# ---------------------------------------------------------------------------
# Owner operations (session + CSRF for writes)
# ---------------------------------------------------------------------------


@router.get("/summary", response_model=ComputeSummaryResponse, summary="Compute status summary")
def compute_summary(auth: CurrentAuth, db: DbSession) -> ComputeSummaryResponse:
    return compute_service.compute_summary(db, auth.user.id)


@router.get(
    "/environments",
    response_model=ComputeEnvironmentListResponse,
    summary="List connected compute environments",
)
def list_environments(auth: CurrentAuth, db: DbSession) -> ComputeEnvironmentListResponse:
    return compute_service.list_environments(db, auth.user.id)


@router.post(
    "/environments",
    response_model=PairingCodeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a compute environment and show a one-time pairing code",
)
def create_environment(
    payload: ComputeEnvironmentCreate, auth: CsrfAuth, db: DbSession
) -> PairingCodeResponse:
    return compute_service.create_environment(db, auth.user.id, auth.user.id, payload)


@router.get(
    "/environments/{environment_id}",
    response_model=ComputeEnvironmentResponse,
    summary="Read one compute environment",
)
def get_environment(
    environment_id: str, auth: CurrentAuth, db: DbSession
) -> ComputeEnvironmentResponse:
    return compute_service.get_environment(db, auth.user.id, environment_id)


@router.post(
    "/environments/{environment_id}/pairing-code",
    response_model=PairingCodeResponse,
    summary="Issue a new one-time pairing code and revoke previous agent tokens",
)
def issue_pairing_code(
    environment_id: str, auth: CsrfAuth, db: DbSession
) -> PairingCodeResponse:
    return compute_service.issue_pairing_code(
        db, auth.user.id, auth.user.id, environment_id
    )


@router.post(
    "/environments/{environment_id}/revoke",
    response_model=ComputeEnvironmentResponse,
    summary="Revoke an environment and its agent tokens",
)
def revoke_environment(
    environment_id: str, auth: CsrfAuth, db: DbSession
) -> ComputeEnvironmentResponse:
    return compute_service.revoke_environment(
        db, auth.user.id, auth.user.id, environment_id
    )


@router.get(
    "/events",
    response_model=ComputeEventListResponse,
    summary="List GPU Watcher transitions",
)
def list_events(
    auth: CurrentAuth,
    db: DbSession,
    environment_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ComputeEventListResponse:
    return compute_service.list_events(
        db,
        auth.user.id,
        environment_id=environment_id,
        limit=limit,
        offset=offset,
    )

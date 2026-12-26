from fastapi import APIRouter, Header, Query, Request, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.errors import AppError
from app.schemas.worker import (
    PairingCodeResponse,
    RemoteJobAssignment,
    RemoteJobCreate,
    RemoteJobListResponse,
    RemoteJobProgressRequest,
    RemoteJobResponse,
    RemoteJobResultRequest,
    WorkerActionRequest,
    WorkerCreate,
    WorkerEnrollRequest,
    WorkerEnrollResult,
    WorkerEnrollmentResponse,
    WorkerEventListResponse,
    WorkerHeartbeatRequest,
    WorkerHeartbeatResponse,
    WorkerListResponse,
    WorkerCompatibilityResponse,
    WorkerResponse,
)
from app.services import remote_job_service, worker_service
from app.worker.manager import WorkerManager


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return parts[1].strip()


router = APIRouter(tags=["Workers"])


# ----------------------------------------------------------------------
# Worker-authenticated protocol endpoints (bearer worker token; no session)
# ----------------------------------------------------------------------
@router.post(
    "/workers/enroll",
    response_model=WorkerEnrollResult,
    summary="Exchange a one-time enrollment token for a worker credential",
)
def enroll_worker(
    payload: WorkerEnrollRequest,
    db: DbSession,
    request: Request,
) -> WorkerEnrollResult:
    client_key = request.client.host if request.client else "unknown"
    return worker_service.enroll_worker(db, payload, client_key=client_key)


@router.get(
    "/workers/me",
    response_model=WorkerResponse,
    summary="Read the authenticated worker record",
)
def worker_me(
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> WorkerResponse:
    worker, _token = WorkerManager().authenticate(db, _bearer(authorization))
    db.rollback()
    return worker_service.worker_response(db, worker)


@router.post(
    "/workers/heartbeat",
    response_model=WorkerHeartbeatResponse,
    summary="Authenticated worker heartbeat with real utilization metrics",
)
def worker_heartbeat(
    payload: WorkerHeartbeatRequest,
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> WorkerHeartbeatResponse:
    return worker_service.heartbeat(db, _bearer(authorization), payload)


@router.post(
    "/workers/me/rotate",
    summary="Worker self-service credential rotation",
)
def worker_rotate_self(
    db: DbSession, authorization: str | None = Header(default=None)
) -> dict:
    return worker_service.rotate_self(db, _bearer(authorization))


@router.post(
    "/workers/me/offline",
    response_model=WorkerResponse,
    summary="Graceful worker shutdown notification",
)
def worker_offline(
    db: DbSession,
    authorization: str | None = Header(default=None),
    payload: WorkerActionRequest | None = None,
) -> WorkerResponse:
    worker, _token = WorkerManager().authenticate(db, _bearer(authorization))
    updated = WorkerManager().mark_offline(
        db, worker, reason=(payload.reason if payload and payload.reason else "graceful_shutdown")
    )
    return worker_service.worker_response(db, updated)


@router.get(
    "/workers/me/jobs/next",
    response_model=RemoteJobAssignment | None,
    summary="Claim the next owner-authorized isolated job for this agent",
)
def worker_next_job(
    db: DbSession, authorization: str | None = Header(default=None)
) -> RemoteJobAssignment | None:
    worker, _token = WorkerManager().authenticate(db, _bearer(authorization))
    return remote_job_service.claim_next_remote_job(db, worker)


@router.post(
    "/workers/me/jobs/{job_id}/progress",
    response_model=RemoteJobResponse,
    summary="Report bounded progress for a running isolated job",
)
def worker_remote_job_progress(
    job_id: str,
    payload: RemoteJobProgressRequest,
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> RemoteJobResponse:
    worker, _token = WorkerManager().authenticate(db, _bearer(authorization))
    return remote_job_service.report_progress(db, worker, job_id, payload)


@router.post(
    "/workers/me/jobs/{job_id}/result",
    response_model=RemoteJobResponse,
    summary="Report the validated result of an isolated job",
)
def worker_remote_job_result(
    job_id: str,
    payload: RemoteJobResultRequest,
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> RemoteJobResponse:
    worker, _token = WorkerManager().authenticate(db, _bearer(authorization))
    return remote_job_service.report_result(db, worker, job_id, payload)


# ----------------------------------------------------------------------
# Owner-scoped operator endpoints (session + CSRF)
# ----------------------------------------------------------------------
@router.get(
    "/workers",
    response_model=WorkerListResponse,
    summary="List owner-scoped registered workers",
)
def list_workers(
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> WorkerListResponse:
    return worker_service.list_workers(db, auth.user.id, limit=limit, offset=offset)


@router.post(
    "/workers",
    response_model=WorkerEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a worker and issue a one-time enrollment token",
)
def create_worker(
    payload: WorkerCreate, auth: CsrfAuth, db: DbSession
) -> WorkerEnrollmentResponse:
    return worker_service.create_worker(db, auth.user.id, auth.user.id, payload)


@router.get(
    "/workers/compatibility",
    response_model=WorkerCompatibilityResponse,
    summary="List workers with compatibility reasons for memory, VRAM, PyTorch, and CUDA requirements",
)
def worker_compatibility(
    auth: CurrentAuth,
    db: DbSession,
    min_ram_mb: int = Query(default=0, ge=0, le=100_000_000),
    min_vram_mb: int = Query(default=0, ge=0, le=10_000_000),
    require_torch: bool = Query(default=True),
    require_cuda: bool = Query(default=False),
) -> WorkerCompatibilityResponse:
    return remote_job_service.worker_compatibility(
        db,
        auth.user.id,
        min_ram_mb=min_ram_mb,
        min_vram_mb=min_vram_mb,
        require_torch=require_torch,
        require_cuda=require_cuda,
    )


@router.post(
    "/workers/{worker_id}/pairing-code",
    response_model=PairingCodeResponse,
    summary="Generate a fresh one-time pairing code for a pending or offline worker",
)
def issue_worker_pairing_code(
    worker_id: str, auth: CsrfAuth, db: DbSession
) -> PairingCodeResponse:
    return worker_service.issue_pairing_code(db, auth.user.id, auth.user.id, worker_id)


@router.get(
    "/workers/{worker_id}",
    response_model=WorkerResponse,
    summary="Read worker hardware, capabilities, utilization, and availability",
)
def get_worker(worker_id: str, auth: CurrentAuth, db: DbSession) -> WorkerResponse:
    return worker_service.get_worker(db, auth.user.id, worker_id)


@router.post(
    "/workers/{worker_id}/remote-jobs",
    response_model=RemoteJobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send one owner-authorized isolated job to an online remote agent",
)
def create_worker_remote_job(
    worker_id: str,
    payload: RemoteJobCreate,
    auth: CsrfAuth,
    db: DbSession,
) -> RemoteJobResponse:
    return remote_job_service.create_remote_job(
        db, auth.user.id, auth.user.id, worker_id, payload
    )


@router.get(
    "/workers/{worker_id}/remote-jobs",
    response_model=RemoteJobListResponse,
    summary="List isolated jobs sent to a worker's compute agent",
)
def list_worker_remote_jobs(
    worker_id: str,
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
) -> RemoteJobListResponse:
    return remote_job_service.list_remote_jobs(db, auth.user.id, worker_id, limit=limit)


@router.get(
    "/workers/{worker_id}/remote-jobs/{job_id}",
    response_model=RemoteJobResponse,
    summary="Read one isolated remote job, progress, and validated result",
)
def get_worker_remote_job(
    worker_id: str, job_id: str, auth: CurrentAuth, db: DbSession
) -> RemoteJobResponse:
    return remote_job_service.get_remote_job(db, auth.user.id, worker_id, job_id)


@router.post(
    "/workers/{worker_id}/remote-jobs/{job_id}/cancel",
    response_model=RemoteJobResponse,
    summary="Cancel a queued remote job or request cancellation of a running one",
)
def cancel_worker_remote_job(
    worker_id: str, job_id: str, auth: CsrfAuth, db: DbSession
) -> RemoteJobResponse:
    return remote_job_service.cancel_remote_job(
        db, auth.user.id, auth.user.id, worker_id, job_id
    )


@router.get(
    "/workers/{worker_id}/events",
    response_model=WorkerEventListResponse,
    summary="Read persistent worker event history",
)
def get_worker_events(
    worker_id: str,
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> WorkerEventListResponse:
    return worker_service.worker_events(
        db, auth.user.id, worker_id, limit=limit, offset=offset
    )


@router.get(
    "/workers/{worker_id}/jobs",
    summary="List training jobs assigned to a worker",
)
def get_worker_jobs(
    worker_id: str,
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    return {
        "items": worker_service.worker_jobs(
            db, auth.user.id, worker_id, limit=limit, offset=offset
        )
    }


@router.post(
    "/workers/{worker_id}/rotate-credentials",
    summary="Rotate a worker credential; previous tokens are revoked",
)
def rotate_worker_credentials(
    worker_id: str, auth: CsrfAuth, db: DbSession
) -> dict:
    return worker_service.rotate_credentials(db, auth.user.id, auth.user.id, worker_id)


@router.post(
    "/workers/{worker_id}/enable",
    response_model=WorkerResponse,
    summary="Enable a worker and clear maintenance mode",
)
def enable_worker(worker_id: str, auth: CsrfAuth, db: DbSession) -> WorkerResponse:
    return worker_service.enable_worker(db, auth.user.id, auth.user.id, worker_id)


@router.post(
    "/workers/{worker_id}/disable",
    response_model=WorkerResponse,
    summary="Disable a worker so it receives no new jobs",
)
def disable_worker(worker_id: str, auth: CsrfAuth, db: DbSession) -> WorkerResponse:
    return worker_service.disable_worker(db, auth.user.id, auth.user.id, worker_id)


@router.post(
    "/workers/{worker_id}/drain",
    response_model=WorkerResponse,
    summary="Drain a worker for maintenance without killing active jobs",
)
def drain_worker(worker_id: str, auth: CsrfAuth, db: DbSession) -> WorkerResponse:
    return worker_service.drain_worker(db, auth.user.id, auth.user.id, worker_id)


@router.post(
    "/workers/{worker_id}/revoke",
    response_model=WorkerResponse,
    summary="Revoke a worker and all of its credentials",
)
def revoke_worker(
    worker_id: str,
    auth: CsrfAuth,
    db: DbSession,
    payload: WorkerActionRequest | None = None,
) -> WorkerResponse:
    return worker_service.revoke_worker(
        db, auth.user.id, auth.user.id, worker_id, payload
    )


@router.delete(
    "/workers/{worker_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a worker with no active job",
)
def remove_worker(worker_id: str, auth: CsrfAuth, db: DbSession) -> None:
    worker_service.remove_worker(db, auth.user.id, auth.user.id, worker_id)

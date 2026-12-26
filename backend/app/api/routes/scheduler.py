from fastapi import APIRouter, Query

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.worker import SchedulerQueueResponse
from app.services import worker_service

router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


@router.get(
    "/queue",
    response_model=SchedulerQueueResponse,
    summary="Pending jobs with eligible and rejected workers and reasons",
)
def scheduler_queue(
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
) -> SchedulerQueueResponse:
    snapshot = worker_service.scheduler_queue(db, auth.user.id, limit=limit)
    return SchedulerQueueResponse(**snapshot)


@router.post(
    "/run",
    summary="Run worker recovery, reservation reconciliation, and one scheduling pass",
)
def run_scheduler(auth: CsrfAuth, db: DbSession) -> dict:
    return worker_service.run_scheduler(db, auth.user.id)

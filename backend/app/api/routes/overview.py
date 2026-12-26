from fastapi import APIRouter

from app.api.deps import CurrentAuth, DbSession
from app.schemas.overview import OverviewResponse
from app.services.overview_service import build_overview

router = APIRouter(prefix="/overview", tags=["Overview"])


@router.get("", response_model=OverviewResponse, summary="Read the workspace dashboard")
def read_overview(auth: CurrentAuth, db: DbSession) -> OverviewResponse:
    return build_overview(db, auth.user.id)

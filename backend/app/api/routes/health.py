from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api.deps import DbSession
from app.core.errors import AppError
from app.schemas.overview import HealthResponse, PublicStatusResponse

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse, summary="Check API and database health")
def read_health(db: DbSession) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise AppError(
            status_code=503,
            code="database_unavailable",
            message="The database is not available.",
        ) from None

    return HealthResponse(
        status="ok",
        service="gcg-genesis-api",
        version=__version__,
        database="ok",
    )


@router.get(
    "/status",
    response_model=PublicStatusResponse,
    summary="Public service availability without internal server details",
)
def read_public_status() -> PublicStatusResponse:
    return PublicStatusResponse(
        status="ok",
        available=True,
        service="gcg-genesis-api",
        version=__version__,
    )

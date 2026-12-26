from fastapi import APIRouter

from app.api.deps import CurrentAuth, DbSession
from app.schemas.system import DiagnosticsResponse, HardwareResponse
from app.services import system_service

router = APIRouter(prefix="/system", tags=["System"])


@router.get(
    "/hardware",
    response_model=HardwareResponse,
    summary="Detect real CPU, RAM, disk, GPU, CUDA, and precision capabilities",
)
def read_hardware(auth: CurrentAuth, db: DbSession) -> HardwareResponse:
    return system_service.detect_local_hardware(db, auth.user.id)


@router.get(
    "/diagnostics",
    response_model=DiagnosticsResponse,
    summary="Run real workspace configuration checks for onboarding and operators",
)
def read_diagnostics(auth: CurrentAuth, db: DbSession) -> DiagnosticsResponse:
    return system_service.build_diagnostics(db, auth.user.id)

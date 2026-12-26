from fastapi import APIRouter

from app.api.deps import DbSession, SystemDiagnosticsAuth
from app.schemas.system import DiagnosticsResponse, HardwareResponse, SecurityAuditResponse
from app.services import system_service

router = APIRouter(prefix="/system", tags=["System"])


@router.get(
    "/hardware",
    response_model=HardwareResponse,
    summary="Admin only: detect real CPU, RAM, disk, GPU, CUDA, and precision capabilities",
)
def read_hardware(auth: SystemDiagnosticsAuth, db: DbSession) -> HardwareResponse:
    return system_service.detect_local_hardware(db, auth.user.id)


@router.get(
    "/diagnostics",
    response_model=DiagnosticsResponse,
    summary="Admin only: run real workspace configuration checks for operators",
)
def read_diagnostics(auth: SystemDiagnosticsAuth, db: DbSession) -> DiagnosticsResponse:
    return system_service.build_diagnostics(db, auth.user.id)


@router.get(
    "/security",
    response_model=SecurityAuditResponse,
    summary="Admin only: diagnose HTTPS, cookies, API docs exposure and production settings",
)
def read_security(auth: SystemDiagnosticsAuth) -> SecurityAuditResponse:
    return system_service.build_security_diagnostics()

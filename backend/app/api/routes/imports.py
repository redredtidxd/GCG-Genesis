from fastapi import APIRouter, Query, status

from app.api.deps import CsrfAuth, CurrentAuth, DbSession, SystemDiagnosticsAuth
from app.core.permissions import Permission, role_has_permission
from app.schemas.source_import import (
    ImportedCheckpointResumeRequest,
    ImportedResourceListResponse,
    ProviderProfileResponse,
    SourceImportExecuteRequest,
    SourceImportListResponse,
    SourceImportResponse,
    SourceScanRequest,
    SourceStatusResponse,
    UnexusProjectResponse,
)
from app.schemas.training import TrainingJobResponse
from app.services import source_import_service

router = APIRouter(prefix="/imports", tags=["uNexus Importer"])


@router.get(
    "/source",
    response_model=SourceStatusResponse,
    summary="Admin only: describe the configured read-only source directory without reading files",
)
def get_import_source(auth: SystemDiagnosticsAuth) -> SourceStatusResponse:
    return source_import_service.source_status()


@router.get(
    "/profile",
    response_model=ProviderProfileResponse,
    summary="Describe importer capabilities and the documented uNexus ON-U-001 reference profile",
)
def get_import_profile(auth: CurrentAuth) -> ProviderProfileResponse:
    return source_import_service.provider_profile()


@router.post(
    "/scan",
    response_model=SourceImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Scan an authorized source read-only and create a staged import preview",
)
def scan_import_source(
    payload: SourceScanRequest, auth: CsrfAuth, db: DbSession
) -> SourceImportResponse:
    return source_import_service.scan_source_import(
        db,
        auth.user.id,
        auth.user.id,
        payload,
        # Arbitrary server paths are an operator-only capability. Normal users can
        # only scan the configured authorized source directory.
        allow_external_path=role_has_permission(
            auth.user.role, Permission.SYSTEM_DIAGNOSTICS
        ),
    )


@router.get(
    "/provenance",
    response_model=ImportedResourceListResponse,
    summary="List owner-scoped provenance links for imported resources",
)
def list_import_provenance(
    auth: CurrentAuth,
    db: DbSession,
    import_id: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=64),
    resource_type: str | None = Query(default=None, max_length=24),
    resource_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ImportedResourceListResponse:
    return source_import_service.list_resources(
        db,
        auth.user.id,
        import_id=import_id,
        project_id=project_id,
        resource_type=resource_type,
        resource_id=resource_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/projects/{project_id}",
    response_model=UnexusProjectResponse,
    summary="Read the imported uNexus project view with provenance, verification, and compatibility warnings",
)
def get_imported_project_view(
    project_id: str,
    auth: CurrentAuth,
    db: DbSession,
    provider: str | None = Query(default=None, max_length=24),
) -> UnexusProjectResponse:
    return source_import_service.unexus_project_view(
        db, auth.user.id, project_id, provider=provider
    )


@router.get(
    "",
    response_model=SourceImportListResponse,
    summary="List owner-scoped source scans and import history",
)
def list_imports(
    auth: CurrentAuth,
    db: DbSession,
    project_id: str | None = Query(default=None, max_length=64),
    provider: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> SourceImportListResponse:
    return source_import_service.list_source_imports(
        db,
        auth.user.id,
        project_id=project_id,
        provider=provider,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{import_id}",
    response_model=SourceImportResponse,
    summary="Read a stored scan, preview, import progress, and final report",
)
def get_import(
    import_id: str, auth: CurrentAuth, db: DbSession
) -> SourceImportResponse:
    return source_import_service.get_source_import(db, auth.user.id, import_id)


@router.post(
    "/{import_id}/import",
    response_model=SourceImportResponse,
    summary="Execute a confirmed, partial-capable staged import from the scanned source",
)
def execute_import(
    import_id: str,
    payload: SourceImportExecuteRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> SourceImportResponse:
    return source_import_service.execute_source_import(
        db, auth.user.id, auth.user.id, import_id, payload
    )


@router.post(
    "/{import_id}/verify",
    response_model=SourceImportResponse,
    summary="Re-verify imported artifact checksums and confirm the read-only source is unchanged",
)
def verify_import(
    import_id: str, auth: CsrfAuth, db: DbSession
) -> SourceImportResponse:
    return source_import_service.verify_source_import(
        db, auth.user.id, auth.user.id, import_id
    )


@router.get(
    "/{import_id}/resources",
    response_model=ImportedResourceListResponse,
    summary="List provenance records created by one import",
)
def list_import_resources(
    import_id: str,
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ImportedResourceListResponse:
    return source_import_service.list_resources(
        db, auth.user.id, import_id=import_id, limit=limit, offset=offset
    )


@router.post(
    "/{import_id}/resume",
    response_model=TrainingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create a controlled new Genesis training job from an imported verified checkpoint",
)
def resume_imported_checkpoint(
    import_id: str,
    payload: ImportedCheckpointResumeRequest,
    auth: CsrfAuth,
    db: DbSession,
) -> TrainingJobResponse:
    return source_import_service.resume_imported_checkpoint(
        db,
        auth.user.id,
        auth.user.id,
        import_id,
        checkpoint_id=payload.checkpoint_id,
        mode=payload.mode,
    )

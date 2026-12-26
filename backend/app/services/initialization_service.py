"""Persist model initialization provenance without importing torch into the API."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.utils import new_id, utcnow
from app.models.model import ModelVersion, RegisteredModel
from app.models.model_initialization import ModelInitialization
from app.schemas.initialization import (
    ModelInitializationListResponse,
    ModelInitializationResponse,
)
from app.schemas.model import ModelConfig, ParamBreakdown
from app.services import audit_service, model_service

SUPPORTED_INIT_DTYPES = {"float32", "bfloat16", "float16"}


def _response(row: ModelInitialization) -> ModelInitializationResponse:
    return ModelInitializationResponse(
        id=row.id,
        model_version_id=row.model_version_id,
        registry_key=row.registry_key,
        architecture_name=row.architecture_name,
        seed=row.seed,
        device=row.device,
        dtype=row.dtype,
        estimated_param_count=row.estimated_param_count,
        actual_param_count=row.actual_param_count,
        param_breakdown=ParamBreakdown.model_validate(row.param_breakdown),
        config_hash=row.config_hash,
        architecture_metadata=row.architecture_metadata,
        provenance=row.provenance,
        weights_persisted=row.weights_persisted,
        created_at=row.created_at,
    )


def initialize_version(
    db: Session,
    owner_id: str,
    version_id: str,
    *,
    seed: int = 42,
    device: str = "cpu",
    dtype: str = "float32",
    actor_id: str | None = None,
) -> ModelInitializationResponse:
    """Instantiate the model version on a worker and store initialization provenance.

    This function lazily imports the PyTorch-backed initializer, so route modules
    that never call it keep working without PyTorch installed.
    """

    row = db.execute(
        select(ModelVersion, RegisteredModel)
        .join(RegisteredModel, RegisteredModel.id == ModelVersion.model_id)
        .where(
            ModelVersion.id == version_id,
            RegisteredModel.owner_id == owner_id,
        )
    ).first()
    if row is None:
        raise AppError(
            status_code=404, code="model_version_not_found", message="Model version not found."
        )
    version, model = row
    if model.status == "archived":
        raise AppError(
            status_code=409,
            code="model_archived",
            message="This model is archived. Restore it before initializing a version.",
        )

    try:
        config = ModelConfig.model_validate(version.config)
    except Exception as exc:
        raise AppError(
            status_code=422,
            code="model_config_invalid",
            message=f"The stored model configuration is invalid: {exc}",
        ) from exc

    if dtype not in SUPPORTED_INIT_DTYPES:
        raise AppError(
            status_code=422,
            code="initialization_dtype_invalid",
            message=f"Unsupported dtype '{dtype}'. Use float32, bfloat16 or float16.",
        )

    from app.engine.initialization import InitializationError, initialize_model
    from app.engine.registry import ArchitectureError

    try:
        result = initialize_model(config, seed=seed, device=device, dtype=dtype)
    except (InitializationError, ArchitectureError) as exc:
        raise AppError(
            status_code=422, code="model_initialization_failed", message=str(exc)
        ) from exc

    attribution_id = actor_id or owner_id
    init_id = new_id()
    now = utcnow()
    init_row = ModelInitialization(
        id=init_id,
        owner_id=owner_id,
        model_version_id=version.id,
        registry_key=result.architecture_metadata["registry_key"],
        architecture_name=result.architecture_metadata["display_name"],
        seed=seed,
        device=device,
        dtype=dtype,
        estimated_param_count=result.estimated_param_count,
        actual_param_count=result.actual_param_count,
        param_breakdown=result.param_breakdown,
        config_hash=result.config_hash,
        architecture_metadata=result.architecture_metadata,
        provenance=result.provenance,
        weights_persisted=False,
        created_at=now,
    )
    db.add(init_row)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=attribution_id,
        action="model.initialized",
        resource_type="model_version",
        resource_id=version.id,
        summary=(
            f"Initialized {model.name} {version.version} with "
            f"{result.actual_param_count:,} parameters (seed {seed}, {dtype}, {device})."
        ),
        details={
            "model_id": model.id,
            "version_id": version.id,
            "initialization_id": init_id,
            "registry_key": result.architecture_metadata["registry_key"],
            "actual_param_count": result.actual_param_count,
            "estimated_param_count": result.estimated_param_count,
            "seed": seed,
            "device": device,
            "dtype": dtype,
            "weights_persisted": False,
        },
    )
    db.commit()
    db.refresh(init_row)
    return _response(init_row)


def list_initializations(
    db: Session, owner_id: str, model_id: str, version_id: str
) -> ModelInitializationListResponse:
    _, version, _ = model_service.get_version(db, owner_id, model_id, version_id)
    rows = list(
        db.scalars(
            select(ModelInitialization)
            .where(
                ModelInitialization.owner_id == owner_id,
                ModelInitialization.model_version_id == version.id,
            )
            .order_by(ModelInitialization.created_at.desc(), ModelInitialization.id.desc())
        )
    )
    return ModelInitializationListResponse(
        items=[_response(row) for row in rows], total=len(rows)
    )


def latest_for_version(
    db: Session, owner_id: str, version_id: str
) -> ModelInitialization | None:
    return db.scalar(
        select(ModelInitialization)
        .where(
            ModelInitialization.owner_id == owner_id,
            ModelInitialization.model_version_id == version_id,
        )
        .order_by(ModelInitialization.created_at.desc(), ModelInitialization.id.desc())
        .limit(1)
    )


def initialization_metadata() -> dict[str, Any]:
    """Summary for CLI help and docs: available architectures and families (pure Python)."""

    from app.engine.registry import default_registry

    return {
        "architectures": [
            {
                "key": spec.key,
                "display_name": spec.display_name,
                "families": list(spec.families),
            }
            for spec in default_registry.list_specs()
        ],
        "families": default_registry.family_catalog(),
    }

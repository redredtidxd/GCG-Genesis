from typing import Any

from pydantic import BaseModel

from app.schemas.common import UtcDatetime
from app.schemas.model import ParamBreakdown


class ModelInitializationResponse(BaseModel):
    id: str
    model_version_id: str
    registry_key: str
    architecture_name: str
    seed: int
    device: str
    dtype: str
    estimated_param_count: int
    actual_param_count: int
    param_breakdown: ParamBreakdown
    config_hash: str
    architecture_metadata: dict[str, Any]
    provenance: dict[str, Any]
    weights_persisted: bool
    created_at: UtcDatetime


class ModelInitializationListResponse(BaseModel):
    items: list[ModelInitializationResponse]
    total: int

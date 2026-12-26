from typing import Literal

from pydantic import BaseModel, Field

from app.core.utils import utcnow
from app.schemas.common import UtcDatetime


class LocalGpuInfo(BaseModel):
    index: int
    name: str
    memory_total_mb: int | None = None
    memory_free_mb: int | None = None
    memory_used_mb: int | None = None
    utilization_percent: float | None = None
    driver_version: str | None = None
    compute_capability: str | None = None
    fp16_supported: bool | None = None
    bf16_supported: bool | None = None
    source: str = "torch"


class HardwareCapabilities(BaseModel):
    fp32: bool = True
    fp16: bool = False
    bf16: bool = False


class HardwareResponse(BaseModel):
    detected_at: UtcDatetime = Field(default_factory=utcnow, validate_default=True)
    hostname: str = ""
    os_name: str = ""
    architecture: str = ""
    cpu_model: str = ""
    cpu_logical_cores: int | None = None
    cpu_physical_cores: int | None = None
    ram_total_mb: int | None = None
    ram_available_mb: int | None = None
    disk_total_bytes: int | None = None
    disk_free_bytes: int | None = None
    storage_used_bytes: int = 0
    storage_limit_bytes: int = 0
    torch_installed: bool = False
    torch_version: str | None = None
    cuda_available: bool = False
    cuda_version: str | None = None
    cuda_device_count: int = 0
    gpus: list[LocalGpuInfo] = Field(default_factory=list)
    capabilities: HardwareCapabilities = Field(default_factory=HardwareCapabilities)
    message: str = ""


class DiagnosticCheck(BaseModel):
    key: str
    label: str
    status: Literal["ok", "warning", "error", "info"]
    detail: str
    action: str | None = None
    action_path: str | None = None


class DiagnosticsResponse(BaseModel):
    generated_at: UtcDatetime = Field(default_factory=utcnow, validate_default=True)
    version: str
    environment: str
    overall: Literal["ok", "warning", "error"]
    checks: list[DiagnosticCheck]


class SecurityAuditResponse(BaseModel):
    """Administrative production security diagnosis (HTTPS, cookies, exposure)."""

    generated_at: UtcDatetime = Field(default_factory=utcnow, validate_default=True)
    version: str
    environment: str
    overall: Literal["ok", "warning", "error"]
    # A deployment is never reported as fully secure while it uses plain HTTP.
    secure: bool
    https_enabled: bool
    cookie_secure: bool
    docs_exposed: bool
    insecure_http_allowed: bool
    public_url_scheme: str
    warnings: list[str] = Field(default_factory=list)
    checks: list[DiagnosticCheck]

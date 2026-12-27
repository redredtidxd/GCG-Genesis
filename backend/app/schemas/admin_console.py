from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import UtcDatetime
from app.schemas.system import HardwareResponse

ReadinessStatus = Literal["ok", "warning", "error", "not_configured", "manual", "unverifiable"]


class AdminStateResponse(BaseModel):
    initialized: bool
    authenticated: bool
    csrf_token: str | None = None
    idle_timeout_minutes: int
    https_required: bool
    https_active: bool


class AdminLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=16)
    recovery_code: str | None = Field(default=None, max_length=32)


class AdminAuthResponse(BaseModel):
    csrf_token: str
    idle_timeout_minutes: int


class ServiceState(BaseModel):
    name: str
    status: Literal["ok", "warning", "error", "unknown", "unverifiable", "not_configured"]
    detail: str


class AdminAlert(BaseModel):
    severity: Literal["info", "warning", "error"]
    title: str
    detail: str


class AdminCounts(BaseModel):
    total: int = 0
    active: int = 0
    suspended: int = 0
    recent: int = 0


class WorkerCounts(BaseModel):
    total: int = 0
    online: int = 0


class TrainingCounts(BaseModel):
    running: int = 0
    queued: int = 0
    failed: int = 0
    completed: int = 0


class ReadinessSummary(BaseModel):
    overall: ReadinessStatus
    ok: int = 0
    warning: int = 0
    error: int = 0
    not_configured: int = 0
    manual: int = 0
    unverifiable: int = 0


class AdminOverviewResponse(BaseModel):
    version: str
    environment: str
    uptime_seconds: int
    started_at: UtcDatetime
    public_app_url: str
    services: list[ServiceState]
    users: AdminCounts
    workers: WorkerCounts
    training: TrainingCounts
    alerts: list[AdminAlert]
    readiness: ReadinessSummary


class ConsoleUserResponse(BaseModel):
    id: str
    email: str
    name: str
    role: str
    email_verified: bool
    suspended: bool
    suspended_at: UtcDatetime | None = None
    suspended_reason: str | None = None
    created_at: UtcDatetime
    last_login_at: UtcDatetime | None = None
    active_sessions: int = 0


class ConsoleUserListResponse(BaseModel):
    items: list[ConsoleUserResponse]
    total: int
    limit: int
    offset: int


class UserSuspendRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    confirm: bool = False

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return value.strip()


class InfrastructureWorker(BaseModel):
    id: str
    name: str
    owner_email: str | None = None
    status: str
    enabled: bool
    last_heartbeat_at: UtcDatetime | None = None
    heartbeat_fresh: bool = False
    connection_status: str | None = None
    cpu_count: int | None = None
    ram_total_mb: int | None = None
    gpu_info: Any | None = None


class InfrastructureAgent(BaseModel):
    id: str
    name: str
    owner_email: str | None = None
    provider: str
    status: str
    runtime_status: str | None = None
    agent_version: str | None = None
    last_heartbeat_at: UtcDatetime | None = None


class TaskCounts(BaseModel):
    queued: int = 0
    running: int = 0
    completed: int = 0
    failed: int = 0
    cancelled: int = 0


class AdminInfrastructureResponse(BaseModel):
    services: list[ServiceState]
    resources: HardwareResponse
    database: ServiceState
    migrations: ServiceState
    https: ServiceState
    workers: list[InfrastructureWorker]
    agents: list[InfrastructureAgent]
    tasks: TaskCounts


class TrainingRow(BaseModel):
    id: str
    model_name: str
    owner_email: str | None = None
    status: str
    strategy: str
    current_step: int
    max_steps: int
    train_loss: float | None = None
    error_message: str | None = None
    created_at: UtcDatetime
    started_at: UtcDatetime | None = None
    finished_at: UtcDatetime | None = None


class AdminModelsResponse(BaseModel):
    registered_models: int
    model_versions: int
    running: int
    queued: int
    failed: int
    completed: int
    cancelled: int
    workers_total: int
    workers_online: int
    remote_jobs_queued: int
    remote_jobs_running: int
    workers: list[InfrastructureWorker]
    recent_trainings: list[TrainingRow]


class AdminSystemResponse(BaseModel):
    version: str
    environment: str
    config: dict[str, Any]
    services: list[ServiceState]
    logs: list[str]
    integrations: list[ServiceState]


class AdminSessionResponse(BaseModel):
    id: str
    created_at: UtcDatetime
    expires_at: UtcDatetime
    last_seen_at: UtcDatetime
    ip_address: str | None = None
    user_agent: str | None = None
    current: bool = False


class AdminSecurityEventResponse(BaseModel):
    id: str
    kind: str
    ip_address: str | None = None
    user_agent: str | None = None
    summary: str
    details: dict[str, Any] | None = None
    created_at: UtcDatetime


class AdminSecurityResponse(BaseModel):
    sessions: list[AdminSessionResponse]
    events: list[AdminSecurityEventResponse]
    failed_attempts_recent: int
    account_failed_attempts: int
    locked_until: UtcDatetime | None = None
    config: dict[str, Any]


class BackupFile(BaseModel):
    name: str
    size_bytes: int
    modified_at: UtcDatetime


class ArtifactStats(BaseModel):
    count: int
    total_bytes: int


class AdminMaintenanceResponse(BaseModel):
    version: str
    update_check: ServiceState
    backups: list[BackupFile]
    backup_status: ServiceState
    artifacts: ArtifactStats
    commands: list[str]


class IntegrityCheckResponse(BaseModel):
    checked: int
    missing: int
    mismatched: int
    db_ok: bool
    detail: str
    checked_at: UtcDatetime


class ReadinessCheck(BaseModel):
    key: str
    name: str
    category: str
    status: ReadinessStatus
    meaning: str
    why_it_matters: str
    missing: str | None = None
    how_to_fix: str | None = None
    commands: list[str] = Field(default_factory=list)
    requires_ssh: bool = False
    requires_manual: bool = False
    requires_credentials: bool = False
    auto_fixable: bool = False
    details: str | None = None


class SetupStep(BaseModel):
    title: str
    detail: str
    technical: str | None = None
    commands: list[str] = Field(default_factory=list)


class SetupGuide(BaseModel):
    key: str
    title: str
    summary: str
    status: ReadinessStatus
    steps: list[SetupStep]
    env_vars: list[str] = Field(default_factory=list)
    requires_ssh: bool = False
    requires_credentials: bool = False
    verify: str | None = None


class ReadinessResponse(BaseModel):
    generated_at: UtcDatetime
    version: str
    overall: ReadinessStatus
    summary: ReadinessSummary
    checks: list[ReadinessCheck]
    guides: list[SetupGuide]


class TestEmailRequest(BaseModel):
    to: str = Field(min_length=3, max_length=320)
    confirm: bool = False


class UserPasswordResetRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    confirm: bool = False

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return value.strip()


class UserPasswordResetResponse(BaseModel):
    user_id: str
    email: str
    message: str
    reset_link: str | None = None
    email_sent: bool = False
    expires_at: UtcDatetime
    must_change_password: bool = True

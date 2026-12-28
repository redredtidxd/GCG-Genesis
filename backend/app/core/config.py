from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _split_csv(value: str) -> list[str]:
    return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    """Runtime configuration. Every value can be set with a GENESIS_ env var."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="GENESIS_",
        extra="ignore",
    )

    app_name: str = "GCG Genesis API"
    environment: Literal["development", "test", "production"] = "development"
    public_app_url: str = "http://localhost:5173"

    # Account platform. Registration stays open unless explicitly disabled.
    registration_enabled: bool = True
    email_delivery: Literal["disabled", "console", "smtp"] = "disabled"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "genesis@localhost"
    smtp_starttls: bool = True
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=240)
    email_verification_ttl_hours: int = Field(default=24, ge=1, le=168)
    api_prefix: str = "/api/v1"
    database_url: str = ""
    auto_migrate: bool = True
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_hosts: str = "localhost,127.0.0.1,testserver"
    session_cookie_name: str = "gcg_session"
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False

    # Private owner admin console. Independent from workspace accounts.
    admin_session_cookie_name: str = "gcg_admin_session"
    admin_session_idle_minutes: int = Field(default=30, ge=5, le=240)
    admin_session_ttl_hours: int = Field(default=8, ge=1, le=72)
    admin_max_failed_attempts: int = Field(default=5, ge=3, le=20)
    admin_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    # Fernet key protecting the admin TOTP secret at rest. Empty = sibling of artifact_root.
    admin_key_file: str = ""
    backup_dir: str = ""
    # Backup encryption passphrase. Empty keeps the legacy unencrypted format.
    backup_encryption_key: str = ""
    backup_retention_count: int = Field(default=14, ge=1, le=365)
    # Optional command that receives the finished backup path as its last argument
    # (for example rclone copy to an external provider). Failures are logged.
    backup_offsite_command: str = ""
    readiness_live_checks: bool = True

    # Shared rate limiting. Empty keeps the in-process limiter (single API process).
    redis_url: str = ""
    api_rate_limit_per_minute: int = Field(default=600, ge=1, le=100_000)
    upload_rate_limit_per_minute: int = Field(default=30, ge=1, le=10_000)
    auth_rate_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    oauth_rate_limit_per_minute: int = Field(default=60, ge=1, le=10_000)
    public_rate_limit_per_minute: int = Field(default=240, ge=1, le=100_000)
    agent_rate_limit_per_minute: int = Field(default=1200, ge=1, le=100_000)

    # Application log files with rotation (read by the admin console without journald access).
    log_dir: str = ""
    log_max_bytes: int = Field(default=10_000_000, ge=100_000)
    log_backup_count: int = Field(default=5, ge=1, le=50)
    # Explicit opt-in for HTTP/IP deployments without a domain or TLS certificate.
    # Never enable this on an untrusted network: session cookies travel in clear text.
    allow_insecure_http: bool = False
    # Optional built frontend directory served by the API as a single-origin web app.
    frontend_dir: str = ""
    log_level: str = "INFO"
    expose_docs: bool = True
    max_request_bytes: int = 1_000_000

    # Google Drive integration (OAuth 2.0, read-only drive.readonly scope).
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_drive_redirect_uri: str = ""
    # Secret used to encrypt stored OAuth tokens. Set a long random value.
    integration_encryption_key: str = ""
    google_drive_max_import_bytes: int = Field(default=2_000_000_000, gt=0, le=8_000_000_000)

    # Shared artifact store and Phase 2 upload limits.
    artifact_root: str = ""
    max_upload_bytes: int = Field(default=25_000_000, gt=0, le=1_000_000_000)
    max_storage_bytes: int = Field(default=500_000_000, gt=0)
    max_dataset_records: int = Field(default=50_000, gt=0, le=5_000_000)
    max_record_chars: int = Field(default=100_000, gt=0, le=10_000_000)

    # Tokenizer Manager. GENESIS_UNEXUS_SOURCE_DIR is an optional, read-only
    # directory containing authorized original uNexus tokenizer files.
    max_tokenizer_file_bytes: int = Field(default=10_000_000, gt=0, le=100_000_000)
    unexus_source_dir: str = ""

    # M7 external source importer limits. The source tree/archive is always read-only.
    source_import_max_file_bytes: int = Field(default=2_000_000_000, gt=0, le=8_000_000_000)
    source_import_max_total_bytes: int = Field(default=10_000_000_000, gt=0, le=40_000_000_000)
    source_import_max_files: int = Field(default=500, gt=0, le=5000)
    source_import_archive_max_bytes: int = Field(default=500_000_000, gt=0, le=4_000_000_000)
    source_import_archive_max_members: int = Field(default=1000, gt=0, le=5000)
    source_import_max_compression_ratio: int = Field(default=1000, gt=0, le=100_000)

    # Dataset Pipeline worker. Inline execution schedules the same worker code
    # after an API request; disable it when a separate durable worker process runs.
    pipeline_inline_execution: bool = True
    pipeline_lease_seconds: int = Field(default=120, ge=5, le=3600)
    pipeline_worker_poll_seconds: float = Field(default=2.0, gt=0, le=60.0)

    # M4 Training Engine worker. Inline execution schedules the same training
    # worker code after the start endpoint; disable it for a standalone worker.
    training_inline_execution: bool = True
    training_lease_seconds: int = Field(default=120, ge=5, le=3600)
    training_worker_poll_seconds: float = Field(default=2.0, gt=0, le=60.0)

    # M5 Checkpoint Manager retention and storage reporting. Retention defaults
    # prioritize keeping resumable state over saving disk space.
    checkpoint_keep_latest: int = Field(default=3, ge=1, le=100)
    checkpoint_keep_best: int = Field(default=3, ge=0, le=100)
    checkpoint_keep_manual: bool = True
    checkpoint_storage_limit_bytes: int = Field(default=1_000_000_000, gt=0)

    # M6 Worker System orchestration, leases, runtime limits, and scheduling.
    worker_heartbeat_seconds: int = Field(default=15, ge=1, le=600)
    worker_heartbeat_timeout_seconds: int = Field(default=45, ge=10, le=3600)
    worker_enrollment_ttl_minutes: int = Field(default=10, ge=1, le=1440)
    worker_token_ttl_days: int = Field(default=30, ge=1, le=3650)
    worker_grace_seconds: int = Field(default=30, ge=1, le=3600)
    worker_max_job_duration_minutes: int = Field(default=1440, ge=1, le=525_600)
    worker_max_jobs_per_owner: int = Field(default=4, ge=1, le=1000)
    worker_monitor_interval_seconds: int = Field(default=10, ge=1, le=3600)
    worker_poll_seconds: float = Field(default=2.0, gt=0, le=60.0)
    worker_rate_limit_per_minute: int = Field(default=180, ge=1, le=10_000)
    # Optional standalone worker settings (read by app.worker.worker when flags are omitted).
    worker_api_url: str = ""
    worker_token: str = ""
    worker_enrollment_token: str = ""
    worker_enroll_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    evaluation_inline_execution: bool = True

    # M5.1 Genesis Compute Agent distribution and release metadata.
    # GENESIS_AGENT_DIST_DIR points to compiled release artifacts served by the
    # public /agent/download endpoints. Operators populate this directory from the
    # verified release bundle; when a file is absent the UI reports it as unavailable.
    agent_dist_dir: str = ""
    agent_github_repo: str = "redredtidxd/GCG-Genesis"
    agent_release_tag: str = "agent-v1.0.0"

    # M6 live event streaming.
    event_ws_poll_seconds: float = Field(default=0.5, gt=0, le=30.0)
    event_ws_heartbeat_seconds: int = Field(default=15, ge=1, le=300)
    event_ws_rate_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    event_ws_max_replay: int = Field(default=500, ge=1, le=5000)

    # GPU Watcher monitoring protocol.
    compute_heartbeat_timeout_seconds: int = Field(default=45, ge=10, le=600)
    compute_heartbeat_min_interval_ms: int = Field(default=1000, ge=0, le=60_000)
    agent_token_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    pairing_code_ttl_minutes: int = Field(default=10, ge=1, le=60)
    pairing_rate_limit_per_minute: int = Field(default=20, ge=1, le=120)

    @model_validator(mode="after")
    def apply_defaults_and_guardrails(self) -> "Settings":
        if not self.database_url:
            database_path = (BACKEND_DIR / "data" / "genesis.db").as_posix()
            self.database_url = f"sqlite:///{database_path}"
        if not self.artifact_root:
            self.artifact_root = (BACKEND_DIR / "data" / "artifacts").as_posix()
        if not self.admin_key_file:
            self.admin_key_file = (Path(self.artifact_root).parent / "admin.key").as_posix()

        self.allowed_origins = ",".join(_split_csv(self.allowed_origins))
        self.allowed_hosts = ",".join(item.strip() for item in self.allowed_hosts.split(",") if item.strip())

        if "*" in self.allowed_origins_list:
            raise ValueError("GENESIS_ALLOWED_ORIGINS cannot contain '*' because sessions use cookies.")

        if self.environment == "production" and self.database_url.startswith("sqlite"):
            raise ValueError(
                "GENESIS_DATABASE_URL must be PostgreSQL when GENESIS_ENVIRONMENT=production."
            )

        if (
            self.environment == "production"
            and not self.cookie_secure
            and not self.allow_insecure_http
        ):
            raise ValueError(
                "GENESIS_COOKIE_SECURE must be true when GENESIS_ENVIRONMENT=production "
                "(or set GENESIS_ALLOW_INSECURE_HTTP=true for an explicit HTTP/IP deployment)."
            )

        if self.environment == "production" and self.email_delivery == "console":
            raise ValueError(
                "GENESIS_EMAIL_DELIVERY=console logs secret links and is not allowed in production."
            )

        if self.email_delivery == "smtp" and not self.smtp_host:
            raise ValueError("GENESIS_SMTP_HOST is required when GENESIS_EMAIL_DELIVERY=smtp.")

        if self.environment == "production" and "expose_docs" not in self.model_fields_set:
            self.expose_docs = False

        if self.max_upload_bytes > self.max_storage_bytes:
            raise ValueError("GENESIS_MAX_UPLOAD_BYTES cannot exceed GENESIS_MAX_STORAGE_BYTES.")

        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        return _split_csv(self.allowed_origins)

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

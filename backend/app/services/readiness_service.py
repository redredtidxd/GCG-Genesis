"""Production Readiness diagnostics and setup guides for the owner admin console.

Every check reports what it verifies, why it matters, what is missing and exact
commands. Live network checks only contact the configured public host and are
skipped in tests. Nothing is reported as working unless it was actually observed.
"""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import BACKEND_DIR, Settings, get_settings
from app.core.rate_limit import redis_status
from app.core.utils import utcnow
from app.models.admin_console import AdminAccount, AdminSecurityEvent
from app.services.agent_release_service import agent_distribution_state, load_release
from app.models.artifact import Artifact
from app.models.compute import ComputeEnvironment
from app.models.google_drive import GoogleDriveConnection
from app.models.worker import Worker
from app.schemas.admin_console import (
    ReadinessCheck,
    ReadinessResponse,
    ReadinessStatus,
    ReadinessSummary,
    SetupGuide,
    SetupStep,
)

DEPLOY_DIR = "/opt/genesis"
ENV_FILE = "/etc/genesis/genesis.env"
BACKUP_DEFAULT_DIR = "/var/backups/genesis"

_live_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str, ttl: int, factory):
    now = time.monotonic()
    hit = _live_cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = factory()
    _live_cache[key] = (now, value)
    return value


def clear_live_cache() -> None:
    _live_cache.clear()


def _public_host(settings: Settings) -> str | None:
    url = (settings.public_app_url or "").strip()
    if "://" not in url:
        return None
    host = url.split("://", 1)[1].split("/", 1)[0]
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    if host.startswith("["):
        return host.split("]", 1)[0].lstrip("[") or None
    return host.split(":", 1)[0] or None


def _is_public_host(host: str | None) -> bool:
    if not host:
        return False
    lowered = host.lower()
    if lowered in {"localhost", "127.0.0.1", "::1", "testserver"} or lowered.endswith(".local"):
        return False
    try:
        address = ipaddress.ip_address(lowered)
        return not (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved)
    except ValueError:
        return True


def _live_enabled(settings: Settings) -> bool:
    return bool(settings.readiness_live_checks) and settings.environment != "test"


def systemd_state(unit: str, settings: Settings | None = None) -> tuple[str, str]:
    settings = settings or get_settings()
    if settings.environment == "test" or os.name == "nt":
        return "unverifiable", "systemd state cannot be checked from this environment."
    executable = shutil.which("systemctl")
    if not executable:
        return "unverifiable", "systemctl is not available in this environment."
    try:
        result = subprocess.run(
            [executable, "is-active", unit],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unverifiable", f"Could not query systemd unit {unit}."
    state = (result.stdout or "").strip().splitlines()[0] if result.stdout.strip() else "unknown"
    if state == "active":
        return "ok", f"systemd unit {unit} is active."
    if state in {"inactive", "failed", "deactivating", "activating"}:
        return "error" if state == "failed" else "warning", f"systemd unit {unit} is {state}."
    return "unverifiable", f"systemd unit {unit} reported state '{state}'."


def database_version(db: Session) -> str | None:
    try:
        row = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
    except SQLAlchemyError:
        db.rollback()
        return None
    return str(row[0]) if row and row[0] else None


def alembic_heads() -> list[str]:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        return list(ScriptDirectory.from_config(config).get_heads())
    except Exception:
        return []


def migrations_state(db: Session) -> tuple[str, str, str | None]:
    current = database_version(db)
    heads = alembic_heads()
    if not heads:
        return "unverifiable", "Alembic revision files could not be read.", current
    if current and current in heads:
        return "ok", f"Database revision {current} matches the code head.", current
    if current:
        return (
            "error",
            f"Database revision {current} does not match code head {', '.join(heads)}. Run migrations.",
            current,
        )
    return "warning", "No alembic_version row was found. Run `alembic upgrade head`.", None


def tls_probe(settings: Settings) -> dict[str, Any]:
    host = _public_host(settings)
    if not _is_public_host(host):
        return {"status": "unverifiable", "detail": "The public URL does not use a public domain name."}
    if not _live_enabled(settings):
        return {"status": "unverifiable", "detail": "Live network checks are disabled in this environment."}

    def run() -> dict[str, Any]:
        context = ssl.create_default_context()
        try:
            with socket.create_connection((host, 443), timeout=3) as raw:
                with context.wrap_socket(raw, server_hostname=host) as tls:
                    cert = tls.getpeercert() or {}
                    not_after_raw = cert.get("notAfter")
        except ssl.SSLCertVerificationError as exc:
            return {"status": "error", "detail": f"TLS certificate verification failed: {exc.reason or exc}."}
        except (OSError, ssl.SSLError) as exc:
            return {
                "status": "unverifiable",
                "detail": f"TLS check could not connect to {host}:443 ({type(exc).__name__}).",
            }
        if not not_after_raw:
            return {"status": "warning", "detail": "TLS handshake succeeded but the certificate expiry is unknown."}
        try:
            expires = datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        except ValueError:
            return {"status": "ok", "detail": f"TLS handshake with {host} succeeded; expiry {not_after_raw}."}
        days = (expires - datetime.now(timezone.utc)).days
        if days < 0:
            return {"status": "error", "detail": f"The certificate for {host} expired on {expires.date()}."}
        if days < 14:
            return {"status": "warning", "detail": f"The certificate for {host} expires in {days} days ({expires.date()})."}
        return {
            "status": "ok",
            "detail": f"TLS handshake with {host} succeeded. Certificate valid until {expires.date()} ({days} days).",
        }

    return _cached(f"tls:{host}", 60, run)


def public_https_probe(settings: Settings) -> dict[str, Any]:
    url = (settings.public_app_url or "").rstrip("/")
    host = _public_host(settings)
    if not url.lower().startswith("https://") or not _is_public_host(host):
        return {"status": "unverifiable", "detail": "HTTPS connectivity needs a public https:// URL."}
    if not _live_enabled(settings):
        return {"status": "unverifiable", "detail": "Live network checks are disabled in this environment."}

    def run() -> dict[str, Any]:
        target = f"{url}/api/v1/health"
        try:
            context = ssl.create_default_context()
            with urllib.request.urlopen(target, timeout=4, context=context) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8", errors="ignore") or "{}")
                if response.status == 200 and payload.get("status") == "ok":
                    return {"status": "ok", "detail": f"HTTPS GET {target} returned HTTP 200 with status ok."}
                return {"status": "warning", "detail": f"HTTPS GET {target} returned HTTP {response.status}."}
        except urllib.error.HTTPError as exc:
            return {"status": "error", "detail": f"HTTPS GET {target} returned HTTP {exc.code}."}
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "unverifiable",
                "detail": f"Could not reach {target} over HTTPS ({type(exc).__name__}).",
            }

    return _cached(f"https:{url}", 60, run)


def _check(
    *,
    key: str,
    name: str,
    category: str,
    status: ReadinessStatus,
    meaning: str,
    why: str,
    missing: str | None = None,
    how_to_fix: str | None = None,
    commands: list[str] | None = None,
    requires_ssh: bool = False,
    requires_manual: bool = False,
    requires_credentials: bool = False,
    auto_fixable: bool = False,
    details: str | None = None,
) -> ReadinessCheck:
    return ReadinessCheck(
        key=key,
        name=name,
        category=category,
        status=status,
        meaning=meaning,
        why_it_matters=why,
        missing=missing,
        how_to_fix=how_to_fix,
        commands=commands or [],
        requires_ssh=requires_ssh,
        requires_manual=requires_manual,
        requires_credentials=requires_credentials,
        auto_fixable=auto_fixable,
        details=details,
    )


def _storage_check(settings: Settings, db: Session) -> ReadinessCheck:
    root = Path(settings.artifact_root)
    try:
        root.mkdir(parents=True, exist_ok=True)
        writable = os.access(root, os.W_OK)
        usage = shutil.disk_usage(root)
    except OSError:
        return _check(
            key="storage",
            name="Artifact storage",
            category="storage",
            status="error",
            meaning="The artifact root must exist and be writable by the API and worker.",
            why="Uploads, checkpoints, models and exports are stored there.",
            missing=f"Cannot create or read {root}.",
            how_to_fix="Create the folder with ownership genesis:genesis or set GENESIS_ARTIFACT_ROOT.",
            commands=[
                "sudo install -d -o genesis -g genesis -m 0750 /var/lib/genesis/artifacts",
                "grep GENESIS_ARTIFACT_ROOT /etc/genesis/genesis.env",
            ],
            requires_ssh=True,
            requires_manual=True,
        )
    if not writable:
        return _check(
            key="storage",
            name="Artifact storage",
            category="storage",
            status="error",
            meaning="The artifact root exists but is not writable.",
            why="Without write access uploads and training checkpoints fail.",
            missing=f"{root} is not writable by the API process.",
            how_to_fix="Fix ownership or permissions for the genesis user.",
            commands=["sudo chown -R genesis:genesis /var/lib/genesis"],
            requires_ssh=True,
            requires_manual=True,
        )
    free_mb = usage.free // (1024 * 1024)
    if usage.free < 500 * 1024 * 1024:
        return _check(
            key="storage",
            name="Artifact storage",
            category="storage",
            status="warning",
            meaning="Disk space on the artifact volume is low (less than 500 MB free).",
            why="Large uploads, checkpoints and backups fail when the disk is full.",
            missing=f"Only {free_mb} MB free on {root}.",
            how_to_fix="Free disk space or attach a larger volume.",
            commands=["df -h /var/lib/genesis"],
            requires_ssh=True,
            requires_manual=True,
            details=f"{free_mb} MB free; artifact records: {int(db.scalar(select(func.count(Artifact.id))) or 0)}.",
        )
    artifacts = int(db.scalar(select(func.count(Artifact.id))) or 0)
    return _check(
        key="storage",
        name="Artifact storage",
        category="storage",
        status="ok",
        meaning="The artifact root is writable and has free space.",
        why="Uploads, checkpoints and exports depend on it.",
        details=f"{free_mb} MB free on {root}; {artifacts} artifact record(s) in the database.",
    )


def _file_integrity_check(settings: Settings, db: Session) -> ReadinessCheck:
    root = Path(settings.artifact_root)
    rows = list(
        db.execute(select(Artifact.storage_key, Artifact.sha256).order_by(Artifact.created_at.desc()).limit(500))
    )
    missing = 0
    size_mismatch = 0
    for storage_key, _sha in rows:
        candidate = (root / storage_key).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            missing += 1
            continue
        if not candidate.is_file():
            missing += 1
        else:
            try:
                if candidate.stat().st_size == 0 and _sha:
                    size_mismatch += 1
            except OSError:
                missing += 1
    if not rows:
        return _check(
            key="file_integrity",
            name="File integrity",
            category="integrity",
            status="ok",
            meaning="No stored artifacts exist yet, so there is nothing to verify.",
            why="Detects missing or corrupted files before users lose work.",
        )
    if missing or size_mismatch:
        return _check(
            key="file_integrity",
            name="File integrity",
            category="integrity",
            status="error",
            meaning="Some artifact metadata points to missing or unreadable files.",
            why="Missing files break dataset imports, checkpoints and model downloads.",
            missing=f"{missing} missing and {size_mismatch} empty file(s) out of {len(rows)} sampled.",
            how_to_fix="Restore the artifact volume from backup, then run the maintenance integrity check.",
            commands=["sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis"],
            requires_ssh=True,
            requires_manual=True,
        )
    return _check(
        key="file_integrity",
        name="File integrity",
        category="integrity",
        status="ok",
        meaning="Sampled artifact files exist on disk.",
        why="Detects missing or corrupted files before users lose work.",
        details=f"{len(rows)} newest artifact file(s) present on disk. Run a full checksum verification in Maintenance.",
    )


def _backup_entries(directory: Path) -> list[dict[str, Any]]:
    backups: list[dict[str, Any]] = []
    if not directory.is_dir():
        return backups
    try:
        for entry in sorted(directory.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True):
            if not entry.name.startswith("genesis-backup-"):
                continue
            if entry.is_dir():
                stat = entry.stat()
                backups.append(
                    {
                        "name": entry.name,
                        "size_bytes": sum(f.stat().st_size for f in entry.rglob("*") if f.is_file()),
                        "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                        "encrypted": False,
                    }
                )
            elif entry.is_file() and (entry.name.endswith(".tar.gz.enc") or entry.name.endswith(".tar.gz")):
                stat = entry.stat()
                checksum_path = entry.with_name(entry.name + ".sha256")
                backups.append(
                    {
                        "name": entry.name,
                        "size_bytes": stat.st_size,
                        "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                        "encrypted": entry.name.endswith(".enc"),
                        "checksum_file": checksum_path.is_file(),
                    }
                )
    except OSError:
        return []
    return backups[:20]


def _backup_check(settings: Settings) -> tuple[ReadinessCheck, list[dict[str, Any]]]:
    directory = Path(settings.backup_dir or BACKUP_DEFAULT_DIR)
    backups = _backup_entries(directory)
    if not backups:
        return (
            _check(
                key="backups",
                name="Backups",
                category="backups",
                status="warning",
                meaning="No Genesis backup was found in the backup directory.",
                why="Without a recent backup a database or disk failure loses all users and models.",
                missing=f"No genesis-backup-* folder in {directory}.",
                how_to_fix="Run the verified backup script and schedule it with cron or a systemd timer.",
                commands=[
                    f"sudo install -d -o genesis -g genesis -m 0700 {directory}",
                    "sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis",
                    "# Schedule daily at 03:15 with: sudo crontab -u genesis -e",
                    "# 15 3 * * * GENESIS_ENV_FILE=/etc/genesis/genesis.env /bin/bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis >> /var/log/genesis/backup.log 2>&1",
                ],
                requires_ssh=True,
                requires_manual=True,
            ),
            backups,
        )
    latest = backups[0]["modified_at"]
    age = utcnow() - latest
    if age > timedelta(hours=48):
        return (
            _check(
                key="backups",
                name="Backups",
                category="backups",
                status="warning",
                meaning="The newest backup is older than 48 hours.",
                why="Stale backups lose recent data if the database fails.",
                missing=f"Newest backup {backups[0]['name']} is {int(age.total_seconds() // 3600)} hours old.",
                how_to_fix="Run the backup script again and confirm the schedule is active.",
                commands=["sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis"],
                requires_ssh=True,
                requires_manual=True,
            ),
            backups,
        )
    newest = backups[0]
    age_hours = int(age.total_seconds() // 3600)
    if not newest.get("encrypted"):
        return (
            _check(
                key="backups",
                name="Backups",
                category="backups",
                status="warning",
                meaning="A recent backup exists, but it is not encrypted.",
                why="Unencrypted backups expose the database and artifacts if the backup storage is copied or leaked.",
                missing=(
                    f"Newest backup {newest['name']} is unencrypted. "
                    + (
                        "GENESIS_BACKUP_ENCRYPTION_KEY is not set."
                        if not settings.backup_encryption_key
                        else "Set GENESIS_BACKUP_ENCRYPTION_KEY and create a new backup; existing backups are kept."
                    )
                ),
                how_to_fix="Set a long random GENESIS_BACKUP_ENCRYPTION_KEY in /etc/genesis/genesis.env, then run the backup script.",
                commands=[
                    "sudo sed -i 's/^GENESIS_BACKUP_ENCRYPTION_KEY=.*/GENESIS_BACKUP_ENCRYPTION_KEY=<long-random-passphrase>/' /etc/genesis/genesis.env",
                    "sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis",
                ],
                requires_ssh=True,
                requires_manual=True,
                requires_credentials=True,
                details=f"Newest: {newest['name']} ({age_hours} h ago). Existing unencrypted backups were not deleted.",
            ),
            backups,
        )
    if not newest.get("checksum_file", True):
        return (
            _check(
                key="backups",
                name="Backups",
                category="backups",
                status="warning",
                meaning="The newest encrypted backup is missing its SHA-256 checksum file.",
                why="The checksum proves the archive was not modified after creation.",
                missing=f"Missing {newest['name']}.sha256.",
                how_to_fix="Re-run the backup script; it writes and verifies the SHA-256 file.",
                commands=["sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis"],
                requires_ssh=True,
                requires_manual=True,
            ),
            backups,
        )
    return (
        _check(
            key="backups",
            name="Backups",
            category="backups",
            status="ok",
            meaning="A recent encrypted backup archive with SHA-256 checksum exists.",
            why="Allows recovery after data loss without exposing data at rest.",
            details=(
                f"Newest: {newest['name']} ({age_hours} h ago, encrypted=yes, checksum=yes). "
                f"Retention keeps the newest {settings.backup_retention_count} backup(s). "
                "Run `python -m app.ops.backup verify <path>` and test a restore periodically."
            ),
        ),
        backups,
    )


def _permissions_check(settings: Settings) -> ReadinessCheck:
    problems: list[str] = []
    details: list[str] = []
    env_path = Path(ENV_FILE)
    if env_path.is_file():
        try:
            mode = env_path.stat().st_mode & 0o777
            if mode & 0o007:
                problems.append(f"{ENV_FILE} is world-accessible ({oct(mode)}).")
            else:
                details.append(f"{ENV_FILE} mode {oct(mode)}.")
        except OSError:
            pass
    key_path = Path(settings.admin_key_file)
    if key_path.is_file():
        try:
            mode = key_path.stat().st_mode & 0o777
            if mode & 0o077:
                problems.append(f"Admin key file {key_path} is accessible to group/others ({oct(mode)}).")
            else:
                details.append(f"Admin key file mode {oct(mode)}.")
        except OSError:
            pass
    root = Path(settings.artifact_root)
    if root.exists():
        try:
            mode = root.stat().st_mode & 0o777
            if mode & 0o002:
                problems.append(f"Artifact root {root} is world-writable ({oct(mode)}).")
        except OSError:
            pass
    if problems:
        return _check(
            key="permissions",
            name="File permissions",
            category="permissions",
            status="error",
            meaning="Sensitive files have permissions that are too open.",
            why="Secrets, the admin key and user artifacts must only be readable by the service user.",
            missing=" ".join(problems),
            how_to_fix="Restrict permissions to the genesis user.",
            commands=[
                "sudo chown root:genesis /etc/genesis/genesis.env",
                "sudo chmod 0640 /etc/genesis/genesis.env",
                "sudo chmod 0600 /var/lib/genesis/admin.key",
                "sudo chmod 0750 /var/lib/genesis/artifacts",
            ],
            requires_ssh=True,
            requires_manual=True,
        )
    return _check(
        key="permissions",
        name="File permissions",
        category="permissions",
        status="ok" if details else "unverifiable",
        meaning="Checked sensitive file permissions that are visible from this process.",
        why="Prevents other local users from reading secrets and artifacts.",
        details=" ".join(details) if details else "Production files (/etc/genesis, /var/lib/genesis) were not visible from this environment.",
    )


def build_readiness(db: Session, settings: Settings | None = None) -> ReadinessResponse:
    settings = settings or get_settings()
    checks: list[ReadinessCheck] = []
    public_url = (settings.public_app_url or "").rstrip("/")
    scheme = public_url.split("://", 1)[0].lower() if "://" in public_url else ""
    host = _public_host(settings)
    https_url = scheme == "https"
    production = settings.environment == "production"

    # 1. Domain
    if https_url and _is_public_host(host):
        checks.append(
            _check(
                key="domain",
                name="Public domain",
                category="domain",
                status="ok",
                meaning="GENESIS_PUBLIC_APP_URL uses a public domain with HTTPS.",
                why="Links in emails, OAuth callbacks, workers and the admin console depend on this URL.",
                details=f"Public URL: {public_url}",
            )
        )
    else:
        checks.append(
            _check(
                key="domain",
                name="Public domain",
                category="domain",
                status="error" if production else "warning",
                meaning="GENESIS_PUBLIC_APP_URL is not a public HTTPS domain.",
                why="HTTP or localhost URLs break secure cookies, OAuth callbacks and remote workers.",
                missing=f"Current GENESIS_PUBLIC_APP_URL={public_url or '(empty)'}",
                how_to_fix="Set GENESIS_PUBLIC_APP_URL to your HTTPS domain in /etc/genesis/genesis.env and restart.",
                commands=[
                    "sudo nano /etc/genesis/genesis.env",
                    "sudo systemctl restart genesis-api genesis-worker",
                    "curl -sI https://genesis-gcg.duckdns.org | head",
                ],
                requires_ssh=True,
                requires_manual=True,
                auto_fixable=False,
            )
        )

    # 2. HTTPS transport
    if https_url and not settings.allow_insecure_http:
        checks.append(
            _check(
                key="https",
                name="HTTPS transport",
                category="transport",
                status="ok",
                meaning="Genesis uses HTTPS and does not allow plain HTTP.",
                why="Passwords, cookies, admin TOTP codes and API tokens must be encrypted in transit.",
                details="GENESIS_ALLOW_INSECURE_HTTP=false and GENESIS_PUBLIC_APP_URL starts with https://.",
            )
        )
    else:
        checks.append(
            _check(
                key="https",
                name="HTTPS transport",
                category="transport",
                status="error",
                meaning="HTTPS is not enforced by configuration.",
                why="Plain HTTP exposes credentials, sessions and admin TOTP codes.",
                missing="Public URL must start with https:// and GENESIS_ALLOW_INSECURE_HTTP=false.",
                how_to_fix="Configure Caddy with the domain, then set the HTTPS environment variables and restart.",
                commands=[
                    "sudo caddy validate --config /etc/caddy/Caddyfile",
                    "sudo systemctl reload caddy",
                    "curl -sI https://genesis-gcg.duckdns.org | head -1",
                ],
                requires_ssh=True,
                requires_manual=True,
            )
        )

    # 3. TLS certificate
    tls = tls_probe(settings)
    checks.append(
        _check(
            key="tls_certificate",
            name="TLS certificate",
            category="transport",
            status=tls["status"],
            meaning="A real TLS handshake against port 443 of the public domain must succeed with a valid certificate.",
            why="Browsers, workers and the API client reject expired or invalid certificates.",
            missing=tls["detail"] if tls["status"] != "ok" else None,
            how_to_fix="Check that Caddy is running and serving the domain; Caddy renews certificates automatically.",
            commands=[
                "sudo systemctl status caddy --no-pager",
                "curl -sI https://genesis-gcg.duckdns.org | head -1",
                "echo | openssl s_client -servername genesis-gcg.duckdns.org -connect genesis-gcg.duckdns.org:443 2>/dev/null | openssl x509 -noout -dates",
            ],
            requires_ssh=tls["status"] != "ok",
            requires_manual=tls["status"] != "ok",
            details=tls["detail"],
        )
    )

    # 4. Cookies
    if settings.cookie_secure and not settings.allow_insecure_http:
        checks.append(
            _check(
                key="secure_cookies",
                name="Secure session cookies",
                category="security",
                status="ok",
                meaning="Session and admin cookies use Secure, HttpOnly and SameSite flags.",
                why="Prevents cookie theft over HTTP and JavaScript access to sessions.",
                details="GENESIS_COOKIE_SECURE=true; HttpOnly and SameSite=Lax (user) / Strict (admin) are always set.",
            )
        )
    else:
        checks.append(
            _check(
                key="secure_cookies",
                name="Secure session cookies",
                category="security",
                status="error",
                meaning="Cookies are not marked Secure.",
                why="Without Secure, browsers can send the session over plain HTTP.",
                missing="GENESIS_COOKIE_SECURE is false or GENESIS_ALLOW_INSECURE_HTTP is true.",
                how_to_fix="Set GENESIS_COOKIE_SECURE=true and GENESIS_ALLOW_INSECURE_HTTP=false after HTTPS works.",
                commands=[
                    "sudo sed -i 's/^GENESIS_COOKIE_SECURE=.*/GENESIS_COOKIE_SECURE=true/' /etc/genesis/genesis.env",
                    "sudo systemctl restart genesis-api genesis-worker",
                ],
                requires_ssh=True,
                requires_manual=True,
            )
        )

    # 5. CORS
    origins = settings.allowed_origins_list
    if not origins:
        cors_status: ReadinessStatus = "error"
        cors_missing = "GENESIS_ALLOWED_ORIGINS is empty."
    elif "*" in origins:
        cors_status = "error"
        cors_missing = "Wildcard origin is not allowed."
    elif public_url and public_url not in origins:
        cors_status = "error"
        cors_missing = f"{public_url} is missing from GENESIS_ALLOWED_ORIGINS."
    elif https_url and any(origin.startswith("http://") for origin in origins):
        cors_status = "warning"
        cors_missing = "GENESIS_ALLOWED_ORIGINS still contains http:// origins."
    else:
        cors_status = "ok"
        cors_missing = None
    checks.append(
        _check(
            key="cors",
            name="CORS and allowed origins",
            category="security",
            status=cors_status,
            meaning="State-changing requests and WebSockets only accept the configured HTTPS origin.",
            why="Blocks cross-site request forgery from other domains.",
            missing=cors_missing,
            how_to_fix="Set GENESIS_ALLOWED_ORIGINS to the public HTTPS origin.",
            commands=[
                "grep GENESIS_ALLOWED_ORIGINS /etc/genesis/genesis.env",
                "sudo sed -i 's|^GENESIS_ALLOWED_ORIGINS=.*|GENESIS_ALLOWED_ORIGINS=https://genesis-gcg.duckdns.org|' /etc/genesis/genesis.env",
                "sudo systemctl restart genesis-api",
            ],
            requires_ssh=True,
            requires_manual=True,
            details=f"Origins: {', '.join(origins) or '(none)'}",
        )
    )

    # 6. Allowed hosts
    hosts = settings.allowed_hosts_list
    if not hosts:
        host_status: ReadinessStatus = "error"
        host_missing = "GENESIS_ALLOWED_HOSTS is empty."
    elif host and host not in hosts:
        host_status = "error"
        host_missing = f"Public host {host} is not in GENESIS_ALLOWED_HOSTS."
    else:
        host_status = "ok"
        host_missing = None
    checks.append(
        _check(
            key="allowed_hosts",
            name="Allowed hosts",
            category="security",
            status=host_status,
            meaning="The TrustedHost middleware only answers for configured host names.",
            why="Reduces host header attacks and misconfigured proxies.",
            missing=host_missing,
            how_to_fix="Add the public domain to GENESIS_ALLOWED_HOSTS and restart the API.",
            commands=[
                "grep GENESIS_ALLOWED_HOSTS /etc/genesis/genesis.env",
                "sudo sed -i 's|^GENESIS_ALLOWED_HOSTS=.*|GENESIS_ALLOWED_HOSTS=genesis-gcg.duckdns.org,127.0.0.1,localhost|' /etc/genesis/genesis.env",
                "sudo systemctl restart genesis-api",
            ],
            requires_ssh=True,
            requires_manual=True,
        )
    )

    # 7. PostgreSQL
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.rollback()
        db_ok = False
    if not db_ok:
        checks.append(
            _check(
                key="database",
                name="PostgreSQL",
                category="database",
                status="error",
                meaning="The database is not reachable.",
                why="Users, models, jobs and audit events live in the database.",
                missing="SELECT 1 failed.",
                how_to_fix="Check PostgreSQL and GENESIS_DATABASE_URL.",
                commands=["sudo systemctl status postgresql --no-pager", "journalctl -u genesis-api -n 50 --no-pager"],
                requires_ssh=True,
                requires_manual=True,
            )
        )
    elif dialect == "postgresql":
        checks.append(
            _check(
                key="database",
                name="PostgreSQL",
                category="database",
                status="ok",
                meaning="Genesis is connected to PostgreSQL and answers queries.",
                why="PostgreSQL is the supported production database.",
                details=f"Database dialect: {dialect}.",
            )
        )
    else:
        checks.append(
            _check(
                key="database",
                name="PostgreSQL",
                category="database",
                status="error" if production else "warning",
                meaning="Genesis is using SQLite instead of PostgreSQL.",
                why="Production requires PostgreSQL for workers, concurrency and backups.",
                missing=f"Database dialect is {dialect}.",
                how_to_fix="Set GENESIS_DATABASE_URL to the PostgreSQL URL and restart.",
                commands=["grep GENESIS_DATABASE_URL /etc/genesis/genesis.env", "sudo systemctl restart genesis-api genesis-worker"],
                requires_ssh=True,
                requires_manual=True,
            )
        )

    # 8. Migrations
    migration_status, migration_detail, current_revision = migrations_state(db)
    checks.append(
        _check(
            key="migrations",
            name="Database migrations",
            category="database",
            status=migration_status,
            meaning="The database schema revision must match the Alembic head shipped in the code.",
            why="Missing migrations cause runtime SQL errors after an update.",
            missing=migration_detail if migration_status != "ok" else None,
            how_to_fix="Run Alembic from the backend folder as the genesis user.",
            commands=[
                "sudo -u genesis /opt/genesis/backend/.venv/bin/python -m alembic upgrade head",
                "sudo systemctl restart genesis-api genesis-worker",
            ],
            requires_ssh=migration_status != "ok",
            requires_manual=migration_status != "ok",
            details=f"Current: {current_revision or 'unknown'} · Head: {', '.join(alembic_heads()) or 'unknown'}",
        )
    )

    # 9. API health
    checks.append(
        _check(
            key="api",
            name="API service",
            category="services",
            status="ok",
            meaning="The FastAPI process is running and answering this admin request.",
            why="The API serves the web UI, accounts, files and worker coordination.",
            details=f"GCG Genesis API {__version__}.",
        )
    )

    # 10. systemd services
    for unit in ("genesis-api", "genesis-worker"):
        state, detail = systemd_state(unit, settings)
        checks.append(
            _check(
                key=f"service_{unit.replace('-', '_')}",
                name=f"Service {unit}",
                category="services",
                status=state,  # type: ignore[arg-type]
                meaning=f"systemd unit {unit} must be active on the server.",
                why="genesis-api serves requests and genesis-worker executes durable jobs.",
                missing=detail if state != "ok" else None,
                how_to_fix=f"Start and inspect the unit: systemctl restart {unit}.",
                commands=[f"sudo systemctl status {unit} --no-pager", f"sudo systemctl restart {unit}"],
                requires_ssh=state != "ok",
                requires_manual=state != "ok",
                details=detail,
            )
        )

    # 11. Workers
    now_workers = utcnow()
    workers_total = int(db.scalar(select(func.count(Worker.id))) or 0)
    workers_online = int(
        db.scalar(
            select(func.count(Worker.id)).where(
                Worker.status == "online",
                Worker.heartbeat_expires_at.is_not(None),
                Worker.heartbeat_expires_at > now_workers,
            )
        )
        or 0
    )
    workers_stale = int(
        db.scalar(select(func.count(Worker.id)).where(Worker.status == "online")) or 0
    ) - workers_online
    worker_unit_state, worker_unit_detail = systemd_state("genesis-worker", settings)
    if settings.training_inline_execution:
        workers_status: ReadinessStatus = "ok" if workers_online > 0 else "warning"
        workers_missing = None if workers_online > 0 else "No worker has a fresh heartbeat; jobs run inline in the API process."
    else:
        workers_status = "ok" if workers_online > 0 else "warning"
        workers_missing = None if workers_online > 0 else "GENESIS_TRAINING_INLINE_EXECUTION=false but no worker has a fresh heartbeat."
    checks.append(
        _check(
            key="workers",
            name="Workers",
            category="compute",
            status=workers_status,
            meaning="Compute workers execute training, pipeline and evaluation jobs.",
            why="Durable execution and GPU access need at least one online worker.",
            missing=workers_missing,
            how_to_fix="Start genesis-worker or register a remote worker using the HTTPS API URL and an enrollment token.",
            commands=[
                "sudo systemctl status genesis-worker --no-pager",
                "sudo journalctl -u genesis-worker -n 50 --no-pager",
            ],
            requires_ssh=workers_status != "ok",
            requires_manual=workers_status != "ok",
            details=(
                f"{workers_online} online with fresh heartbeat of {workers_total} registered "
                f"({workers_stale} stale); inline execution={settings.training_inline_execution}; "
                f"genesis-worker unit: {worker_unit_state} ({worker_unit_detail})."
            ),
        )
    )

    # 12. Agents
    connected_envs = int(
        db.scalar(select(func.count(ComputeEnvironment.id)).where(ComputeEnvironment.status == "connected")) or 0
    )
    agent_status, agent_detail = agent_distribution_state(settings)
    try:
        manifest = load_release()
    except Exception:  # noqa: BLE001
        manifest = None
    if agent_status == "ok":
        checks.append(
            _check(
                key="agents",
                name="Compute agents",
                category="compute",
                status="ok",
                meaning="Every artifact listed in the agent release manifest exists on this server and its SHA-256 is computed for download.",
                why="Users install the desktop agent to connect remote GPUs; incomplete packages fail at install time.",
                details=f"{agent_detail} Connected compute environments: {connected_envs}.",
            )
        )
    else:
        checks.append(
            _check(
                key="agents",
                name="Compute agents",
                category="compute",
                status="warning" if agent_status == "warning" else "not_configured",
                meaning="The agent release manifest exists but the verified download packages are incomplete.",
                why="Without verified packages users cannot install the Compute Agent or connect remote GPUs.",
                missing=agent_detail,
                how_to_fix="Publish the release artifacts on the server and verify them against agent/release.json.",
                commands=[
                    "ls -la /opt/genesis/agent/dist",
                    "grep GENESIS_AGENT_DIST_DIR /etc/genesis/genesis.env",
                    "sudo bash /opt/genesis/deploy/scripts/publish-agent-dist.sh",
                ],
                requires_ssh=True,
                requires_manual=True,
                details=(
                    f"Release: {manifest.get('tag') if isinstance(manifest, dict) else 'unknown'} · "
                    f"Connected compute environments: {connected_envs}."
                ),
            )
        )

    # 13. SMTP
    smtp_configured = settings.email_delivery == "smtp" and bool(settings.smtp_host)
    smtp_verified_at = None
    if smtp_configured:
        try:
            smtp_verified_at = db.scalar(
                select(func.max(AdminSecurityEvent.created_at)).where(
                    AdminSecurityEvent.kind == "admin.test_email",
                )
            )
            latest_test = db.scalar(
                select(AdminSecurityEvent)
                .where(AdminSecurityEvent.kind == "admin.test_email")
                .order_by(AdminSecurityEvent.created_at.desc())
                .limit(1)
            )
            if latest_test is not None and (latest_test.details or {}).get("success") is False:
                smtp_verified_at = None
        except SQLAlchemyError:
            db.rollback()
            smtp_verified_at = None
    if smtp_configured and smtp_verified_at is not None:
        checks.append(
            _check(
                key="smtp",
                name="SMTP email",
                category="integrations",
                status="ok",
                meaning="SMTP is configured and the last real test email was accepted by the server.",
                why="Password recovery and verification emails depend on SMTP delivery.",
                details=(
                    f"Host {settings.smtp_host}:{settings.smtp_port}, STARTTLS={settings.smtp_starttls}. "
                    f"Last successful test email accepted on {smtp_verified_at.isoformat() if smtp_verified_at else 'unknown'}."
                ),
            )
        )
    elif smtp_configured:
        checks.append(
            _check(
                key="smtp",
                name="SMTP email",
                category="integrations",
                status="warning",
                meaning="SMTP is configured but delivery has not been verified with a successful test email.",
                why="A wrong password, port or TLS setting silently blocks password recovery.",
                missing="No successful test email recorded yet (or the last test failed).",
                how_to_fix="Open System > Probar envío SMTP and send a real test email, or run the smtp-check command.",
                commands=[
                    "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env smtp-check",
                ],
                requires_manual=True,
                details=f"Host {settings.smtp_host}:{settings.smtp_port}. Day-to-day recovery works only after a real email arrives.",
            )
        )
    else:
        checks.append(
            _check(
                key="smtp",
                name="SMTP email",
                category="integrations",
                status="not_configured",
                meaning="Email delivery is disabled or missing an SMTP host.",
                why="Password recovery and email verification do not work without SMTP.",
                missing=f"GENESIS_EMAIL_DELIVERY={settings.email_delivery}.",
                how_to_fix="Follow the SMTP guide, add the variables, restart, then send a test email from System.",
                commands=[
                    "sudo nano /etc/genesis/genesis.env",
                    "sudo systemctl restart genesis-api genesis-worker",
                ],
                requires_ssh=True,
                requires_manual=True,
                requires_credentials=True,
            )
        )

    # 14. Google OAuth / Drive
    oauth_missing: list[str] = []
    if not settings.google_oauth_client_id:
        oauth_missing.append("GENESIS_GOOGLE_OAUTH_CLIENT_ID")
    if not settings.google_oauth_client_secret:
        oauth_missing.append("GENESIS_GOOGLE_OAUTH_CLIENT_SECRET")
    if not settings.integration_encryption_key:
        oauth_missing.append("GENESIS_INTEGRATION_ENCRYPTION_KEY")
    expected_redirect = f"{public_url}{settings.api_prefix}/integrations/google-drive/callback"
    if settings.google_drive_redirect_uri and settings.google_drive_redirect_uri.rstrip("/") != expected_redirect:
        oauth_missing.append(f"GENESIS_GOOGLE_DRIVE_REDIRECT_URI must equal {expected_redirect}")
    if not oauth_missing:
        connections = int(db.scalar(select(func.count(GoogleDriveConnection.id))) or 0)
        https_callback = expected_redirect.lower().startswith("https://")
        if connections > 0 and https_callback:
            checks.append(
                _check(
                    key="google_oauth",
                    name="Google OAuth / Drive",
                    category="integrations",
                    status="ok",
                    meaning="Google OAuth is configured, the callback uses HTTPS and at least one Drive account is connected.",
                    why="Google Drive import needs OAuth credentials, a secure callback and encrypted stored tokens.",
                    details=f"Callback URL: {expected_redirect}. Connected Drive accounts: {connections}.",
                )
            )
        else:
            checks.append(
                _check(
                    key="google_oauth",
                    name="Google OAuth / Drive",
                    category="integrations",
                    status="warning",
                    meaning="Google OAuth credentials are configured but no Drive account has completed the OAuth flow yet.",
                    why="Configuration alone does not prove the callback, consent screen and scopes work.",
                    missing=(
                        "Callback URL is not HTTPS."
                        if not https_callback
                        else "No Google Drive account is connected yet."
                    ),
                    how_to_fix="Follow the Google Drive guide, register the exact callback URL in Google Cloud Console and connect one account from Google Drive.",
                    commands=[
                        "sudo grep -E 'GENESIS_GOOGLE_|GENESIS_INTEGRATION_ENCRYPTION_KEY' /etc/genesis/genesis.env",
                    ],
                    requires_manual=True,
                    requires_credentials=True,
                    details=f"Callback URL: {expected_redirect}. Connected Drive accounts: {connections}.",
                )
            )
    else:
        checks.append(
            _check(
                key="google_oauth",
                name="Google OAuth / Drive",
                category="integrations",
                status="not_configured",
                meaning="Google Drive integration is not configured.",
                why="Users cannot import datasets from Google Drive without OAuth credentials.",
                missing="Missing: " + ", ".join(oauth_missing),
                how_to_fix="Follow the Google Drive guide and add the variables to /etc/genesis/genesis.env.",
                commands=[
                    "sudo nano /etc/genesis/genesis.env",
                    "sudo systemctl restart genesis-api genesis-worker",
                ],
                requires_ssh=True,
                requires_manual=True,
                requires_credentials=True,
            )
        )

    # 15. Backups
    backup_check, backups = _backup_check(settings)
    checks.append(backup_check)

    # 16. Storage
    checks.append(_storage_check(settings, db))

    # 17. Permissions
    checks.append(_permissions_check(settings))

    # 18. Environment variables
    env_problems: list[str] = []
    if not https_url:
        env_problems.append("GENESIS_PUBLIC_APP_URL must be https://")
    if not settings.cookie_secure:
        env_problems.append("GENESIS_COOKIE_SECURE=true")
    if settings.allow_insecure_http:
        env_problems.append("GENESIS_ALLOW_INSECURE_HTTP=false")
    if settings.expose_docs:
        env_problems.append("GENESIS_EXPOSE_DOCS=false")
    if not production:
        env_problems.append(f"GENESIS_ENVIRONMENT=production (current: {settings.environment})")
    if dialect != "postgresql":
        env_problems.append("GENESIS_DATABASE_URL=postgresql+psycopg://...")
    checks.append(
        _check(
            key="environment",
            name="Production environment variables",
            category="config",
            status="ok" if not env_problems else ("error" if production else "warning"),
            meaning="Security-critical environment variables must have production values.",
            why="These values control cookies, HTTPS enforcement, docs exposure and the database.",
            missing=", ".join(env_problems) if env_problems else None,
            how_to_fix="Update /etc/genesis/genesis.env and restart both services.",
            commands=[
                "sudo grep -E 'GENESIS_(PUBLIC_APP_URL|ALLOWED_ORIGINS|ALLOWED_HOSTS|ALLOW_INSECURE_HTTP|COOKIE_SECURE|EXPOSE_DOCS|ENVIRONMENT)' /etc/genesis/genesis.env",
                "sudo systemctl restart genesis-api genesis-worker",
            ],
            requires_ssh=True,
            requires_manual=True,
        )
    )

    # 19. Admin console
    admin_account = db.scalar(select(AdminAccount).limit(1))
    admin_sessions_active = 0
    if admin_account is not None:
        from app.models.admin_console import AdminSession

        admin_sessions_active = int(
            db.scalar(
                select(func.count(AdminSession.id)).where(
                    AdminSession.revoked_at.is_(None), AdminSession.expires_at > utcnow()
                )
            )
            or 0
        )
        checks.append(
            _check(
                key="admin_console",
                name="Owner admin console",
                category="security",
                status="ok",
                meaning="The private admin account exists with password hash, encrypted TOTP secret and recovery codes.",
                why="The owner needs an independent, TOTP-protected way to operate Genesis.",
                details=f"Active admin sessions: {admin_sessions_active}. Idle timeout: {settings.admin_session_idle_minutes} min.",
            )
        )
    else:
        checks.append(
            _check(
                key="admin_console",
                name="Owner admin console",
                category="security",
                status="manual",
                meaning="The private admin account has not been initialized yet.",
                why="Without initialization /admin cannot be used.",
                missing="No row in admin_accounts.",
                how_to_fix="Run the interactive initialization command on the server as the genesis user.",
                commands=[
                    "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init",
                ],
                requires_ssh=True,
                requires_manual=True,
            )
        )

    # 20. Session security
    session_problems: list[str] = []
    if not settings.cookie_secure:
        session_problems.append("cookies not Secure")
    if settings.allow_insecure_http or not https_url:
        session_problems.append("HTTPS not enforced")
    checks.append(
        _check(
            key="session_security",
            name="Session security",
            category="security",
            status="ok" if not session_problems else "error",
            meaning="User sessions use HttpOnly/SameSite cookies and CSRF tokens; admin sessions add TOTP and idle expiry.",
            why="Session theft or CSRF would give access to user workspaces or the admin console.",
            missing=", ".join(session_problems) if session_problems else None,
            how_to_fix="Enable secure cookies and HTTPS.",
            commands=["sudo systemctl restart genesis-api"],
            requires_ssh=bool(session_problems),
            requires_manual=bool(session_problems),
            details=f"User session TTL {settings.session_ttl_hours} h; admin idle timeout {settings.admin_session_idle_minutes} min; admin max session {settings.admin_session_ttl_hours} h.",
        )
    )

    # 21. Rate limiting
    redis_ok, redis_detail = redis_status()
    checks.append(
        _check(
            key="rate_limiting",
            name="Rate limiting",
            category="security",
            status="ok" if redis_ok else "warning",
            meaning=(
                "Login, registration, password recovery, admin login, worker enrollment/pairing, "
                "API requests and uploads share Redis-backed rate limits across processes."
                if redis_ok
                else "Rate limits exist, but they are kept in process memory."
            ),
            why="In-memory limits reset on restart and are not shared between multiple API processes or servers.",
            missing=None if redis_ok else redis_detail + " Set GENESIS_REDIS_URL=redis://127.0.0.1:6379/0 and restart.",
            how_to_fix="Install Redis locally, set GENESIS_REDIS_URL in /etc/genesis/genesis.env and restart both services.",
            commands=[
                "sudo apt-get install -y redis-server",
                "sudo systemctl enable --now redis-server",
                "redis-cli ping",
                "sudo sed -i 's|^GENESIS_REDIS_URL=.*|GENESIS_REDIS_URL=redis://127.0.0.1:6379/0|' /etc/genesis/genesis.env",
                "sudo systemctl restart genesis-api genesis-worker",
            ],
            requires_ssh=not redis_ok,
            requires_manual=not redis_ok,
            details=redis_detail
            + " Admin console adds persistent account lockout in the database after repeated failures.",
        )
    )

    # 22. File integrity
    checks.append(_file_integrity_check(settings, db))

    # 23. Production configuration
    prod_problems: list[str] = []
    if not production:
        prod_problems.append(f"environment is '{settings.environment}'")
    if settings.expose_docs:
        prod_problems.append("API docs are exposed")
    if not settings.admin_session_idle_minutes:
        prod_problems.append("admin idle timeout not set")
    checks.append(
        _check(
            key="production_config",
            name="Production configuration",
            category="config",
            status="ok" if not prod_problems else "warning",
            meaning="Genesis runs in production mode with API docs hidden and an idle timeout on admin sessions.",
            why="Development defaults expose diagnostics and skip production guardrails.",
            missing=", ".join(prod_problems) if prod_problems else None,
            how_to_fix="Set GENESIS_ENVIRONMENT=production and GENESIS_EXPOSE_DOCS=false, then restart.",
            commands=["sudo sed -i 's/^GENESIS_EXPOSE_DOCS=.*/GENESIS_EXPOSE_DOCS=false/' /etc/genesis/genesis.env", "sudo systemctl restart genesis-api genesis-worker"],
            requires_ssh=bool(prod_problems),
            requires_manual=bool(prod_problems),
        )
    )

    counts = {status: sum(1 for c in checks if c.status == status) for status in ("ok", "warning", "error", "not_configured", "manual", "unverifiable")}
    if counts["error"]:
        overall: ReadinessStatus = "error"
    elif counts["warning"] or counts["not_configured"] or counts["manual"]:
        overall = "warning"
    else:
        overall = "ok"
    summary = ReadinessSummary(overall=overall, **counts)

    guides = _build_guides(db, settings, public_url, expected_redirect, backup_check.status)

    return ReadinessResponse(
        generated_at=utcnow(),
        version=__version__,
        overall=overall,
        summary=summary,
        checks=checks,
        guides=guides,
    )


def _build_guides(
    db: Session,
    settings: Settings,
    public_url: str,
    redirect_uri: str,
    backup_status: ReadinessStatus,
) -> list[SetupGuide]:
    base = public_url or "https://genesis-gcg.duckdns.org"
    try:
        admin_initialized = db.scalar(select(AdminAccount.id).limit(1)) is not None
    except SQLAlchemyError:
        db.rollback()
        admin_initialized = False

    return [
        SetupGuide(
            key="admin_console",
            title="Owner admin console",
            summary="Create the private /admin account with a strong password, TOTP and one-time recovery codes.",
            status="ok" if admin_initialized else "manual",
            steps=[
                SetupStep(
                    title="Run the initialization command on the server",
                    detail="The command asks for the admin password twice (hidden input), generates a TOTP secret and prints 10 recovery codes once.",
                    technical="The password is stored only as an Argon2id hash. The TOTP secret is encrypted with the Fernet key file (0600). Initialization refuses to run twice.",
                    commands=[
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init",
                    ],
                ),
                SetupStep(
                    title="Add the TOTP secret to your authenticator app",
                    detail="Open your authenticator app (Google Authenticator, Aegis, 1Password…) and add the secret or otpauth:// URI printed by the command.",
                    technical="TOTP is RFC 6238: SHA-1, 30 seconds, 6 digits. One step of clock skew is accepted. Replays of a used code are rejected.",
                ),
                SetupStep(
                    title="Store the recovery codes offline",
                    detail="Save the 10 codes in a password manager or printed paper. Each code works once and is shown only during init or recovery.",
                ),
                SetupStep(
                    title="Open the console",
                    detail=f"Open {base}/admin over HTTPS and sign in with the admin password plus a 6-digit TOTP code (or one recovery code).",
                    commands=[f"curl -sI {base}/admin | head -1"],
                ),
            ],
            requires_ssh=True,
            verify="GET /api/v1/admin/console/auth/state returns initialized=true and login succeeds with TOTP.",
        ),
        SetupGuide(
            key="https_caddy",
            title="HTTPS with Caddy",
            summary="Genesis runs behind Caddy on 127.0.0.1:8090 and is reached only through HTTPS.",
            status="ok" if str(base).startswith("https://") else "warning",
            steps=[
                SetupStep(
                    title="Confirm DNS points to the server",
                    detail="The domain must resolve to the server public IP before Caddy can request a certificate.",
                    commands=["dig +short genesis-gcg.duckdns.org"],
                ),
                SetupStep(
                    title="Caddy serves the domain and proxies to port 8090",
                    detail="The site block must reverse_proxy 127.0.0.1:8090. Caddy handles certificates and HTTP-to-HTTPS redirects automatically.",
                    technical="Do not install Nginx. Genesis does not use Nginx.",
                    commands=[
                        "cat /etc/caddy/Caddyfile",
                        "sudo caddy validate --config /etc/caddy/Caddyfile",
                        "sudo systemctl reload caddy",
                    ],
                ),
                SetupStep(
                    title="Set the HTTPS environment variables",
                    detail="These values make cookies Secure, restrict origins/hosts and hide API docs.",
                    technical=f"GENESIS_PUBLIC_APP_URL={base}; GENESIS_ALLOWED_ORIGINS={base}; GENESIS_ALLOWED_HOSTS=genesis-gcg.duckdns.org,127.0.0.1,localhost; GENESIS_ALLOW_INSECURE_HTTP=false; GENESIS_COOKIE_SECURE=true; GENESIS_EXPOSE_DOCS=false",
                    commands=[
                        "sudo grep -E 'GENESIS_(PUBLIC_APP_URL|ALLOWED_ORIGINS|ALLOWED_HOSTS|ALLOW_INSECURE_HTTP|COOKIE_SECURE|EXPOSE_DOCS)' /etc/genesis/genesis.env",
                        "sudo systemctl restart genesis-api genesis-worker",
                    ],
                ),
                SetupStep(
                    title="Verify HTTPS and security headers",
                    detail="Expect HTTP/2 200, Strict-Transport-Security, CSP, X-Frame-Options and Via: 1.1 Caddy.",
                    commands=[
                        f"curl -sI {base} | head -20",
                        f"curl -s {base}/api/v1/health",
                        f"curl -sI {base}/api/v1/docs | head -1",
                    ],
                ),
            ],
            env_vars=[
                "GENESIS_PUBLIC_APP_URL",
                "GENESIS_ALLOWED_ORIGINS",
                "GENESIS_ALLOWED_HOSTS",
                "GENESIS_ALLOW_INSECURE_HTTP",
                "GENESIS_COOKIE_SECURE",
                "GENESIS_EXPOSE_DOCS",
            ],
            requires_ssh=True,
            verify="The TLS certificate check and HTTPS transport check both return ok.",
        ),
        SetupGuide(
            key="google_drive",
            title="Google Drive",
            summary="Connect Google Drive so users can browse and import files from their own Drive with read-only access.",
            status="ok" if settings.google_oauth_client_id and settings.google_oauth_client_secret and settings.integration_encryption_key else "not_configured",
            steps=[
                SetupStep(
                    title="Create a Google Cloud project",
                    detail="Open console.cloud.google.com and create (or select) a project for Genesis.",
                    technical="Use a dedicated project so quotas and consent screens are isolated.",
                ),
                SetupStep(
                    title="Enable the Google Drive API",
                    detail="In APIs & Services → Library, enable Google Drive API.",
                    commands=["# Google Cloud Console → APIs & Services → Library → Google Drive API → Enable"],
                ),
                SetupStep(
                    title="Configure the OAuth consent screen",
                    detail="Choose External (or Internal for a Workspace organization), set the app name and support email, and add your own Google account as a test user while the app is in Testing.",
                    technical="Scopes used: openid, email, https://www.googleapis.com/auth/drive.readonly (list, search and download Drive files; never edit or delete). Add the drive.readonly scope in the OAuth consent screen.",
                ),
                SetupStep(
                    title="Create OAuth client credentials",
                    detail="Create an OAuth client ID of type Web application.",
                    technical=f"Authorized redirect URI: {redirect_uri}",
                ),
                SetupStep(
                    title="Add the environment variables",
                    detail="Fill the real values on the server; never commit them to Git.",
                    technical=(
                        f"GENESIS_GOOGLE_OAUTH_CLIENT_ID=...\n"
                        f"GENESIS_GOOGLE_OAUTH_CLIENT_SECRET=...\n"
                        f"GENESIS_GOOGLE_DRIVE_REDIRECT_URI={redirect_uri}\n"
                        "GENESIS_INTEGRATION_ENCRYPTION_KEY=<long random value, e.g. output of: openssl rand -urlsafe 48 or python -c \"import secrets; print(secrets.token_urlsafe(48))\">"
                    ),
                    commands=[
                        "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"",
                        "sudo nano /etc/genesis/genesis.env",
                    ],
                ),
                SetupStep(
                    title="Restart the services",
                    detail="The API reads the variables at startup.",
                    commands=["sudo systemctl restart genesis-api genesis-worker"],
                ),
                SetupStep(
                    title="Test a real connection",
                    detail="Sign in as a normal user, open Google Drive, click Connect and complete the Google consent screen. Then import one small file.",
                    commands=[f"curl -sI {base}/google-drive | head -1"],
                ),
            ],
            env_vars=[
                "GENESIS_GOOGLE_OAUTH_CLIENT_ID",
                "GENESIS_GOOGLE_OAUTH_CLIENT_SECRET",
                "GENESIS_GOOGLE_DRIVE_REDIRECT_URI",
                "GENESIS_INTEGRATION_ENCRYPTION_KEY",
            ],
            requires_ssh=True,
            requires_credentials=True,
            verify="The Production Readiness check google_oauth turns ok and a real Drive connection appears in the database.",
        ),
        SetupGuide(
            key="smtp",
            title="SMTP email",
            summary="Enable password recovery and email verification.",
            status="ok" if settings.email_delivery == "smtp" and settings.smtp_host else "not_configured",
            steps=[
                SetupStep(
                    title="Choose an SMTP provider",
                    detail="Use your existing mail provider or a transactional provider (for example Brevo, Postmark, Mailgun, Amazon SES). Check its SMTP host and port.",
                ),
                SetupStep(
                    title="Create SMTP credentials",
                    detail="Create a dedicated SMTP user or API key for Genesis. Do not use your main mailbox password.",
                    technical="Most providers require TLS (STARTTLS on port 587) or implicit TLS on port 465.",
                ),
                SetupStep(
                    title="Add the variables on the server",
                    detail="Set the sender address to a domain you verified with the provider.",
                    technical="GENESIS_EMAIL_DELIVERY=smtp\nGENESIS_SMTP_HOST=smtp.example.com\nGENESIS_SMTP_PORT=587\nGENESIS_SMTP_STARTTLS=true\nGENESIS_SMTP_USERNAME=...\nGENESIS_SMTP_PASSWORD=...\nGENESIS_SMTP_FROM=Genesis <no-reply@example.com>",
                    commands=["sudo nano /etc/genesis/genesis.env"],
                ),
                SetupStep(
                    title="Restart and send a test email",
                    detail="Restart the API, check the connection from the server CLI, then use the Test email button in the admin console (Sistema → Probar envío SMTP). The smtp check only turns ok after a successful test email.",
                    commands=[
                        "sudo systemctl restart genesis-api genesis-worker",
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env smtp-check",
                        "curl -s -X POST https://genesis-gcg.duckdns.org/api/v1/admin/console/readiness/test-email -H 'Content-Type: application/json' -H 'X-CSRF-Token: <admin-csrf>' --cookie 'gcg_admin_session=<cookie>' -d '{\"to\":\"you@example.com\",\"confirm\":true}'",
                    ],
                ),
                SetupStep(
                    title="Confirm delivery and recovery",
                    detail="Check the inbox and spam folder. Then open the sign-in page and use Forgot password with your own account.",
                ),
            ],
            env_vars=[
                "GENESIS_EMAIL_DELIVERY",
                "GENESIS_SMTP_HOST",
                "GENESIS_SMTP_PORT",
                "GENESIS_SMTP_STARTTLS",
                "GENESIS_SMTP_USERNAME",
                "GENESIS_SMTP_PASSWORD",
                "GENESIS_SMTP_FROM",
            ],
            requires_ssh=True,
            requires_credentials=True,
            verify="The Test email action reports success and the message arrives in the recipient inbox.",
        ),
        SetupGuide(
            key="workers_agents",
            title="Workers and remote agents over HTTPS",
            summary="Connect server workers and remote GPU agents through the HTTPS domain, never through the raw public IP.",
            status="ok" if str(base).startswith("https://") else "warning",
            steps=[
                SetupStep(
                    title="Use the HTTPS URL for every worker and agent",
                    detail="The API URL must be the public HTTPS domain. Caddy forwards to 127.0.0.1:8090; do not expose port 8090 publicly.",
                    technical=f"Worker: --api-url {base}. Agent pairing and job polling use the same base URL + /api/v1.",
                ),
                SetupStep(
                    title="Create an enrollment token in the UI",
                    detail="Open Workers (or Compute) as a normal user, create an enrollment or pairing token, and copy it. Tokens are shown once; never put tokens in logs or Git.",
                ),
                SetupStep(
                    title="Start the server worker",
                    detail="The bundled systemd worker uses the same env file and PostgreSQL as the API.",
                    commands=["sudo systemctl status genesis-worker --no-pager", "sudo journalctl -u genesis-worker -n 50 --no-pager"],
                ),
                SetupStep(
                    title="Enroll a remote worker",
                    detail="On the remote machine, with Python 3.11+ and the backend worker extra installed, enroll once. The worker then uses the token automatically.",
                    technical=f"cd /opt/genesis/backend && .venv/bin/python -m app.worker.worker --api-url {base} --enrollment-token <token> --once",
                    commands=[
                        f"cd /opt/genesis/backend && .venv/bin/python -m app.worker.worker --api-url {base} --enrollment-token '<enrollment-token>' --once",
                    ],
                ),
                SetupStep(
                    title="Install the desktop compute agent (optional)",
                    detail="Download the agent from the Download page on the machine with the GPU, pair it with a code from Compute, and confirm the HTTPS certificate is valid.",
                    technical="If the machine does not trust the CA, fix its clock or CA store. Do not disable TLS verification.",
                ),
                SetupStep(
                    title="Verify heartbeats and jobs",
                    detail="In Workers, the worker must show online. In Compute, the agent must show connected. Run a hardware test job.",
                ),
            ],
            requires_ssh=True,
            requires_manual=True,
            verify="Workers online > 0 and a hardware_test remote job completes.",
        ),
        SetupGuide(
            key="backups",
            title="Backups and recovery",
            summary="Schedule verified PostgreSQL + artifact backups and test a restore.",
            status=backup_status,
            steps=[
                SetupStep(
                    title="Create the backup folder and encryption key",
                    detail="Only the genesis user should read backups. Set GENESIS_BACKUP_ENCRYPTION_KEY (long random value) in /etc/genesis/genesis.env and keep a copy offline: restore needs the same key. Existing backups are never deleted by hand.",
                    technical="New backups become genesis-backup-<timestamp>.tar.gz.enc (AES-256-GCM) + .sha256. Without the key the legacy unencrypted folder is kept and this check stays a warning.",
                    commands=[
                        "sudo install -d -o genesis -g genesis -m 0700 /var/backups/genesis",
                        "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"",
                        "sudo nano /etc/genesis/genesis.env",
                    ],
                ),
                SetupStep(
                    title="Run the verified backup now",
                    detail="The script dumps PostgreSQL, copies artifacts, encrypts the archive, writes SHA-256 and verifies it. Rotation keeps the newest GENESIS_BACKUP_RETENTION_COUNT backups (default 14).",
                    commands=["sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis"],
                ),
                SetupStep(
                    title="Schedule daily backups with systemd timers",
                    detail="The repository includes genesis-backup.service and genesis-backup.timer (daily at 03:15, persistent). Enable the timer and check the journal.",
                    commands=[
                        "sudo install -m 644 /opt/genesis/deploy/systemd/genesis-backup.service /etc/systemd/system/",
                        "sudo install -m 644 /opt/genesis/deploy/systemd/genesis-backup.timer /etc/systemd/system/",
                        "sudo systemctl daemon-reload && sudo systemctl enable --now genesis-backup.timer",
                        "systemctl list-timers genesis-backup.timer --no-pager",
                    ],
                ),
                SetupStep(
                    title="Off-site copy (recommended)",
                    detail="Set GENESIS_BACKUP_OFFSITE_COMMAND to a command that receives the finished backup path as its last argument (for example an rclone copy to encrypted remote storage). Failures are logged without deleting the local backup.",
                    technical="GENESIS_BACKUP_OFFSITE_COMMAND='rclone copy --config /etc/genesis/rclone.conf' # your script receives <backup-path> as $1",
                ),
                SetupStep(
                    title="Verify and test a restore",
                    detail="Verify the new backup first and test a restore on a separate database. Restoring production requires stopping genesis-api and passing --force explicitly.",
                    commands=[
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.ops.backup verify /var/backups/genesis/<backup>.tar.gz.enc",
                        "# Test restore on a separate DB/artifact path, then for real: sudo systemctl stop genesis-api genesis-worker",
                        "# sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/restore.sh <backup> --force",
                        "ls -lah /var/backups/genesis | tail",
                    ],
                ),
            ],
            requires_ssh=True,
            requires_manual=True,
            verify="Production Readiness backups check returns ok and a restore test is documented.",
        ),
        SetupGuide(
            key="recovery",
            title="Admin console access recovery",
            summary="If you lose the admin password, TOTP device or recovery codes, reset them from the server.",
            status="manual",
            steps=[
                SetupStep(
                    title="Run the recovery command on the server",
                    detail="This requires shell access to the server (SSH). It asks for a new password, generates a new TOTP secret and new recovery codes, and revokes all admin sessions.",
                    technical="The command refuses to run if no admin exists (use init instead). It does not touch workspace users or data.",
                    commands=[
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env recover",
                    ],
                ),
                SetupStep(
                    title="Re-enroll your authenticator and sign in again",
                    detail=f"Open {base}/admin, enter the new password and the new TOTP code.",
                ),
                SetupStep(
                    title="Workspace account (including Owner) without SMTP",
                    detail="If a normal account or the Owner forgot the password and SMTP is disabled, reset it from the server CLI. The command selects the exact account, asks for a new password (hidden), revokes all sessions and reset links, and forces the account to choose another password at the next sign-in. There is no universal password.",
                    technical="Owner: python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-owner [--email owner@example.com]. Any user: ... reset-user --email user@example.com. The admin console can also start a one-time reset link from Usuarios.",
                    commands=[
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-owner",
                        "cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-user --email user@example.com",
                    ],
                ),
            ],
            requires_ssh=True,
            requires_manual=True,
        ),
    ]

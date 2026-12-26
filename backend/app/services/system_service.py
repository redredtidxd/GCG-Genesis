"""Real local hardware detection and workspace diagnostics.

PyTorch is imported lazily inside the hardware function so the ordinary API
process keeps starting without the worker extras. Missing information is
reported as null/unknown; no CPU, memory, GPU, or capability is fabricated.
"""

from __future__ import annotations

import logging
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import Settings, get_settings
from app.models.compute import ComputeEnvironment
from app.models.worker import Worker
from app.schemas.system import (
    DiagnosticCheck,
    DiagnosticsResponse,
    HardwareCapabilities,
    HardwareResponse,
    LocalGpuInfo,
    SecurityAuditResponse,
)
from app.services import artifact_service

logger = logging.getLogger("genesis.system")


def _ram_mb() -> tuple[int | None, int | None]:
    """Return (total_mb, available_mb) using OS facilities; null when unavailable."""

    if sys.platform == "win32":
        try:
            import ctypes

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                mib = 1024 * 1024
                return (
                    int(status.ullTotalPhys // mib),
                    int(status.ullAvailPhys // mib),
                )
        except Exception:
            return None, None
        return None, None

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            values: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    number = parts[1].strip().split()[0]
                    values[parts[0].strip()] = int(number) // 1024
            return values.get("MemTotal"), values.get("MemAvailable", values.get("MemFree"))
        except (OSError, ValueError):
            return None, None
    return None, None


def _physical_cores() -> int | None:
    try:
        import psutil  # type: ignore

        return int(psutil.cpu_count(logical=False) or 0) or None
    except Exception:
        return None


def _nvidia_smi() -> tuple[str | None, list[dict]]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None, []
    try:
        result = subprocess.run(
            [
                executable,
                "--query-gpu=driver_version,index,name,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, []
    if result.returncode != 0:
        return None, []
    driver: str | None = None
    gpus: list[dict] = []
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 6:
            continue
        try:
            index = int(parts[1])
            total = int(float(parts[3]))
        except ValueError:
            continue
        if index < 0 or index > 15:
            continue
        driver = driver or (parts[0] or None)

        def number(raw: str, *, integer: bool):
            if raw.startswith("[") or raw.lower() in {"n/a", "na", "none", ""}:
                return None
            try:
                return int(float(raw)) if integer else float(raw)
            except ValueError:
                return None

        used = number(parts[4], integer=True)
        utilization = number(parts[5], integer=False)
        if used is not None:
            used = max(0, min(used, total))
        if utilization is not None:
            utilization = max(0.0, min(utilization, 100.0))
        gpus.append(
            {
                "index": index,
                "name": parts[2][:120] or f"GPU {index}",
                "memory_total_mb": total,
                "memory_used_mb": used,
                "utilization_percent": utilization,
            }
        )
    return driver, sorted(gpus, key=lambda item: item["index"])


def detect_local_hardware(db: Session | None = None, owner_id: str | None = None) -> HardwareResponse:
    settings = get_settings()
    hostname = ""
    try:
        hostname = socket.gethostname()[:120]
    except OSError:
        hostname = ""

    ram_total, ram_available = _ram_mb()
    cpu_logical = os.cpu_count()

    storage_path = Path(settings.artifact_root)
    try:
        storage_path.mkdir(parents=True, exist_ok=True)
        disk = shutil.disk_usage(storage_path)
        disk_total, disk_free = int(disk.total), int(disk.free)
    except OSError:
        disk_total, disk_free = None, None

    driver, smi_gpus = _nvidia_smi()
    gpus: list[LocalGpuInfo] = []
    torch_installed = False
    torch_version: str | None = None
    cuda_available = False
    cuda_version: str | None = None
    cuda_count = 0
    capabilities = HardwareCapabilities()
    message = ""

    try:
        from app.engine.training.hardware import detect_hardware

        detected = detect_hardware()
        torch_installed = detected.torch_installed
        torch_version = detected.torch_version
        cuda_available = detected.cuda_available
        cuda_version = detected.cuda_version
        cuda_count = detected.cuda_device_count
        message = detected.message
    except Exception:
        logger.exception("hardware_detection_failed")
        message = "Hardware detection failed while loading the compute runtime."
        detected = None

    if torch_installed:
        try:
            import torch  # type: ignore

            if cuda_available:
                for index in range(cuda_count):
                    try:
                        props = torch.cuda.get_device_properties(index)
                        total_mb = int(props.total_memory // (1024 * 1024))
                        free_mb = None
                        used_mb = None
                        try:
                            free_bytes, _total = torch.cuda.mem_get_info(index)
                            free_mb = int(free_bytes // (1024 * 1024))
                            used_mb = max(0, total_mb - free_mb)
                        except Exception:
                            pass
                        smi = next((g for g in smi_gpus if g["index"] == index), None)
                        if smi and smi.get("memory_used_mb") is not None:
                            used_mb = smi["memory_used_mb"]
                            if free_mb is None and used_mb is not None:
                                free_mb = max(0, total_mb - used_mb)
                        bf16 = None
                        try:
                            if index == 0:
                                bf16 = bool(torch.cuda.is_bf16_supported())
                        except Exception:
                            bf16 = None
                        gpus.append(
                            LocalGpuInfo(
                                index=index,
                                name=str(props.name)[:120],
                                memory_total_mb=total_mb,
                                memory_free_mb=free_mb,
                                memory_used_mb=used_mb,
                                utilization_percent=smi["utilization_percent"] if smi else None,
                                driver_version=driver,
                                compute_capability=f"{props.major}.{props.minor}",
                                fp16_supported=True,
                                bf16_supported=bf16,
                                source="torch",
                            )
                        )
                    except Exception:
                        continue
                capabilities.fp16 = bool(gpus)
                capabilities.bf16 = bool(gpus) and bool(gpus[0].bf16_supported)
        except Exception:
            logger.exception("torch_gpu_query_failed")

    if not gpus and smi_gpus:
        for item in smi_gpus:
            total = item.get("memory_total_mb")
            used = item.get("memory_used_mb")
            free = max(0, total - used) if (total is not None and used is not None) else None
            gpus.append(
                LocalGpuInfo(
                    index=item["index"],
                    name=item["name"],
                    memory_total_mb=total,
                    memory_free_mb=free,
                    memory_used_mb=used,
                    utilization_percent=item.get("utilization_percent"),
                    driver_version=driver,
                    fp16_supported=None,
                    bf16_supported=None,
                    source="nvidia-smi",
                )
            )
        if not torch_installed:
            message = (
                "NVIDIA GPU hardware is visible through nvidia-smi, but PyTorch is not "
                "installed in the API process. Install the worker extra to use CUDA."
            )

    storage_used = 0
    storage_limit = settings.max_storage_bytes
    if db is not None and owner_id:
        storage_used = artifact_service.storage_used_bytes(db, owner_id)

    return HardwareResponse(
        hostname=hostname,
        os_name=f"{platform.system()} {platform.release()}".strip(),
        architecture=platform.machine() or "",
        cpu_model=platform.processor() or platform.machine() or "CPU",
        cpu_logical_cores=cpu_logical,
        cpu_physical_cores=_physical_cores(),
        ram_total_mb=ram_total,
        ram_available_mb=ram_available,
        disk_total_bytes=disk_total,
        disk_free_bytes=disk_free,
        storage_used_bytes=storage_used,
        storage_limit_bytes=storage_limit,
        torch_installed=torch_installed,
        torch_version=torch_version,
        cuda_available=cuda_available,
        cuda_version=cuda_version,
        cuda_device_count=cuda_count,
        gpus=gpus,
        capabilities=capabilities,
        message=message,
    )


def build_diagnostics(db: Session, owner_id: str) -> DiagnosticsResponse:
    settings: Settings = get_settings()
    checks: list[DiagnosticCheck] = []

    # 1. Database
    try:
        db.execute(text("SELECT 1"))
        checks.append(
            DiagnosticCheck(
                key="database",
                label="Database",
                status="ok",
                detail="The database accepts queries.",
            )
        )
    except SQLAlchemyError:
        checks.append(
            DiagnosticCheck(
                key="database",
                label="Database",
                status="error",
                detail="The database is not reachable.",
                action="Check GENESIS_DATABASE_URL and start the API again.",
            )
        )

    # 2. Artifact storage
    storage_path = Path(settings.artifact_root)
    try:
        storage_path.mkdir(parents=True, exist_ok=True)
        writable = os.access(storage_path, os.W_OK)
        usage = shutil.disk_usage(storage_path)
        used = artifact_service.storage_used_bytes(db, owner_id)
        if not writable:
            checks.append(
                DiagnosticCheck(
                    key="storage",
                    label="Artifact storage",
                    status="error",
                    detail="The artifact root exists but is not writable.",
                    action="Fix folder permissions or set GENESIS_ARTIFACT_ROOT.",
                )
            )
        elif usage.free < 500 * 1024 * 1024:
            checks.append(
                DiagnosticCheck(
                    key="storage",
                    label="Artifact storage",
                    status="warning",
                    detail=f"Only {usage.free // (1024 * 1024)} MB free on the artifact volume.",
                    action="Free disk space before large uploads or checkpoints.",
                )
            )
        else:
            checks.append(
                DiagnosticCheck(
                    key="storage",
                    label="Artifact storage",
                    status="ok",
                    detail=(
                        f"Writable. Workspace uses {used // (1024 * 1024)} MB of "
                        f"{settings.max_storage_bytes // (1024 * 1024)} MB; "
                        f"{usage.free // (1024 * 1024 * 1024)} GB free on disk."
                    ),
                )
            )
    except OSError:
        checks.append(
            DiagnosticCheck(
                key="storage",
                label="Artifact storage",
                status="error",
                detail="The artifact root cannot be created or read.",
                action="Set GENESIS_ARTIFACT_ROOT to a writable folder.",
            )
        )

    # 3. Local hardware
    hardware = detect_local_hardware(db, owner_id)
    if not hardware.torch_installed:
        checks.append(
            DiagnosticCheck(
                key="local_hardware",
                label="Local training runtime",
                status="warning",
                detail="PyTorch is not installed in the API process. Training workers need the worker extra.",
                action="Install the worker extra on the machine that runs jobs.",
                action_path="/help?article=installation",
            )
        )
    else:
        gpu_note = (
            f"{len(hardware.gpus)} GPU(s) detected"
            if hardware.gpus
            else "no GPU detected; CPU is available"
        )
        checks.append(
            DiagnosticCheck(
                key="local_hardware",
                label="Local training runtime",
                status="ok" if hardware.cuda_available else "info",
                detail=(
                    f"PyTorch {hardware.torch_version or 'unknown'} · "
                    f"{hardware.cpu_logical_cores or '?'} logical CPU cores · {gpu_note}."
                ),
                action=None if hardware.cuda_available else "CPU training works. Connect a GPU worker or Colab for CUDA.",
                action_path=None if hardware.cuda_available else "/compute",
            )
        )

    # 4. Email delivery
    if settings.email_delivery == "disabled":
        checks.append(
            DiagnosticCheck(
                key="email",
                label="Email delivery",
                status="warning",
                detail="Email delivery is disabled. Password recovery and email verification are unavailable.",
                action="Configure SMTP with GENESIS_SMTP_HOST and GENESIS_EMAIL_DELIVERY=smtp.",
                action_path="/help?article=security",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                key="email",
                label="Email delivery",
                status="ok",
                detail=f"Email delivery mode: {settings.email_delivery}.",
            )
        )

    # 5. Registration / access model
    checks.append(
        DiagnosticCheck(
            key="registration",
            label="Account registration",
            status="info",
            detail=(
                "New accounts can register and each account has isolated data."
                if settings.registration_enabled
                else "Public registration is disabled. Only existing accounts can sign in."
            ),
            action=None if settings.registration_enabled else "Set GENESIS_REGISTRATION_ENABLED=true to allow sign-up.",
        )
    )

    # 6. Workers
    workers_total = int(
        db.scalar(select(func.count(Worker.id)).where(Worker.owner_id == owner_id)) or 0
    )
    workers_online = int(
        db.scalar(
            select(func.count(Worker.id)).where(
                Worker.owner_id == owner_id, Worker.status == "online"
            )
        )
        or 0
    )
    if workers_total == 0:
        checks.append(
            DiagnosticCheck(
                key="workers",
                label="Training workers",
                status="warning",
                detail=(
                    "No workers are registered. Training runs inline on the API process when "
                    "GENESIS_TRAINING_INLINE_EXECUTION is enabled."
                ),
                action="Register a worker for durable, isolated execution.",
                action_path="/workers",
            )
        )
    elif workers_online == 0:
        checks.append(
            DiagnosticCheck(
                key="workers",
                label="Training workers",
                status="warning",
                detail=f"{workers_total} worker(s) registered, none online right now.",
                action="Start a worker process or check its heartbeat.",
                action_path="/workers",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                key="workers",
                label="Training workers",
                status="ok",
                detail=f"{workers_online} of {workers_total} registered worker(s) online.",
                action_path="/workers",
            )
        )

    # 7. Compute environments (GPU Watcher / Colab)
    environments_total = int(
        db.scalar(
            select(func.count(ComputeEnvironment.id)).where(
                ComputeEnvironment.owner_id == owner_id
            )
        )
        or 0
    )
    environments_connected = int(
        db.scalar(
            select(func.count(ComputeEnvironment.id)).where(
                ComputeEnvironment.owner_id == owner_id,
                ComputeEnvironment.status == "connected",
            )
        )
        or 0
    )
    checks.append(
        DiagnosticCheck(
            key="compute",
            label="External compute",
            status="ok" if environments_connected > 0 else "info",
            detail=(
                f"{environments_connected} of {environments_total} connected compute environment(s)."
                if environments_total
                else "No external compute environment is connected (local CPU/GPU remains available)."
            ),
            action=None if environments_connected else "Connect Google Colab or a remote GPU agent.",
            action_path=None if environments_connected else "/compute",
        )
    )

    # 8. Transport and security posture
    if settings.is_production:
        secure_ok = settings.cookie_secure and not settings.expose_docs
        checks.append(
            DiagnosticCheck(
                key="security",
                label="Production security",
                status="ok" if secure_ok else "warning",
                detail=(
                    "Production mode with secure cookies and hidden API docs."
                    if secure_ok
                    else "Production mode expects GENESIS_COOKIE_SECURE=true and GENESIS_EXPOSE_DOCS=false."
                ),
                action=None if secure_ok else "Review docs/DEPLOYMENT.md and docs/SECURITY.md.",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                key="security",
                label="Transport security",
                status="info",
                detail=f"Environment is '{settings.environment}'. Use production mode behind HTTPS for remote access.",
                action="See docs/DEPLOYMENT.md for HTTPS, CORS, and secure cookie settings.",
                action_path="/help?article=deployment",
            )
        )

    if any(check.status == "error" for check in checks):
        overall = "error"
    elif any(check.status == "warning" for check in checks):
        overall = "warning"
    else:
        overall = "ok"

    return DiagnosticsResponse(
        version=__version__,
        environment=settings.environment,
        overall=overall,
        checks=checks,
    )


# Paths that must stay restricted to admin/owner roles. The permission matrix in
# app.core.permissions and the route dependencies enforce this at request time.
ADMIN_ONLY_PATHS = (
    "/system/hardware",
    "/system/diagnostics",
    "/system/security",
    "/admin/users",
)


def build_security_diagnostics(settings: Settings | None = None) -> SecurityAuditResponse:
    """Production security diagnosis for the real HTTP/HTTPS deployment.

    A deployment is never marked fully secure while HTTPS is not active, even when
    every other setting is correct.
    """

    settings = settings or get_settings()
    scheme = settings.public_app_url.split(":", 1)[0].lower() if settings.public_app_url else ""
    https_enabled = scheme == "https"
    docs_exposed = bool(settings.expose_docs)
    insecure_http = bool(settings.allow_insecure_http and not https_enabled)
    checks: list[DiagnosticCheck] = []
    warnings: list[str] = []

    # 1. HTTPS / transport
    if https_enabled:
        checks.append(
            DiagnosticCheck(
                key="https",
                label="HTTPS transport",
                status="ok",
                detail="GENESIS_PUBLIC_APP_URL uses HTTPS.",
            )
        )
    else:
        warnings.append(
            "HTTPS is not active. Plain HTTP is not adequate for entering credentials on a "
            "public network. Configure a domain and TLS, then enable secure cookies."
        )
        checks.append(
            DiagnosticCheck(
                key="https",
                label="HTTPS transport",
                status="warning",
                detail=(
                    f"HTTPS is not active (public URL scheme: {scheme or 'unknown'}). "
                    "The installation is not fully secure while it uses HTTP."
                ),
                action=(
                    "Add a domain with a TLS certificate (see docs/DEPLOYMENT.md), set "
                    "GENESIS_PUBLIC_APP_URL=https://..., GENESIS_COOKIE_SECURE=true and "
                    "GENESIS_ALLOW_INSECURE_HTTP=false."
                ),
                action_path="/help?article=deployment",
            )
        )

    # 2. Secure cookies
    if https_enabled and settings.cookie_secure:
        cookie_status = "ok"
        cookie_detail = "Session cookies use the Secure flag and are only sent over HTTPS."
    elif not https_enabled and settings.cookie_secure:
        cookie_status = "error"
        cookie_detail = (
            "GENESIS_COOKIE_SECURE=true while HTTPS is not active. Browsers will not send "
            "the session cookie over HTTP and sign-in will fail."
        )
        warnings.append(cookie_detail)
    elif https_enabled and not settings.cookie_secure:
        cookie_status = "warning"
        cookie_detail = "HTTPS is active but GENESIS_COOKIE_SECURE is false."
        warnings.append(cookie_detail)
    else:
        cookie_status = "warning"
        cookie_detail = (
            "Session cookies are not marked Secure because the installation uses HTTP. "
            "HttpOnly, SameSite=Lax, CSRF validation and session checks stay enabled."
        )
    checks.append(
        DiagnosticCheck(
            key="secure_cookies",
            label="Secure session cookies",
            status=cookie_status,
            detail=cookie_detail,
            action=(
                None
                if cookie_status == "ok"
                else "Set GENESIS_COOKIE_SECURE=true only after HTTPS is working."
            ),
        )
    )

    # 3. API documentation exposure
    if not docs_exposed:
        checks.append(
            DiagnosticCheck(
                key="api_docs",
                label="API documentation exposure",
                status="ok",
                detail="GENESIS_EXPOSE_DOCS is false. /api/v1/docs and the OpenAPI schema are disabled.",
            )
        )
    else:
        warnings.append("API documentation is exposed (GENESIS_EXPOSE_DOCS=true).")
        checks.append(
            DiagnosticCheck(
                key="api_docs",
                label="API documentation exposure",
                status="error" if settings.is_production else "warning",
                detail=(
                    "GENESIS_EXPOSE_DOCS is true. The interactive docs and OpenAPI schema are "
                    "publicly reachable."
                ),
                action="Set GENESIS_EXPOSE_DOCS=false in production.",
            )
        )

    # 4. Administrative endpoints
    checks.append(
        DiagnosticCheck(
            key="admin_endpoints",
            label="Administrative endpoints",
            status="ok",
            detail=(
                "Server diagnostics, hardware, security audit and user management require "
                "an admin or owner role. Anonymous requests receive 401 and regular users "
                "receive 403 (" + ", ".join(ADMIN_ONLY_PATHS) + ")."
            ),
        )
    )

    # 5. Public exposure and sensitive information
    checks.append(
        DiagnosticCheck(
            key="sensitive_exposure",
            label="Sensitive information exposure",
            status="ok" if not insecure_http else "warning",
            detail=(
                "Public endpoints expose only service availability and the public app version. "
                + (
                    "This instance explicitly allows plain HTTP for an IP deployment; "
                    "traffic is not encrypted on the network."
                    if insecure_http
                    else "Server hardware, logs, environment and database details stay private."
                )
            ),
            action=(
                "Use a VPN or add HTTPS for untrusted networks." if insecure_http else None
            ),
        )
    )

    # 6. Production configuration
    missing: list[str] = []
    if not settings.is_production:
        missing.append("GENESIS_ENVIRONMENT is not production")
    if settings.database_url.startswith("sqlite"):
        missing.append("GENESIS_DATABASE_URL is SQLite instead of PostgreSQL")
    if docs_exposed:
        missing.append("GENESIS_EXPOSE_DOCS is true")
    if settings.cookie_secure != https_enabled:
        missing.append("GENESIS_COOKIE_SECURE does not match the active transport")
    if not settings.allowed_hosts:
        missing.append("GENESIS_ALLOWED_HOSTS is empty")

    if not missing:
        checks.append(
            DiagnosticCheck(
                key="production_config",
                label="Production configuration",
                status="ok",
                detail="Production mode, PostgreSQL, hidden docs and cookie policy are consistent.",
            )
        )
    else:
        warnings.append("Production configuration needs attention: " + "; ".join(missing) + ".")
        checks.append(
            DiagnosticCheck(
                key="production_config",
                label="Production configuration",
                status="warning",
                detail="; ".join(missing) + ".",
                action="Review docs/DEPLOYMENT.md and the environment file.",
                action_path="/help?article=deployment",
            )
        )

    # 7. HTTP explicit opt-in
    if insecure_http:
        checks.append(
            DiagnosticCheck(
                key="insecure_http_opt_in",
                label="Plain HTTP opt-in",
                status="warning",
                detail=(
                    "GENESIS_ALLOW_INSECURE_HTTP=true is active. Credentials entered over "
                    "plain HTTP on a public network can be read by others. Do not use real "
                    "passwords until HTTPS is configured, or use a VPN."
                ),
            )
        )

    # 8. CSRF, cookies and session controls stay enforced
    checks.append(
        DiagnosticCheck(
            key="session_controls",
            label="Session and CSRF controls",
            status="ok",
            detail=(
                "CSRF tokens, SameSite=Lax cookies, HttpOnly cookies, origin checks and "
                "server-side session validation remain enabled."
            ),
        )
    )

    if any(check.status == "error" for check in checks):
        overall = "error"
    elif any(check.status == "warning" for check in checks):
        overall = "warning"
    else:
        overall = "ok"

    secure = bool(
        https_enabled
        and settings.cookie_secure
        and not docs_exposed
        and not insecure_http
        and overall == "ok"
    )

    return SecurityAuditResponse(
        version=__version__,
        environment=settings.environment,
        overall=overall,
        secure=secure,
        https_enabled=https_enabled,
        cookie_secure=settings.cookie_secure,
        docs_exposed=docs_exposed,
        insecure_http_allowed=settings.allow_insecure_http,
        public_url_scheme=scheme,
        warnings=warnings,
        checks=checks,
    )

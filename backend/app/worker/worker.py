"""Standalone M6 worker daemon: enroll, heartbeat, schedule, execute, drain.

Usage (from backend/ with the worker extra installed and the same database and
artifact root configured as the API):

    python -m app.worker.worker --api-url http://127.0.0.1:8000 \
        --enrollment-token gcg_wkr_enroll_... --once

For a continuous worker start without --once. The daemon authenticates to the
API with a one-time enrollment token, then heartbeats with the issued worker
credential. Jobs are claimed only when explicitly assigned to this worker.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.worker.capabilities import WorkerCapabilities
from app.worker.executor import WorkerExecutor, _factory_for_bind
from app.worker.heartbeat import WorkerHeartbeat

logger = logging.getLogger("genesis.worker")


def _http_json(
    method: str,
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    token: str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def enroll_worker(api_url: str, enrollment_token: str) -> dict[str, Any]:
    capabilities = WorkerCapabilities().collect().model_dump(mode="json")
    return _http_json(
        "POST",
        f"{api_url.rstrip('/')}/api/v1/workers/enroll",
        payload={
            "enrollment_token": enrollment_token,
            "capabilities": capabilities,
        },
    )


def _resolve_worker(api_url: str, token: str) -> dict[str, Any]:
    return _http_json("GET", f"{api_url.rstrip('/')}/api/v1/workers/me", token=token)


def _heartbeat_payload(session_factory, worker_id: str) -> dict[str, Any]:
    """Report the current assigned job from the shared database, if any."""

    payload: dict[str, Any] = {}
    db = session_factory()
    try:
        from app.models.experiment import EvaluationRun
        from app.models.training import TrainingJob

        job = db.scalar(
            select(TrainingJob).where(
                TrainingJob.lease_owner == worker_id,
                TrainingJob.status.in_(("preparing", "running", "validating", "cancelling")),
            )
        )
        if job is not None:
            payload["current_job_id"] = job.id
            payload["current_task_kind"] = "training"
            return payload
        run = db.scalar(
            select(EvaluationRun).where(
                EvaluationRun.lease_owner == worker_id,
                EvaluationRun.status == "running",
            )
        )
        if run is not None:
            payload["current_job_id"] = run.id
            payload["current_task_kind"] = "evaluation"
    except Exception:
        pass
    finally:
        db.close()
    return payload


def _validate_api_url(api_url: str) -> None:
    """Refuse plain HTTP to a public host so workers use the HTTPS domain."""

    settings = get_settings()
    lowered = api_url.lower()
    if lowered.startswith("https://"):
        return
    if lowered.startswith("http://127.0.0.1") or lowered.startswith("http://localhost"):
        return
    if settings.allow_insecure_http:
        return
    print(
        "ERROR: the worker API URL must use https:// (for example https://genesis-gcg.duckdns.org). "
        "Plain HTTP to an IP address is rejected by TrustedHost and exposes the worker token.",
        file=sys.stderr,
    )
    raise SystemExit(78)


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="GCG Genesis M6 worker daemon (enroll, heartbeat, execute assigned jobs)."
    )
    parser.add_argument(
        "--api-url",
        default=settings.worker_api_url or settings.public_app_url or "http://127.0.0.1:8000",
    )
    parser.add_argument("--enrollment-token", default=settings.worker_enrollment_token or None)
    parser.add_argument("--worker-token", default=settings.worker_token or None)
    parser.add_argument("--worker-id", default=None)
    parser.add_argument("--once", action="store_true", help="Process at most one job and exit.")
    parser.add_argument("--poll-seconds", type=float, default=None)
    parser.add_argument("--heartbeat-seconds", type=int, default=None)
    parser.add_argument(
        "--supervised",
        action="store_true",
        help="Run each training job in a child process with hard cancellation grace.",
    )
    parser.add_argument(
        "--in-process",
        action="store_true",
        help="Run jobs in this process (simpler, no process kill on grace expiry).",
    )
    parser.add_argument(
        "--no-schedule",
        action="store_true",
        help="Do not run the scheduler pass; claim only already assigned jobs.",
    )
    args = parser.parse_args()
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        process_name="worker",
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    api_url = args.api_url.rstrip("/")
    _validate_api_url(api_url)
    worker_token = args.worker_token
    worker_id = args.worker_id
    if not worker_token:
        if not args.enrollment_token:
            print(
                "ERROR: no worker credential configured. Set GENESIS_WORKER_TOKEN (existing worker) "
                "or GENESIS_WORKER_ENROLLMENT_TOKEN (one-time pairing) in /etc/genesis/genesis.env, "
                "or pass --worker-token/--enrollment-token. The worker is not started.",
                file=sys.stderr,
            )
            raise SystemExit(78)
        enrolled = enroll_worker(api_url, args.enrollment_token)
        worker_token = str(enrolled["worker_token"])
        worker_id = str(enrolled["worker_id"])
        logger.info(
            "worker_enrolled worker_id=%s store_token_separately=true",
            worker_id,
        )
    if not worker_id:
        info = _resolve_worker(api_url, worker_token)
        worker_id = str(info["id"])
    factory = _factory_for_bind(None)
    monitor = WorkerHeartbeat(
        api_url,
        worker_token,
        interval_seconds=args.heartbeat_seconds
        or settings.worker_heartbeat_seconds,
    )
    stop_heartbeat = threading.Event()

    # Verify the heartbeat token before claiming work.
    first = monitor.send_once()
    if first is None:
        raise SystemExit(
            f"Worker heartbeat failed: {monitor.last_error or 'unknown error'}"
        )
    supervision = args.supervised and not args.in_process
    if args.once:
        supervision = args.supervised
    executor = WorkerExecutor(
        worker_id=worker_id,
        session_factory=factory,
        supervised=supervision,
        poll_seconds=args.poll_seconds or get_settings().worker_poll_seconds,
    )
    if args.no_schedule:
        executor.schedule_enabled = False

    # Background heartbeats keep the lease/connection alive during long jobs.
    def heartbeat_loop() -> None:
        interval = monitor.interval_seconds
        while not stop_heartbeat.is_set():
            extra = _heartbeat_payload(factory, worker_id)
            payload = monitor.build_payload(
                current_job_id=extra.get("current_job_id"),
                current_task_kind=extra.get("current_task_kind"),
                process_status="busy" if extra else "idle",
            )
            response = monitor.send_once(payload)
            if response and response.get("cancel_requested_for_current_job"):
                logger.info("cancellation_requested_for_current_job worker_id=%s", worker_id)
            if isinstance(response, dict) and response.get("maintenance_mode"):
                logger.info("worker_in_maintenance mode worker_id=%s", worker_id)
            stop_heartbeat.wait(max(1, interval))

    heartbeat_thread = None
    if not args.once:
        heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
        heartbeat_thread.start()

    logger.info("worker_started worker_id=%s supervised=%s", worker_id, supervision)
    try:
        if args.once:
            processed = executor.run_once()
            logger.info("worker_once_result worker_id=%s processed=%s", worker_id, processed)
        else:
            executor.run_forever(heartbeat=monitor)
    except KeyboardInterrupt:
        logger.info("worker_stopping worker_id=%s", worker_id)
    finally:
        stop_heartbeat.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=3)
        try:
            _http_json(
                "POST",
                f"{api_url}/api/v1/workers/me/offline",
                payload={"reason": "graceful_shutdown"},
                token=worker_token,
            )
        except Exception:
            pass
        logger.info("worker_stopped worker_id=%s", worker_id)


if __name__ == "__main__":
    main()

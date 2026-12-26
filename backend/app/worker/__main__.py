"""Durable Dataset Pipeline worker process.

Run with ``python -m app.worker`` from the backend folder. Use ``--once`` to
process at most one queued or interrupted run and exit.
"""

from __future__ import annotations

import argparse
import logging
import time
from uuid import uuid4

from app.core.config import get_settings
from app.worker.pipeline_worker import run_worker_once


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis Dataset Pipeline durable worker")
    parser.add_argument("--once", action="store_true", help="Process at most one run, then exit.")
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=None,
        help="Polling interval when no run is available.",
    )
    parser.add_argument("--worker-id", default=None, help="Stable worker identity for leases.")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    log = logging.getLogger("genesis.worker")
    worker_id = args.worker_id or f"worker-{uuid4().hex[:12]}"
    poll_seconds = (
        args.poll_seconds
        if args.poll_seconds is not None
        else get_settings().pipeline_worker_poll_seconds
    )
    log.info("worker_started worker_id=%s", worker_id)
    try:
        while True:
            try:
                run_id = run_worker_once(worker_id=worker_id)
            except Exception:
                log.exception("worker_iteration_failed worker_id=%s", worker_id)
                if args.once:
                    raise
                run_id = None
            if run_id is not None:
                log.info("worker_processed_run worker_id=%s run_id=%s", worker_id, run_id)
            if args.once:
                break
            if run_id is None:
                time.sleep(max(0.1, poll_seconds))
    except KeyboardInterrupt:
        log.info("worker_stopped worker_id=%s", worker_id)


if __name__ == "__main__":
    main()

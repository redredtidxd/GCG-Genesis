"""WorkerHeartbeat: daemon loop that posts authenticated heartbeats to the API."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from app.worker.resource_monitor import WorkerResourceMonitor


class WorkerHeartbeat:
    def __init__(
        self,
        api_url: str,
        worker_token: str,
        *,
        monitor: WorkerResourceMonitor | None = None,
        interval_seconds: int = 15,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.worker_token = worker_token
        self.monitor = monitor or WorkerResourceMonitor()
        self.interval_seconds = max(1, int(interval_seconds))
        self.last_error: str | None = None
        self.last_response: dict[str, Any] | None = None

    def build_payload(
        self,
        *,
        current_job_id: str | None = None,
        current_task_kind: str | None = None,
        process_status: str = "idle",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "utilization": self.monitor.collect_utilization(process_status=process_status),
        }
        if current_job_id and current_task_kind:
            payload["current_job_id"] = current_job_id
            payload["current_task_kind"] = current_task_kind
        return payload

    def send_once(self, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        body = json.dumps(payload or self.build_payload()).encode("utf-8")
        request = urllib.request.Request(
            f"{self.api_url}/api/v1/workers/heartbeat",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.worker_token}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
            self.last_error = None
            self.last_response = data
            if isinstance(data.get("heartbeat_interval_seconds"), int):
                self.interval_seconds = max(1, int(data["heartbeat_interval_seconds"]))
            return data
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
            self.last_error = str(exc)[:200]
            return None

    def run_forever(self, stop_event: Any = None) -> None:
        while stop_event is None or not stop_event.is_set():
            self.send_once()
            deadline = time.monotonic() + self.interval_seconds
            while time.monotonic() < deadline:
                if stop_event is not None and stop_event.is_set():
                    return
                time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))

"""HTTP client for the Genesis backend protocol (stdlib only)."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import AGENT_VERSION


class AgentApiError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        retry_after: int | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.retry_after = retry_after


class AgentApi:
    def __init__(self, base_url: str, *, allow_insecure_http: bool = False) -> None:
        base = (base_url or "").strip().rstrip("/")
        if base.endswith("/api/v1"):
            base = base[: -len("/api/v1")]
        self.base_url = base
        self.allow_insecure_http = allow_insecure_http
        self.api_root = base + "/api/v1"

    def _validate_url(self) -> None:
        parsed = urllib.parse.urlparse(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise AgentApiError("Genesis URL must be a valid http:// or https:// URL.")
        if parsed.scheme == "http" and not self.allow_insecure_http:
            raise AgentApiError(
                "HTTP is not encrypted. Use an HTTPS Genesis URL, or enable "
                "'Allow insecure HTTP' only for a trusted local network."
            )

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        body: dict[str, Any] | None = None,
        timeout: float = 20.0,
        raw: bool = False,
    ) -> Any:
        self._validate_url()
        url = path if path.startswith("http") else f"{self.api_root}{path}"
        data = None
        headers = {
            "Accept": "application/json",
            "User-Agent": f"GenesisComputeAgent/{AGENT_VERSION}",
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
                if raw:
                    return {
                        "payload": payload,
                        "sha256_header": response.headers.get("X-Checksum-SHA256"),
                        "artifact_header": response.headers.get("X-Agent-Artifact"),
                        "content_type": response.headers.get("Content-Type"),
                    }
                if not payload:
                    return None
                return json.loads(payload.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            code = None
            retry_after = None
            try:
                raw_retry = exc.headers.get("Retry-After") if exc.headers else None
                if raw_retry and raw_retry.strip().isdigit():
                    retry_after = max(1, int(raw_retry.strip()))
            except Exception:
                retry_after = None
            message = f"Genesis returned HTTP {status}."
            try:
                parsed = json.loads(exc.read().decode("utf-8"))
                error = parsed.get("error") if isinstance(parsed, dict) else None
                if isinstance(error, dict):
                    code = error.get("code")
                    message = error.get("message") or message
                elif isinstance(parsed, dict) and parsed.get("detail"):
                    detail = parsed["detail"]
                    if isinstance(detail, str):
                        message = detail
                    elif isinstance(detail, list) and detail:
                        first = detail[0]
                        if isinstance(first, dict):
                            message = str(first.get("msg") or message)
            except Exception:
                pass
            raise AgentApiError(
                message, status=status, code=code, retry_after=retry_after
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise AgentApiError(f"Cannot reach Genesis at {self.base_url}: {reason}") from None
        except (socket.timeout, TimeoutError):
            raise AgentApiError("Genesis did not answer in time.") from None
        except (OSError, ValueError) as exc:
            raise AgentApiError(f"Communication error with Genesis: {type(exc).__name__}") from None

    # ------------------------------------------------------------------
    # Protocol endpoints
    # ------------------------------------------------------------------
    def enroll(self, pairing_code: str, capabilities: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            "/workers/enroll",
            body={"enrollment_token": pairing_code.strip(), "capabilities": capabilities},
            timeout=45.0,
        )

    def me(self, token: str) -> dict[str, Any]:
        return self._request("GET", "/workers/me", token=token)

    def heartbeat(
        self,
        token: str,
        utilization: dict[str, Any],
        *,
        current_job_id: str | None = None,
        current_task_kind: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"utilization": utilization}
        if current_job_id and current_task_kind:
            body["current_job_id"] = current_job_id
            body["current_task_kind"] = current_task_kind
        return self._request("POST", "/workers/heartbeat", token=token, body=body)

    def offline(self, token: str, reason: str = "agent_disconnected") -> None:
        self._request("POST", "/workers/me/offline", token=token, body={"reason": reason})

    def next_job(self, token: str) -> dict[str, Any] | None:
        return self._request("GET", "/workers/me/jobs/next", token=token)

    def job_progress(self, token: str, job_id: str, progress: int, message: str) -> None:
        self._request(
            "POST",
            f"/workers/me/jobs/{urllib.parse.quote(job_id)}/progress",
            token=token,
            body={"progress": max(0, min(99, int(progress))), "message": message[:200]},
        )

    def job_result(
        self,
        token: str,
        job_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"status": status}
        if result is not None:
            body["result"] = result
        if error_code:
            body["error_code"] = error_code[:64]
        if error_message:
            body["error_message"] = error_message[:300]
        return self._request(
            "POST",
            f"/workers/me/jobs/{urllib.parse.quote(job_id)}/result",
            token=token,
            body=body,
        )

    # ------------------------------------------------------------------
    # Public release catalog
    # ------------------------------------------------------------------
    def latest_release(self) -> dict[str, Any]:
        return self._request("GET", "/agent/releases/latest", timeout=25.0)

    def download_asset(self, download_url: str) -> dict[str, Any]:
        if download_url.startswith("/"):
            url = self.base_url + download_url
        else:
            url = download_url
        return self._request("GET", url, timeout=300.0, raw=True)

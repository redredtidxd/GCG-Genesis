"""Categorized HTTP rate limit rules and stable request keys.

Each endpoint category has its own counter and its own key. General API traffic
and uploads are counted per signed-in session (falling back to client IP for
anonymous calls), so one account or one busy device behind a shared NAT cannot
exhaust the limit for other users. Agent heartbeats and public agent downloads
use separate buckets and never consume the general API allowance.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.core.config import Settings

_PUBLIC_PREFIXES = (
    "/compute/agent/script/",
    "/compute/agent/notebook/",
    "/agent/releases/",
    "/agent/download/",
)
_OAUTH_PATHS = {
    "/integrations/google-drive/connect",
    "/integrations/google-drive/callback",
    "/integrations/google-drive/disconnect",
}
_AGENT_PREFIXES = ("/compute/agent/", "/workers/me/")
_AGENT_EXACT = {"/workers/enroll", "/workers/heartbeat", "/workers/me"}


@dataclass(frozen=True)
class RateLimitRule:
    bucket: str
    limit: int
    window_seconds: int = 60


def classify_request(
    path: str,
    *,
    api_prefix: str,
    settings: Settings,
    is_upload: bool = False,
) -> RateLimitRule | None:
    """Return the rate limit rule for an API path, or None when exempt."""

    prefix = api_prefix.rstrip("/")
    if not path.startswith(prefix):
        return None
    relative = path[len(prefix) :].rstrip("/") or "/"
    if relative == "/health" or relative.startswith("/health/"):
        return None
    if relative == "/status" or relative.startswith(_PUBLIC_PREFIXES):
        return RateLimitRule("public", settings.public_rate_limit_per_minute)
    if relative.startswith(_PUBLIC_PREFIXES):
        return RateLimitRule("public", settings.public_rate_limit_per_minute)
    if relative.startswith("/auth/"):
        return RateLimitRule("auth", settings.auth_rate_limit_per_minute)
    if relative in _OAUTH_PATHS:
        return RateLimitRule("oauth", settings.oauth_rate_limit_per_minute)
    if relative in _AGENT_EXACT or relative.startswith(_AGENT_PREFIXES):
        return RateLimitRule("agent", settings.agent_rate_limit_per_minute)
    if is_upload:
        return RateLimitRule("upload", settings.upload_rate_limit_per_minute)
    return RateLimitRule("api", settings.api_rate_limit_per_minute)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def rate_limit_key(
    rule: RateLimitRule,
    *,
    session_cookie: str | None,
    client_host: str,
    authorization: str | None = None,
) -> str:
    """Build a stable key without storing raw cookies or bearer tokens."""

    host = (client_host or "unknown")[:64]
    if rule.bucket == "agent" and authorization:
        scheme, _, credentials = authorization.partition(" ")
        if scheme.lower() == "bearer" and credentials.strip():
            return f"{rule.bucket}:token:{_digest(credentials.strip())}"
    if rule.bucket in {"api", "upload"} and session_cookie:
        return f"{rule.bucket}:session:{_digest(session_cookie)}"
    return f"{rule.bucket}:ip:{host}"

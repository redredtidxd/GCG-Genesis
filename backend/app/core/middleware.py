import json
import re
from collections.abc import Awaitable, Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_body

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class RequestTooLarge(Exception):
    """Internal signal used by the streaming body limit middleware."""


def _contains_request_too_large(exc: BaseException) -> bool:
    if isinstance(exc, RequestTooLarge):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_contains_request_too_large(child) for child in exc.exceptions)
    return False


class BodyLimitMiddleware:
    """Limit request bodies for both declared and streamed (chunked) uploads.

    Most JSON routes use the small default limit. Only the dataset import route pattern
    receives the larger upload limit. Content-Length is checked first; the receive
    wrapper enforces the same limit when the length is missing or incorrect.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        default_limit: int,
        upload_limit: int,
        upload_path_pattern: str,
    ) -> None:
        self.app = app
        self.default_limit = default_limit
        self.upload_limit = upload_limit
        self.upload_path_re = re.compile(upload_path_pattern)

    def limit_for(self, path: str) -> int:
        return self.upload_limit if self.upload_path_re.fullmatch(path) else self.default_limit

    async def _reject(self, send: Send) -> None:
        body = json.dumps(
            error_body("payload_too_large", "The request body is too large.")
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET").upper() not in UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return

        limit = self.limit_for(scope.get("path", ""))
        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                declared = 0
            if declared > limit:
                await self._reject(send)
                return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestTooLarge()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except BaseException as exc:
            if _contains_request_too_large(exc) and not response_started:
                await self._reject(send)
                return
            raise


class SecurityHeadersMiddleware:
    """Add conservative browser security headers to every API response."""

    def __init__(self, app: ASGIApp, *, api_prefix: str, docs_enabled: bool, hsts: bool) -> None:
        self.app = app
        self.api_prefix = api_prefix.rstrip("/")
        self.docs_enabled = docs_enabled
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"

                if self.hsts:
                    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

                is_api = path.startswith(self.api_prefix)
                is_docs = self.docs_enabled and (
                    path.startswith(f"{self.api_prefix}/docs")
                    or path.startswith(f"{self.api_prefix}/redoc")
                    or path == f"{self.api_prefix}/openapi.json"
                )
                if is_api:
                    headers["Cache-Control"] = "no-store"
                # JSON API responses need no browser execution or framing. Swagger UI
                # needs its own scripts, so the strict CSP is skipped for docs pages.
                if is_api and not is_docs:
                    headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
                elif not is_api:
                    # Built single-page app: same-origin scripts/assets and API calls only.
                    # Inline styles are required by React style props; no inline scripts.
                    headers["Content-Security-Policy"] = (
                        "default-src 'self'; script-src 'self'; "
                        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                        "font-src 'self' data:; connect-src 'self' ws: wss:; object-src 'none'; "
                        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)

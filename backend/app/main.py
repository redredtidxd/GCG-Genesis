import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import error_body
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodyLimitMiddleware, RequestTooLarge, SecurityHeadersMiddleware
from app.core.migrations import run_migrations
from app.core.rate_limit import consume as consume_rate_limit
from app.core.request_limits import classify_request, rate_limit_key

logger = logging.getLogger("genesis.http")


def upload_path_pattern(api_prefix: str) -> str:
    prefix = re.escape(api_prefix.rstrip("/"))
    return rf"^{prefix}/(?:datasets/[^/]+/versions/import|tokenizers/import|tokenizers/import/unexus)$"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_logging(
            settings.log_level,
            log_dir=settings.log_dir,
            process_name="api",
            max_bytes=settings.log_max_bytes,
            backup_count=settings.log_backup_count,
        )
        if settings.auto_migrate:
            run_migrations(settings)
        logger.info(
            "api_started",
            extra={
                "event": "startup",
                "frontend_dir": settings.frontend_dir or None,
                "allow_insecure_http": settings.allow_insecure_http,
            },
        )
        if settings.allow_insecure_http and not settings.public_app_url.lower().startswith(
            "https://"
        ):
            logger.warning(
                "insecure_http_enabled detail=%s",
                "Plain HTTP is active. Do not enter real credentials on a public network "
                "until HTTPS is configured.",
            )
        yield

    docs_url = f"{settings.api_prefix}/docs" if settings.expose_docs else None
    openapi_url = f"{settings.api_prefix}/openapi.json" if settings.expose_docs else None

    app = FastAPI(
        title="GCG Genesis API",
        description=(
            "Control-plane API for GCG Genesis, the AI model development and training "
            "studio by The GCG Company. This build covers workspace access, projects, "
            "the shared model registry, the dataset manager, artifact storage, audit "
            "records, and the common job record."
        ),
        version=__version__,
        docs_url=docs_url,
        redoc_url=None,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    register_exception_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = uuid4().hex
        request.state.request_id = request_id
        method = request.method.upper()
        path = request.url.path
        started = time.perf_counter()

        unsafe = method in {"POST", "PUT", "PATCH", "DELETE"}
        if (
            settings.environment != "test"
            and path.startswith(settings.api_prefix)
            and not path.startswith(f"{settings.api_prefix}/health")
        ):
            client_host = request.client.host if request.client else "unknown"
            is_upload = bool(upload_re.match(path)) or (
                request.headers.get("content-length", "").isdigit()
                and int(request.headers.get("content-length", "0")) > settings.max_request_bytes
            )
            rule = classify_request(
                path,
                api_prefix=settings.api_prefix,
                settings=settings,
                is_upload=is_upload,
            )
            if rule is not None:
                key = rate_limit_key(
                    rule,
                    session_cookie=request.cookies.get(settings.session_cookie_name),
                    client_host=client_host,
                    authorization=request.headers.get("authorization"),
                )
                allowed, retry_after = consume_rate_limit(key, rule.limit, rule.window_seconds)
                if not allowed:
                    response = JSONResponse(
                        status_code=429,
                        content=error_body("rate_limited", "Too many requests. Try again later."),
                        headers={
                            "Retry-After": str(retry_after),
                            "X-RateLimit-Bucket": rule.bucket,
                            "X-Request-ID": request_id,
                        },
                    )
                    logger.warning(
                        "request_rate_limited",
                        extra={
                            "request_id": request_id,
                            "http_method": method,
                            "http_path": path,
                            "http_status": 429,
                            "rate_limit_bucket": rule.bucket,
                            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                        },
                    )
                    return response
        origin = request.headers.get("origin")
        if unsafe and origin and origin.rstrip("/") not in settings.allowed_origins_list:
            response = JSONResponse(
                status_code=403,
                content=error_body("origin_not_allowed", "This origin is not allowed to change data."),
            )
        else:
            try:
                response = await call_next(request)
            except RequestTooLarge:
                raise
            except Exception:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.exception(
                    "request_failed",
                    extra={
                        "request_id": request_id,
                        "http_method": method,
                        "http_path": path,
                        "http_status": 500,
                        "duration_ms": duration_ms,
                    },
                )
                response = JSONResponse(
                    status_code=500,
                    content=error_body(
                        "internal_error",
                        "An unexpected error occurred. Check the API logs for the request ID.",
                    ),
                )
                response.headers["X-Request-ID"] = request_id
                return response

        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "http_method": method,
                "http_path": path,
                "http_status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    # Middleware added later is executed first. CORS stays outermost so even blocked
    # or failed requests receive the correct browser headers. BodyLimit wraps the
    # request logger so streamed oversized bodies never reach route handlers.
    app.add_middleware(
        BodyLimitMiddleware,
        default_limit=settings.max_request_bytes,
        upload_limit=settings.max_upload_bytes,
        upload_path_pattern=upload_path_pattern(settings.api_prefix),
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        api_prefix=settings.api_prefix,
        docs_enabled=settings.expose_docs,
        hsts=settings.is_production and settings.cookie_secure,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts_list)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID", "Authorization"],
        expose_headers=["X-Request-ID", "X-Content-SHA256", "Content-Disposition", "Retry-After"],
        max_age=600,
    )

    upload_re = re.compile(upload_path_pattern(settings.api_prefix))
    app.include_router(api_router, prefix=settings.api_prefix)

    # Single-origin deployment without a domain or reverse proxy: the API also serves the
    # built React app and falls back to index.html for client-side routes. Unknown /api
    # paths keep returning the normal JSON 404 envelope.
    frontend_root = Path(settings.frontend_dir).resolve() if settings.frontend_dir else None
    if frontend_root and (frontend_root / "index.html").is_file():
        api_path = settings.api_prefix.strip("/")

        @app.api_route(
            "/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False
        )
        def serve_frontend(full_path: str):
            if full_path == api_path or full_path.startswith(f"{api_path}/"):
                return JSONResponse(
                    status_code=404,
                    content=error_body("not_found", "The requested resource was not found."),
                )
            relative = Path(full_path) if full_path else Path()
            if relative.is_absolute() or ".." in relative.parts:
                return JSONResponse(
                    status_code=404,
                    content=error_body("not_found", "The requested resource was not found."),
                )
            candidate = (frontend_root / relative).resolve()
            if candidate.is_file() and candidate.is_relative_to(frontend_root):
                return FileResponse(candidate)
            return FileResponse(frontend_root / "index.html")

    return app


app = create_app()

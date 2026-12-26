import logging
import re
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import error_body
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodyLimitMiddleware, RequestTooLarge, SecurityHeadersMiddleware
from app.core.migrations import run_migrations

logger = logging.getLogger("genesis.http")


def upload_path_pattern(api_prefix: str) -> str:
    prefix = re.escape(api_prefix.rstrip("/"))
    return rf"^{prefix}/(?:datasets/[^/]+/versions/import|tokenizers/import|tokenizers/import/unexus)$"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_logging(settings.log_level)
        if settings.auto_migrate:
            run_migrations(settings)
        logger.info("api_started", extra={"event": "startup"})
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
        expose_headers=["X-Request-ID", "X-Content-SHA256", "Content-Disposition"],
        max_age=600,
    )

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()

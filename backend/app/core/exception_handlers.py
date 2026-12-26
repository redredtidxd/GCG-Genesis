from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError, error_body

_HTTP_MESSAGES = {
    400: ("bad_request", "The request could not be processed."),
    401: ("not_authenticated", "Sign in to continue."),
    403: ("forbidden", "You do not have permission to do that."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "This method is not allowed for this resource."),
    409: ("conflict", "The request conflicts with the current state."),
    413: ("payload_too_large", "The request body is too large."),
    429: ("rate_limited", "Too many requests. Try again later."),
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, exc.fields),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields: list[dict[str, str]] = []
        for error in exc.errors():
            location = [str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")]
            field = ".".join(location) or "request"
            message = str(error.get("msg", "This value is invalid."))
            if message.startswith("Value error, "):
                message = message[len("Value error, ") :]
            fields.append({"field": field, "message": message[:300]})

        # Avoid duplicate messages for the same field.
        unique: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in fields:
            key = (item["field"], item["message"])
            if key not in seen:
                seen.add(key)
                unique.append(item)

        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error",
                "The request contains invalid fields. Check the highlighted values.",
                unique,
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, default_message = _HTTP_MESSAGES.get(
            exc.status_code, ("http_error", "The request could not be completed.")
        )
        detail = exc.detail if isinstance(exc.detail, str) and exc.detail else default_message
        # Starlette's default 404/405 details are useful but generic.
        if exc.status_code in (404, 405):
            detail = default_message
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(code, detail),
            headers=getattr(exc, "headers", None),
        )

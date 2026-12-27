import json
import logging
import re
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_EXTRA_FIELDS = (
    "request_id",
    "http_method",
    "http_path",
    "http_status",
    "duration_ms",
    "event",
)

# Secret patterns redacted from log messages before they are stored or shown.
_TOKEN_PATTERN = re.compile(r"\bgcg_[A-Za-z0-9_\-\.]{8,}")
_LINK_SECRET_PATTERN = re.compile(
    r"(?i)((?:reset_token|verify_token|token|password|secret|totp|authorization)=)([^&\s\"']+)"
)
_SECRET_PAIR_PATTERN = re.compile(
    r"(?i)\b(password|passwd|secret|token|authorization|cookie|api[_-]?key|totp)(\s*[=:]\s*)\S+"
)
_OTP_PATH_PATTERN = re.compile(r"(?i)(otpauth://[^\s]+)")


def redact_text(text: str) -> str:
    cleaned = _OTP_PATH_PATTERN.sub("[redacted-otpauth]", text)
    cleaned = _LINK_SECRET_PATTERN.sub(r"\1[redacted]", cleaned)
    cleaned = _SECRET_PAIR_PATTERN.sub(r"\1\2[redacted]", cleaned)
    cleaned = _TOKEN_PATTERN.sub("gcg_[redacted]", cleaned)
    return cleaned


class RedactingFilter(logging.Filter):
    """Remove credentials and one-time tokens from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            if isinstance(message, str):
                record.msg = redact_text(message)
                record.args = ()
        except Exception:
            pass
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        for key in _EXTRA_FIELDS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=True)


def log_file_path(log_dir: str, process_name: str) -> Path:
    return Path(log_dir) / f"{process_name}.log"


def configure_logging(
    level: str = "INFO",
    *,
    log_dir: str = "",
    process_name: str = "app",
    max_bytes: int = 10_000_000,
    backup_count: int = 5,
) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())

    handlers: list[logging.Handler] = [handler]
    if log_dir:
        try:
            directory = Path(log_dir)
            directory.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_file_path(log_dir, process_name),
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setFormatter(JsonFormatter())
            file_handler.addFilter(RedactingFilter())
            handlers.append(file_handler)
        except OSError:
            handler.handle(
                logging.LogRecord(
                    "genesis.logging",
                    logging.WARNING,
                    __file__,
                    0,
                    "log_dir_unavailable dir=%s",
                    (log_dir,),
                    None,
                )
            )

    root = logging.getLogger()
    root.handlers.clear()
    for item in handlers:
        root.addHandler(item)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

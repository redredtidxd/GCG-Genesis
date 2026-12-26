"""Account email delivery for password recovery and email verification.

Three modes are supported:
- disabled: no provider is configured. Recovery and verification are unavailable.
- console: local development only. The message (including the one-time link) is
  written to the API log and returned as a development token by the API so the
  flow can be tested without an external provider.
- smtp: sends mail through the configured SMTP server.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger("genesis.email")


def delivery_configured(settings: Settings) -> bool:
    return settings.email_delivery != "disabled"


def send_email(settings: Settings, *, to: str, subject: str, body: str) -> None:
    if settings.email_delivery == "disabled":
        raise AppError(
            status_code=503,
            code="email_delivery_not_configured",
            message=(
                "Email delivery is not configured on this Genesis instance. "
                "Ask the administrator to set up SMTP."
            ),
        )

    if settings.email_delivery == "console":
        logger.warning(
            "email_console_delivery",
            extra={"email_to": to, "email_subject": subject},
        )
        logger.warning("Email to %s — %s\n%s", to, subject, body)
        return

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
    except Exception:
        logger.exception("email_smtp_delivery_failed")
        raise AppError(
            status_code=502,
            code="email_delivery_failed",
            message="The email could not be sent. Check the SMTP configuration and try again.",
        ) from None


def account_reset_url(settings: Settings, token: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}/?reset_token={token}"


def verify_email_url(settings: Settings, token: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}/?verify_token={token}"

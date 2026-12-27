"""Account email delivery for password recovery, notifications and verification.

Modes:
- disabled: no provider is configured. Admin-console recovery via CLI still works.
- console: local development only. Messages are logged (secrets are redacted by the
  logging filter) and the API may return a development token for local testing.
- smtp: sends mail through the configured SMTP server with retries.

SMTP credentials come only from environment variables (GENESIS_SMTP_*). Passwords
and tokens are never written to logs in smtp mode.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
import time
from email.message import EmailMessage

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger("genesis.email")

SMTP_TIMEOUT_SECONDS = 15
SMTP_MAX_ATTEMPTS = 3


def delivery_configured(settings: Settings) -> bool:
    return settings.email_delivery != "disabled"


def _wrap_html(title: str, paragraphs: list[str], link: str | None, link_label: str | None) -> str:
    body = "".join(f"<p style=\"margin:0 0 12px;line-height:1.55;\">{html.escape(text)}</p>" for text in paragraphs)
    button = ""
    if link:
        label = html.escape(link_label or "Open GCG Genesis")
        safe_link = html.escape(link, quote=True)
        button = (
            f"<p style=\"margin:20px 0;\"><a href=\"{safe_link}\" "
            "style=\"display:inline-block;background:#4f6ef7;color:#ffffff;text-decoration:none;"
            f"padding:10px 18px;border-radius:8px;font-weight:600;\">{label}</a></p>"
            f"<p style=\"margin:0 0 12px;font-size:12px;color:#6b7280;word-break:break-all;\">{safe_link}</p>"
        )
    return (
        "<!doctype html><html><body style=\"margin:0;padding:24px;background:#f6f7f9;"
        "font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#111827;\">"
        "<div style=\"max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;"
        "border-radius:12px;padding:28px;\">"
        "<p style=\"margin:0 0 18px;font-size:12px;letter-spacing:0.12em;text-transform:uppercase;"
        "color:#6b7280;\">GCG Genesis</p>"
        f"<h1 style=\"margin:0 0 16px;font-size:20px;color:#111827;\">{html.escape(title)}</h1>"
        f"{body}{button}"
        "<p style=\"margin:20px 0 0;font-size:11px;color:#9ca3af;\">Automated message from GCG Genesis. "
        "If you did not expect it, ignore it and do not share any link or token.</p>"
        "</div></body></html>"
    )


def _smtp_connect(settings: Settings) -> smtplib.SMTP:
    if settings.smtp_starttls:
        smtp: smtplib.SMTP = smtplib.SMTP(
            settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS
        )
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
    elif settings.smtp_port == 465:
        smtp = smtplib.SMTP_SSL(
            settings.smtp_host,
            settings.smtp_port,
            timeout=SMTP_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
        smtp.ehlo()
    if settings.smtp_username:
        smtp.login(settings.smtp_username, settings.smtp_password)
    return smtp


def check_smtp_connection(settings: Settings) -> tuple[bool, str]:
    """Open an authenticated connection without sending a message."""

    if settings.email_delivery != "smtp" or not settings.smtp_host:
        return False, "SMTP is not configured (GENESIS_EMAIL_DELIVERY=smtp and GENESIS_SMTP_HOST are required)."
    try:
        with _smtp_connect(settings) as smtp:
            code, _message = smtp.noop()
            if code != 250:
                return False, f"SMTP server answered NOOP with code {code}."
    except Exception as exc:  # noqa: BLE001
        logger.warning("smtp_connection_failed error_type=%s", type(exc).__name__)
        return False, f"SMTP connection failed ({type(exc).__name__}). Check host, port, TLS and credentials."
    return True, f"SMTP connection to {settings.smtp_host}:{settings.smtp_port} succeeded."


def send_email(
    settings: Settings,
    *,
    to: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> None:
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
    if html_body:
        message.add_alternative(html_body, subtype="html")

    last_error: Exception | None = None
    for attempt in range(1, SMTP_MAX_ATTEMPTS + 1):
        try:
            with _smtp_connect(settings) as smtp:
                smtp.send_message(message)
            return
        except smtplib.SMTPAuthenticationError as exc:
            last_error = exc
            logger.error("email_smtp_auth_failed code=%s", exc.smtp_code)
            break
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning(
                "email_smtp_delivery_attempt_failed attempt=%s error_type=%s",
                attempt,
                type(exc).__name__,
            )
            if attempt < SMTP_MAX_ATTEMPTS:
                time.sleep(0.25 * attempt)
    logger.error(
        "email_smtp_delivery_failed error_type=%s",
        type(last_error).__name__ if last_error else "unknown",
    )
    raise AppError(
        status_code=502,
        code="email_delivery_failed",
        message="The email could not be sent. Check the SMTP configuration and try again.",
    )


def account_reset_url(settings: Settings, token: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}/?reset_token={token}"


def verify_email_url(settings: Settings, token: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}/?verify_token={token}"


def send_verification_email(settings: Settings, *, to: str, token: str) -> None:
    link = verify_email_url(settings, token)
    body = (
        "Welcome to GCG Genesis.\n\n"
        f"Verify your email address with this one-time link:\n{link}\n\n"
        "The link expires automatically. If you did not create this account, ignore this message."
    )
    html_body = _wrap_html(
        "Verify your email address",
        ["Welcome to GCG Genesis. Confirm this email address to sign in.", "This link can be used once and expires automatically."],
        link,
        "Verify email",
    )
    send_email(settings, to=to, subject="Verify your GCG Genesis email", body=body, html_body=html_body)


def send_password_reset_email(settings: Settings, *, to: str, token: str) -> None:
    link = account_reset_url(settings, token)
    minutes = settings.password_reset_ttl_minutes
    body = (
        "A password reset was requested for your GCG Genesis account.\n\n"
        f"Reset your password with this one-time link:\n{link}\n\n"
        f"The link expires in {minutes} minutes and can be used once.\n"
        "If you did not request this, ignore this message. Your password did not change."
    )
    html_body = _wrap_html(
        "Reset your GCG Genesis password",
        [
            "A password reset was requested for your account.",
            f"The link expires in {minutes} minutes and works once. Resetting signs out all active sessions.",
        ],
        link,
        "Reset password",
    )
    send_email(settings, to=to, subject="Reset your GCG Genesis password", body=body, html_body=html_body)


def send_password_changed_email(settings: Settings, *, to: str) -> None:
    """Notify the account when its password changed. Never fails the caller."""

    if not delivery_configured(settings):
        return
    body = (
        "The password for your GCG Genesis account was changed.\n\n"
        "All active sessions were signed out. If you did not make this change, contact the administrator immediately.\n\n"
        f"Instance: {settings.public_app_url}"
    )
    html_body = _wrap_html(
        "Your GCG Genesis password changed",
        [
            "The password for your account was changed and existing sessions were signed out.",
            "If you did not make this change, contact the administrator immediately.",
        ],
        None,
        None,
    )
    try:
        send_email(settings, to=to, subject="Your GCG Genesis password was changed", body=body, html_body=html_body)
    except AppError:
        logger.warning("password_changed_notification_failed")

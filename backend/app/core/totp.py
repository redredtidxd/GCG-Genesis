"""RFC 6238 TOTP (SHA-1, 30 s, 6 digits) using only the Python standard library."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6
TOTP_ISSUER = "GCG Genesis"


def generate_totp_secret(num_bytes: int = 20) -> str:
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    padded = secret.strip().replace(" ", "").upper()
    padded += "=" * (-len(padded) % 8)
    return base64.b32decode(padded, casefold=True)


def totp_code(secret: str, timestamp: float | None = None, *, step: int = TOTP_STEP_SECONDS) -> str:
    counter = int((time.time() if timestamp is None else timestamp) // step)
    digest = hmac.new(_decode_secret(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def verify_totp(
    secret: str,
    code: str,
    *,
    timestamp: float | None = None,
    window: int = 1,
    step: int = TOTP_STEP_SECONDS,
) -> tuple[bool, int | None]:
    """Return (valid, matched_counter). Accepts the current step and one step of skew."""

    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != TOTP_DIGITS or not secret:
        return False, None
    now = time.time() if timestamp is None else timestamp
    current = int(now // step)
    try:
        for counter in range(current - window, current + window + 1):
            expected = totp_code(secret, counter * step + 1, step=step)
            if hmac.compare_digest(expected, cleaned):
                return True, counter
    except (ValueError, TypeError, base64.binascii.Error):
        return False, None
    return False, None


def provisioning_uri(secret: str, account: str = "owner", issuer: str = TOTP_ISSUER) -> str:
    label = quote(f"{issuer}:{account}")
    query = urlencode(
        {"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": TOTP_DIGITS, "period": TOTP_STEP_SECONDS}
    )
    return f"otpauth://totp/{label}?{query}"


def generate_recovery_codes(count: int = 10) -> list[str]:
    """Human-readable single-use recovery codes (e.g. ABCD-EFGH-JKLM)."""

    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes: list[str] = []
    while len(codes) < count:
        raw = "".join(secrets.choice(alphabet) for _ in range(12))
        code = f"{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"
        if code not in codes:
            codes.append(code)
    return codes


def normalize_recovery_code(value: str) -> str:
    return "".join(ch for ch in (value or "").upper() if ch.isalnum())

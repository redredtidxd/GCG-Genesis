"""At-rest protection for admin console secrets and session cookies."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.errors import AppError


def admin_key_path(settings: Settings) -> Path:
    return Path(settings.admin_key_file)


def ensure_admin_key(settings: Settings) -> bytes:
    """Load the Fernet key file or create it with owner-only permissions (0600)."""

    path = admin_key_path(settings)
    if path.is_file():
        key = path.read_bytes().strip()
        if key:
            return key
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def _key_or_error(settings: Settings) -> bytes:
    path = admin_key_path(settings)
    if not path.is_file():
        raise AppError(
            status_code=503,
            code="admin_key_missing",
            message=(
                "The administrative encryption key is missing. "
                "Run the admin recovery command on the server."
            ),
        )
    key = path.read_bytes().strip()
    if not key:
        raise AppError(
            status_code=503,
            code="admin_key_missing",
            message="The administrative encryption key is empty. Run the admin recovery command.",
        )
    return key


def encrypt_secret(settings: Settings, plaintext: str) -> str:
    return Fernet(_key_or_error(settings)).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(settings: Settings, ciphertext: str) -> str:
    try:
        return Fernet(_key_or_error(settings)).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        raise AppError(
            status_code=503,
            code="admin_key_invalid",
            message=(
                "The administrative secret cannot be decrypted with the current key file. "
                "Run the admin recovery command on the server."
            ),
        ) from None

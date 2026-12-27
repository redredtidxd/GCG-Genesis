"""Streaming AES-256-GCM file encryption for backups (no external tools needed).

File layout:
  magic  b"GENESC01" (8 bytes)
  salt   16 bytes (PBKDF2-HMAC-SHA256)
  nonce  7 bytes base nonce prefix
  chunks: 4-byte big-endian length + ciphertext (plaintext chunks of 1 MiB + 16-byte tag)
  final zero-length chunk marks EOF.
"""

from __future__ import annotations

import hashlib
import os
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"GENESC01"
SALT_LEN = 16
NONCE_PREFIX_LEN = 7
CHUNK_SIZE = 1024 * 1024
PBKDF2_ITERATIONS = 200_000


class BackupCryptoError(RuntimeError):
    pass


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256", passphrase.encode("utf-8"), salt, PBKDF2_ITERATIONS, dklen=32
    )


def is_encrypted_file(path) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def encrypt_file(source, destination, passphrase: str) -> None:
    if len(passphrase) < 12:
        raise BackupCryptoError("The backup encryption passphrase must have at least 12 characters.")
    salt = os.urandom(SALT_LEN)
    nonce_prefix = os.urandom(NONCE_PREFIX_LEN)
    key = _derive_key(passphrase, salt)
    aes = AESGCM(key)
    with open(source, "rb") as src, open(destination, "wb") as dst:
        dst.write(MAGIC + salt + nonce_prefix)
        counter = 0
        while True:
            chunk = src.read(CHUNK_SIZE)
            nonce = nonce_prefix + struct.pack(">I", counter)
            ciphertext = aes.encrypt(nonce, chunk, None)
            dst.write(struct.pack(">I", len(ciphertext)))
            dst.write(ciphertext)
            counter += 1
            if len(chunk) < CHUNK_SIZE:
                break


def decrypt_file(source, destination, passphrase: str) -> None:
    with open(source, "rb") as src, open(destination, "wb") as dst:
        header = src.read(len(MAGIC) + SALT_LEN + NONCE_PREFIX_LEN)
        if len(header) < len(MAGIC) + SALT_LEN + NONCE_PREFIX_LEN or header[: len(MAGIC)] != MAGIC:
            raise BackupCryptoError("The backup file is not a Genesis encrypted backup.")
        salt = header[len(MAGIC) : len(MAGIC) + SALT_LEN]
        nonce_prefix = header[len(MAGIC) + SALT_LEN :]
        key = _derive_key(passphrase, salt)
        aes = AESGCM(key)
        counter = 0
        while True:
            raw_len = src.read(4)
            if len(raw_len) != 4:
                raise BackupCryptoError("The encrypted backup is truncated.")
            length = struct.unpack(">I", raw_len)[0]
            ciphertext = src.read(length)
            if len(ciphertext) != length:
                raise BackupCryptoError("The encrypted backup is truncated.")
            nonce = nonce_prefix + struct.pack(">I", counter)
            try:
                plaintext = aes.decrypt(nonce, ciphertext, None)
            except InvalidTag:
                raise BackupCryptoError("Wrong passphrase or corrupted encrypted backup.") from None
            dst.write(plaintext)
            counter += 1
            if len(plaintext) < CHUNK_SIZE:
                break

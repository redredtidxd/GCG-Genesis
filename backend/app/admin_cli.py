"""Server CLI to initialize or recover the private owner admin console.

Usage:
  python -m app.admin_cli --env-file /etc/genesis/genesis.env init
  python -m app.admin_cli --env-file /etc/genesis/genesis.env recover
  python -m app.admin_cli --env-file /etc/genesis/genesis.env status

Passwords are read interactively (hidden) and stored only as Argon2id hashes.
The TOTP secret is printed once and stored encrypted with the admin key file.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.migrations import run_migrations
from app.db.session import SessionLocal
from app.services import admin_console_service as service


def _load_env_file(path: str | None) -> None:
    if not path:
        return
    env_path = Path(path)
    if not env_path.is_file():
        print(f"ERROR: env file not found: {env_path}", file=sys.stderr)
        raise SystemExit(2)
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key:
            os.environ[key] = value
    get_settings.cache_clear()


def validate_admin_password(password: str) -> str | None:
    if len(password) < 12:
        return "The admin password must have at least 12 characters."
    if len(password) > 256:
        return "The admin password is too long (maximum 256 characters)."
    classes = sum(
        [
            any(ch.islower() for ch in password),
            any(ch.isupper() for ch in password),
            any(ch.isdigit() for ch in password),
            any(not ch.isalnum() for ch in password),
        ]
    )
    if classes < 3:
        return (
            "Use at least three of: lowercase letters, uppercase letters, digits and symbols."
        )
    return None


def _prompt_password(confirm_label: str = "Repeat the admin password: ") -> str:
    if not sys.stdin.isatty():
        print(
            "ERROR: interactive terminal required (password input is hidden).",
            file=sys.stderr,
        )
        raise SystemExit(2)
    first = getpass.getpass("New admin password: ")
    problem = validate_admin_password(first)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        raise SystemExit(2)
    second = getpass.getpass(confirm_label)
    if first != second:
        print("ERROR: passwords do not match.", file=sys.stderr)
        raise SystemExit(2)
    return first


def _print_credentials(totp_secret: str, uri: str, recovery_codes: list[str]) -> None:
    print()
    print("=" * 72)
    print("GCG GENESIS — ADMIN CONSOLE CREDENTIALS (shown once)")
    print("=" * 72)
    print("Console URL : https://<your-domain>/admin")
    print(f"TOTP secret : {totp_secret}")
    print(f"otpauth URI : {uri}")
    print("-" * 72)
    print("Recovery codes (each works once, store them offline):")
    for code in recovery_codes:
        print(f"  {code}")
    print("=" * 72)
    print("The TOTP secret is stored encrypted with the admin key file.")
    print("Keep the key file and the env file readable only by the genesis user.")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.admin_cli",
        description="Initialize or recover the private owner admin console.",
    )
    parser.add_argument(
        "--env-file",
        default="",
        help="Optional environment file (for example /etc/genesis/genesis.env).",
    )
    parser.add_argument(
        "--skip-migrations",
        action="store_true",
        help="Do not run Alembic migrations before touching the database.",
    )
    parser.add_argument("command", choices=["init", "recover", "status"])
    args = parser.parse_args(argv)

    _load_env_file(args.env_file or None)
    settings = get_settings()

    try:
        if args.command == "status":
            with SessionLocal() as db:
                initialized = service.admin_initialized(db)
                print("Admin console: " + ("initialized" if initialized else "not initialized"))
                print(f"Admin key file: {settings.admin_key_file} ({'present' if Path(settings.admin_key_file).is_file() else 'missing'})")
                print(f"Environment: {settings.environment}")
                print(f"Public URL: {settings.public_app_url}")
            return 0

        if not args.skip_migrations:
            run_migrations(settings)

        if args.command == "init":
            password = _prompt_password()
            with SessionLocal() as db:
                secret, uri, codes = service.initialize_admin(db, settings, password)
            _print_credentials(secret, uri, codes)
            print("Initialization complete. The init command is now disabled (admin already exists).")
            return 0

        print(
            "WARNING: recovery replaces the admin password, TOTP secret and recovery codes, "
            "and revokes every admin session."
        )
        answer = input("Type RECOVER to continue: ").strip()
        if answer != "RECOVER":
            print("Cancelled.")
            return 1
        password = _prompt_password()
        with SessionLocal() as db:
            secret, uri, codes = service.recover_admin(db, settings, password)
        _print_credentials(secret, uri, codes)
        print("Recovery complete. Sign in again with the new credentials.")
        return 0
    except AppError as exc:
        print(f"ERROR: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

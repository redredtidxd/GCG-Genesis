"""Server CLI to initialize/recover the admin console and recover workspace accounts.

Usage:
  python -m app.admin_cli --env-file /etc/genesis/genesis.env init
  python -m app.admin_cli --env-file /etc/genesis/genesis.env recover
  python -m app.admin_cli --env-file /etc/genesis/genesis.env status
  python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-owner [--email owner@example.com]
  python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-user --email user@example.com
  python -m app.admin_cli --env-file /etc/genesis/genesis.env smtp-check

Passwords are read interactively (hidden) and stored only as Argon2id hashes.
The TOTP secret is printed once and stored encrypted with the admin key file.
Workspace account resets work without SMTP and force a new password at next sign-in.
There is no universal or master password.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.migrations import run_migrations
from app.core.security import normalize_email
from app.db.session import SessionLocal
from app.models.user import User
from app.services import admin_console_service as service
from app.services import auth_service, email_service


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


def _prompt_workspace_password() -> str:
    """Read a new workspace password (hidden, confirmed). No master password is used."""

    if not sys.stdin.isatty():
        print("ERROR: interactive terminal required (password input is hidden).", file=sys.stderr)
        raise SystemExit(2)
    first = getpass.getpass("New password for the workspace account: ")
    if len(first) < 12 or len(first) > 128:
        print("ERROR: the password must have 12 to 128 characters.", file=sys.stderr)
        raise SystemExit(2)
    second = getpass.getpass("Repeat the new workspace password: ")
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
    parser.add_argument(
        "--email",
        default="",
        help="Workspace account email for reset-owner/reset-user.",
    )
    parser.add_argument(
        "command",
        choices=["init", "recover", "status", "reset-owner", "reset-user", "smtp-check"],
    )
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

        if args.command == "smtp-check":
            ok, detail = email_service.check_smtp_connection(settings)
            print(("OK: " if ok else "ERROR: ") + detail)
            return 0 if ok else 1

        if not args.skip_migrations:
            run_migrations(settings)

        if args.command in {"reset-owner", "reset-user"}:
            email_arg = args.email.strip() or None
            if args.command == "reset-user" and not email_arg:
                print("ERROR: reset-user requires --email.", file=sys.stderr)
                return 2
            with SessionLocal() as db:
                if args.command == "reset-owner":
                    accounts = auth_service.find_owner_accounts(db, email_arg)
                    if not accounts:
                        print(
                            "ERROR: no workspace owner account matches the given criteria.",
                            file=sys.stderr,
                        )
                        return 1
                    if len(accounts) > 1:
                        print("ERROR: multiple owner accounts exist; pass --email to choose one:", file=sys.stderr)
                        for item in accounts:
                            print(f"  {item.email}", file=sys.stderr)
                        return 2
                    target = accounts[0]
                else:
                    assert email_arg is not None
                    target = db.scalar(
                        select(User).where(User.email == normalize_email(email_arg))
                    )
                    if target is None:
                        print("ERROR: workspace account not found.", file=sys.stderr)
                        return 1
                print(f"Account selected: {target.email} (role: {target.role})")
                print(
                    "This replaces the password, revokes all sessions and reset links, and "
                    "requires the account to choose a new password at the next sign-in."
                )
                answer = input("Type RESET to continue: ").strip()
                if answer != "RESET":
                    print("Cancelled.")
                    return 1
                password = _prompt_workspace_password()
                auth_service.reset_password_by_server(db, target, password, operator="server-cli")
            print()
            print("Workspace password reset complete.")
            print("Sign in with the new password over HTTPS; Genesis will require choosing a new password.")
            print("No password or token is stored or printed by this command.")
            return 0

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

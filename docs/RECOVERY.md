# Account and access recovery

Genesis has two separate authentication systems. Never mix their credentials:

1. **Workspace accounts** (normal users and the workspace Owner) sign in on `/`.
2. **Private admin console** (`/admin`) uses a separate account with password + TOTP and
   single-use recovery codes. It is initialized only from the server CLI.

Both store only Argon2id hashes. There is **no universal/master password** and no endpoint
can reveal an existing password.

## 1. Normal password recovery (email)

1. On `/`, click **Forgot password?** and enter the account email.
2. The API always returns the same generic message, whether or not the email exists.
3. If email delivery (`GENESIS_EMAIL_DELIVERY=smtp`) is configured, a one-time link is sent.
   Tokens are random (32 bytes), stored only as SHA-256 hashes, expire after
   `GENESIS_PASSWORD_RESET_TTL_MINUTES` (default 30) and are invalidated on use.
4. Opening the link lets the user choose a new password (12–128 characters).
   All sessions and other reset tokens are revoked, and a notification email is sent.

Protections: per-client rate limits on recovery requests (Redis-shared when
`GENESIS_REDIS_URL` is set), one active token per account, generic responses, audit events
(`auth.password_reset_requested`, `auth.password_reset`), and TLS-only cookies in production.

If SMTP is disabled, the sign-in page reports that email delivery is not configured and the
administrator recovers the account from the server or the admin console (sections 2 and 3).

## 2. Owner or user recovery from the server (no SMTP needed)

Run on the server as the `genesis` user. The command asks for the new password twice with
hidden input, never prints it and never stores it in plain text. It selects the exact account
and asks for explicit `RESET` confirmation.

```bash
cd /opt/genesis/backend
# Workspace Owner (the single role=owner account):
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-owner
# If more than one owner exists, choose one explicitly:
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-owner --email owner@example.com
# Any workspace account:
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env reset-user --email user@example.com
```

What the command does:

- Runs pending migrations unless `--skip-migrations` is passed.
- Replaces the password hash with Argon2id.
- Revokes every active session and every pending reset/verification token for that account.
- Sets `must_change_password=true`: after signing in with the reset password, all data
  endpoints stay blocked (`password_change_required`) until the account chooses a new
  password in the **Choose a new password** screen.
- Writes an audit event `auth.password_reset_server` with the operator label and session count.

It does **not** touch the admin console account (use `recover` for that) and does not grant
access to any other account.

## 3. Password reset started from `/admin`

1. Sign in to `/admin` (password + TOTP/recovery code).
2. Open **Usuarios**, search the account and click **Restablecer contraseña**.
3. Enter a reason and confirm. Genesis revokes all sessions of that account, creates a
   single-use reset token and forces a password change.
4. If SMTP is configured and working, the link is emailed and never returned to the browser.
   If email is not configured or fails, the one-time link is shown once to the authenticated
   admin (copy it; it is not stored in plain text and is never logged).
5. The user opens the link, chooses a new password and signs in. Existing passwords are
   never displayed. Every step is recorded in the admin audit trail
   (`admin.user_password_reset`, `admin.password_reset_link`).

## 4. Admin console recovery

If the admin password, TOTP device or recovery codes are lost:

```bash
cd /opt/genesis/backend
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env recover
```

This replaces the admin password, TOTP secret and recovery codes and revokes every admin
session. It does not touch workspace users. Keep `/var/lib/genesis/admin.key` in backups;
without it the encrypted TOTP secret cannot be decrypted (run `recover` if lost).

## 5. Email (SMTP) configuration

Set in `/etc/genesis/genesis.env` (never commit these values):

```bash
GENESIS_EMAIL_DELIVERY=smtp
GENESIS_SMTP_HOST=smtp.example.com
GENESIS_SMTP_PORT=587
GENESIS_SMTP_STARTTLS=true
GENESIS_SMTP_USERNAME=...
GENESIS_SMTP_PASSWORD=...
GENESIS_SMTP_FROM=Genesis <no-reply@example.com>
```

Then restart `genesis-api genesis-worker` and verify:

```bash
cd /opt/genesis/backend
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env smtp-check
```

Production Readiness reports SMTP as a warning until a real test email is accepted from
**Sistema → Probar envío SMTP**. Login/recipient addresses are not logged with tokens;
the logging filter redacts `token=`, `password=`, `gcg_...` values and otpauth URIs.

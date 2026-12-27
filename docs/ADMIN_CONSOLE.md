# GCG Genesis — Private owner admin console (`/admin`)

**URL:** `https://genesis-gcg.duckdns.org/admin`

The admin console is a private operations console for the owner of Genesis. It is completely
separate from normal workspace accounts (registration/login of `/`). It does not use the
`gcg_session` user cookie, is never linked from the user interface, and cannot be reached by
modifying frontend requests: every endpoint checks its own admin session in the backend.

## 1. Independent authentication

- One `admin_accounts` row, created only from the server CLI. There is no default account, no
  default password and no secret in the repository.
- Password: Argon2id hash (`password_hash`). Minimum 12 characters with at least three character
  classes (validated by the CLI).
- Second factor: TOTP (RFC 6238, SHA-1, 30 s, 6 digits) **mandatory** for password login. A TOTP
  code can be used only once (`totp_last_used_step` replay protection; one step of clock skew
  accepted).
- Ten single-use recovery codes, printed once by the CLI. Only their SHA-256 hashes are stored
  (`admin_accounts.recovery_codes`); each code can be used once.
- The TOTP secret is stored encrypted (Fernet) with the admin key file
  (`GENESIS_ADMIN_KEY_FILE`, default `/var/lib/genesis/admin.key`, mode `0600`). The key is not
  in the database or Git.
- Separate session cookie `gcg_admin_session`: `HttpOnly`, `SameSite=Strict`, `Secure` when
  `GENESIS_COOKIE_SECURE=true`; separate CSRF token (`X-CSRF-Token`); idle expiry
  (`GENESIS_ADMIN_SESSION_IDLE_MINUTES`, default 30) and maximum lifetime
  (`GENESIS_ADMIN_SESSION_TTL_HOURS`, default 8); sessions can be revoked one by one or all at once.
- Persistent lockout in the database after `GENESIS_ADMIN_MAX_FAILED_ATTEMPTS` (default 5)
  failures for `GENESIS_ADMIN_LOCKOUT_MINUTES` (default 15), plus an in-memory per-IP throttle.
- HTTPS is required whenever `GENESIS_ENVIRONMENT=production` or `GENESIS_COOKIE_SECURE=true`:
  `/api/v1/admin/console/*` returns `403 https_required` over plain HTTP. Caddy terminates TLS
  and forwards to `127.0.0.1:8090` with `X-Forwarded-Proto: https`.
- Every admin action is recorded in `admin_security_events` (logins, failed attempts, lockouts,
  session revocations, user suspensions/reactivations, integrity checks, test emails).
- Error messages are generic for invalid credentials; no password, TOTP secret, recovery code or
  cookie is written to logs or returned by the API.

## 2. First-time initialization (on the server over SSH)

Run as the `genesis` user from the backend folder, **after deploying the new code and running
migrations** (`systemctl restart genesis-api` runs `alembic upgrade head` automatically through
`ExecStartPre`, or run the migration manually first):

```bash
cd /opt/genesis/backend
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init
```

The command:

1. Runs Alembic migrations (unless `--skip-migrations` is passed).
2. Asks for a new admin password twice with hidden input.
3. Generates the TOTP secret and the otpauth URI.
4. Generates 10 recovery codes.
5. Stores only the Argon2id hash, the encrypted TOTP secret and hashed recovery codes.
6. Prints the TOTP secret, `otpauth://` URI and recovery codes **once**.
7. Refuses to run again once the admin exists (`admin_already_initialized`). The initialization
   procedure is therefore disabled after completion.

Then:

1. Add the TOTP secret (or URI) to your authenticator app.
2. Store the recovery codes offline (password manager or printed paper).
3. Open `https://genesis-gcg.duckdns.org/admin`, enter the admin password and a 6-digit TOTP code.
4. Check `GET /api/v1/admin/console/auth/state` returns `initialized: true` (or reload `/admin`).

Check state without changing anything:

```bash
cd /opt/genesis/backend
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env status
```

## 3. Recover access (lost password, lost TOTP device, lost recovery codes)

Recovery requires shell access to the server (SSH). It never touches workspace users or data.

```bash
cd /opt/genesis/backend
sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env recover
```

Type `RECOVER` to confirm, then enter a new admin password twice. The command:

- replaces the password hash, TOTP secret and all recovery codes;
- revokes every active admin session;
- prints the new TOTP secret, URI and recovery codes once.

Then re-enroll the authenticator and sign in again.

If the admin key file is lost or corrupted, the API returns `admin_key_missing` /
`admin_key_invalid`; run the `recover` command — it creates a new key file (mode `0600`) and
new encrypted TOTP secret. Keep `/var/lib/genesis/admin.key` in your server backups: without it
the stored TOTP secret cannot be decrypted and recovery is required.

## 4. Console sections

| Section | What it shows / does |
| --- | --- |
| **Overview** | Version, environment, API uptime, public URL, API/database/migrations/worker/Caddy/HTTPS status, user/worker/training counts, Production Readiness summary, important alerts. |
| **Production Readiness** | Every production check with status, meaning, why it matters, what is missing, how to fix it and exact commands; step-by-step setup guides (admin, HTTPS/Caddy, Google Drive, SMTP, workers/agents, backups, recovery). See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md). |
| **Usuarios** | Total/active/suspended counts, search, recent registrations, role, email verification, active sessions count, last login. Suspend (requires reason + confirmation; revokes sessions and blocks login) and reactivate. Audited. No passwords or tokens shown. |
| **Infraestructura** | API, PostgreSQL, migrations, Caddy, worker service, HTTPS connectivity; host CPU/RAM/disk/GPU (when available); registered workers and compute agents; queued/running/completed/failed tasks. |
| **Modelos y entrenamiento** | Registered models and versions, running/queued/failed/completed trainings, remote jobs, available workers, recent training history with progress, loss and errors. |
| **Sistema** | Non-secret operational configuration (secrets only as configured yes/no), services and integrations status, filtered API logs (secrets redacted), real SMTP test email. |
| **Seguridad** | Active admin sessions with IP/user-agent and revoke controls, failed attempts (24 h and accumulated), lockout state, security configuration, administrative audit events. |
| **Mantenimiento** | Update check against GitHub Releases (only backend releases are compared with the API version; `agent-v*` tags are reported as a separate Compute Agent component), backup list and age, encrypted backup status, artifact count/size, read-only integrity verification of database + artifact SHA-256 checksums, exact maintenance/recovery commands. |

## Password recovery from the console

Open **Usuarios → Restablecer contraseña** to start a reset for any workspace account,
including the Owner. Genesis revokes active sessions, creates a single-use expiring link and
forces a password change at the next sign-in. If SMTP is configured the link is emailed; if
not, the link is shown once to the authenticated admin. Existing passwords are never shown or
set by the admin. Full procedure: [RECOVERY.md](RECOVERY.md).

Dangerous actions (deleting data, restoring backups, restarting services) are **not** executed
from the console. They require SSH, explicit confirmation and the commands documented in
[DEPLOYMENT.md](DEPLOYMENT.md). User suspension requires a reason and explicit confirmation.

## 5. Security notes and remaining risks

- The admin console is protected by its own backend authorization; hiding UI elements is never
  used as a security control.
- No admin endpoint accepts a workspace session. Verified in
  `backend/tests/test_admin_console.py` (anonymous → 401, normal workspace owner → 401, CSRF
  missing → 403, HTTP when HTTPS is required → 403, lockout after repeated failures, TOTP replay
  rejected, recovery code single-use, idle expiry and revocation).
- Remaining (documented, not implemented): shared rate-limit storage for multiple API processes
  (F7), full penetration test on the live VPS, automatic alerting to email on lockouts.
- Never reuse the admin password anywhere else. Never commit the TOTP secret, recovery codes,
  `/etc/genesis/genesis.env` or `/var/lib/genesis/admin.key`.

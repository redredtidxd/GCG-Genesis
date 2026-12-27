# GCG Genesis M5 — Secret and repository audit

**Date:** 2026-12-26  
**Repository:** `https://github.com/redredtidxd/GCG-Genesis` (public)  
**Scope:** working tree and complete Git history reachable from all branches, plus `.gitignore`, examples, installer, Docker files, docs and workflows.  
**Method:** `git log --all --name-only`, `git ls-files`, `git grep` over every reachable commit, and pattern scans for credentials, keys, tokens, private keys, connection strings, personal paths and VPS identifiers.

## Result

**No real secrets or private VPS data were found in the committed files or in the Git history of this repository.**

| Check | Result |
| --- | --- |
| Tracked `.env` files | None. Only `backend/.env.example` and `deploy/.env.production.example` exist, with placeholder values. |
| Passwords / DB credentials | No real values. Installer generates a random PostgreSQL password at runtime and stores it only in `/etc/genesis/genesis.env`. Examples use `CHANGE_ME_STRONG_PASSWORD` / `cambia-esta-clave-fuerte`. |
| API keys, OAuth client secrets, JWT secrets | None committed. Google OAuth values are now read from server environment variables and are empty in examples. |
| SMTP credentials | Empty placeholders only. |
| Private keys / certificates | None (`BEGIN ... PRIVATE KEY` scan found no match in history). |
| Real database files / logs / backups | None tracked; `*.db`, `*.sqlite3`, `*.log`, `backend/data/` and `backups` patterns are ignored. |
| VPS identifiers and hostnames | No matches for the production IP, hostname or personal paths in committed files. |
| GitHub Actions workflows | None in the repository. |
| Docker files | Placeholder passwords only, injected from `deploy/.env` at runtime. |
| Root text files present locally | `Nuevo Documento de texto*.txt` are untracked and covered by `.gitignore`; they are not part of the repository. |

## Rules verified

- `/etc/genesis/genesis.env` is created on the server with `root:genesis` ownership and mode `640`; it is never committed or copied by the repository.
- `.env`, `.env.local`, `backend/.env` are ignored by `.gitignore`.
- Example configuration files use fictitious values only.
- No history rewrite or file deletion was needed or performed.
- No secret value is reproduced in this report or in the interface.

## Corrections and hardening added in M5

- Server hardware, diagnostics, security audit and user administration are protected at the API level with the new role permission matrix (`app/core/permissions.py`): anonymous → 401, regular user → 403, admin/owner allowed. User management is owner-only.
- The public `/health` payload no longer exposes the database dialect; `/status` returns only availability, service name and public version.
- New admin-only `/system/security` diagnosis reports HTTPS, Secure cookie consistency, API docs exposure, admin endpoint protection, sensitive data exposure, production configuration and session/CSRF controls. A deployment using HTTP is marked **not fully secure** and shows a clear warning.
- Google Drive OAuth tokens are encrypted at rest with Fernet (key derived from `GENESIS_INTEGRATION_ENCRYPTION_KEY`). OAuth state is stored hashed, single-use and expires after 10 minutes; PKCE S256 is used; scope is minimal `drive.file`.
- Installer creates `GENESIS_INTEGRATION_ENCRYPTION_KEY` when missing, keeps `GENESIS_EXPOSE_DOCS=false`, keeps `GENESIS_COOKIE_SECURE=false` while the install is HTTP-only, and preserves the existing environment file and database on re-run.
- Account export excludes OAuth tokens and includes only Drive import metadata.

## Recommendations for the operator

1. If a real secret is ever pasted into a commit, treat it as compromised, rotate it, and remove it from history only with explicit authorization. Do not assume a force-push removes existing forks or caches.
2. Keep the GitHub repository public only while it contains no real credentials; enable GitHub secret scanning and push protection as an extra control.
3. Use a VPN or HTTPS before entering real credentials into the HTTP/IP deployment. Set `GENESIS_COOKIE_SECURE=true` and `GENESIS_ALLOW_INSECURE_HTTP=false` only after HTTPS works.
4. Restrict `/etc/genesis/genesis.env` and PostgreSQL access to the server; back it up encrypted.

---

# Security, privacy and hardening audit — 2026-12-27

**Scope:** backend API, frontend, desktop/Compute Agent integration, database models, migrations,
deployment scripts, CI workflows, tracked files and Git history. **Method:** source review of
all route modules and core middleware, owner-scoping review of services, targeted API tests,
full backend test suite and production frontend build. No production server or database was
accessed or modified.

## Findings and status

| ID | Severity | Component | Finding | Status |
| --- | --- | --- | --- | --- |
| F1 | High | `GET /training/capabilities` | Any signed-in user received the hosting server's real CPU/GPU/PyTorch/CUDA detection in `hardware`, `torch_installed` and `cuda_available`. Operators that has hidden `/system/hardware` but not this endpoint. | **Fixed.** Non-admin users receive `hardware: null` and `null` runtime flags, plus a note; admins/owner keep the operator view. Frontend already reads hardware only from the user's own workers. Test: `test_regular_user_training_capabilities_hide_host_hardware`. |
| F2 | High | `POST /imports/scan` | Any signed-in user could pass an arbitrary server `source_path` and scan/preview files outside the configured import directory. | **Fixed.** Regular users may only scan `GENESIS_UNEXUS_SOURCE_DIR` or paths inside it; when a root is configured, supplied paths must stay inside it for everyone. Arbitrary paths without a configured root are operator (admin/owner) only. Test: `test_source_scan_rejects_arbitrary_paths_for_regular_users`. |
| F3 | Medium | WebSocket `/ws/events` | Session-cookie WebSocket handshake did not validate the `Origin` header (cross-site WebSocket hijacking hardening). | **Fixed.** Handshake closes with 4403 unless the Origin is an allowed origin or the same host as `Host`. Test: `test_websocket_rejects_cross_site_origin`. |
| F4 | Medium | Served frontend | Security headers covered JSON API responses but not the built single-page app (no CSP for HTML/assets). | **Fixed.** Added a restrictive CSP for non-API responses (`default-src 'self'`, `script-src 'self'`, no inline scripts, `frame-ancestors 'none'`, `object-src 'none'`). Asserted in `test_built_frontend_is_served_with_spa_fallback_and_safe_api_404`. Verified against the built `index.html` (external module script only). |
| F5 | Low | Docker deployment | `uvicorn --forwarded-allow-ips='*'` trusted `X-Forwarded-For` from any peer, allowing IP spoofing of audit/throttle keys when the container port is exposed directly. | **Fixed.** Default changed to `127.0.0.1`; override only when a trusted local proxy is used. |
| F6 | Medium | Multi-tenant model | Resources are isolated per account (`owner_id`), but there are **no organizations, teams, memberships, invitations or project sharing**. The prompt's organization roles cannot be selected because no organization model exists. | **Not implemented; documented as remaining.** Account-level isolation is enforced and tested; organization-level tenancy needs a dedicated schema/API/UI release. |
| F7 | Medium | Authentication | No multi-factor authentication, no suspicious-login email notification, and rate limiting is in-memory per API process (single-process deployment). Registration still discloses whether an email is already registered (login and password reset do not). | **Open / documented.** Requires shared rate-limit storage and email delivery; not changed to avoid breaking current account flows. |
| F8 | Low | Frontend UX | Simple/Advanced interface modes and workspace-type setup (personal, freelancer, small business, enterprise) are not implemented. Current onboarding uses the guided tutorial, first-run checklist, contextual help and InfoTips. | **Open / documented.** |
| F9 | Low | Deployment automation | Installer supports only the current HTTP/IP mode; HTTPS/Nginx setup is manual and not executed here. | **Prepared, not applied.** Added `deploy/nginx/genesis.conf.example` and exact steps in `docs/DEPLOYMENT.md`; no DNS, certificate or firewall change was made. |
| F10 | Info | Infra / VPS | The live Hetzner VPS could not be inspected from this workspace (no SSH access configured here). SSH, firewall, systemd hardening and PostgreSQL exposure must be verified on the server with the commands in `docs/DEPLOYMENT.md`. | **Not verified; commands documented.** |
| F11 | Info | Google Drive | OAuth flow, PKCE S256, hashed single-use state, encrypted tokens and disconnection were verified with mocked Google endpoints only. Real consent requires the final HTTPS domain and Google Cloud credentials. | **Prepared; not claimed operational.** |
| F12 | Info | Supply chain | No automated dependency vulnerability scan or SBOM tooling is configured in this environment. Lockfiles exist (`backend/uv.lock`, `frontend/package-lock.json`), npm and pip installs passed. | **Open / documented.** |

## Verified controls (evidence)

- **Server hardware privacy:** `/system/hardware`, `/system/diagnostics`, `/system/security` and
  `/imports/source` require admin/owner; anonymous gets 401 and a regular user gets 403. The
  public `/health` and `/status` payloads contain only availability and the public version.
  `/training/capabilities` no longer discloses host details to regular users. The Setup & System
  page shows browser-reported hints and the user's own Workers/GPU Watcher environments only.
- **Authentication:** Argon2id password hashing, 12+ character passwords, hashed session/reset/
  verification tokens, single-use expiring reset/verification tokens, HttpOnly + SameSite=Lax
  cookies (Secure when configured), CSRF token + Origin enforcement on state changes, session
  listing, single-session and all-other-sessions revocation, password change revoking other
  sessions, data export and password-confirmed account deletion. Login and password-reset
  responses do not enumerate accounts.
- **Isolation:** Projects, models, datasets, tokenizers, pipeline runs, training/evaluation jobs,
  checkpoints, experiments, workers, remote jobs, compute environments, imports, Google Drive
  connections/imports, notifications and audit events are queried by the signed-in `owner_id`;
  cross-account access returns 404. Existing tests cover each area; the hardening suite adds
  explicit cross-account project/model/audit checks.
- **Files and artifacts:** Content-addressed storage keys are SHA-256 based and cannot escape the
  artifact root; source archives reject absolute paths, `..`, symlinks, encryption, duplicate
  entries, oversized members and high compression ratios; uploads enforce byte/record limits;
  tokenizer export and account export are owner-scoped; no endpoint serves private model weights
  or checkpoints anonymously.
- **Desktop/agent:** Pairing uses one-time expiring codes, worker tokens are stored hashed,
  revocation invalidates them, jobs are allowlisted with validated payloads/results, and release
  downloads verify presence and SHA-256. The new Download Desktop App page tells users what is
  and is not shared and how to disconnect/revoke.
- **Google Drive:** `drive.file` scope only, PKCE S256, hashed single-use state with expiry,
  encrypted tokens at rest, HTTP deployments are refused, disconnect revokes and removes stored
  tokens, and tokens are never returned to the browser.
- **Errors/logs:** Consistent error envelope, no stack traces to clients, request IDs, generic
  500 message; security headers on API (`nosniff`, `DENY`, `no-referrer`, CSP, Permissions-Policy).
- **Git/secret scan:** No `.env`, private key, database dump, model weight or real credential is
  tracked or present in reachable history. `.gitignore` excludes env files, local data, build
  outputs and DB files. No commit/push/deploy was performed for this audit.

## Remaining risks to accept or fix before external customers

1. Organization/team tenancy and granular roles (F6) are not available; accounts are isolated
   workspaces. Do not present Genesis as multi-organization until this is implemented.
2. MFA, suspicious-login notifications, shared rate-limit storage (F7).
3. HTTPS is required before real credentials on public networks; current IP deployment stays
   flagged "not fully secure" (F9). Google Drive stays unavailable until HTTPS + Google
   credentials exist (F11).
4. Server-level checks (SSH, firewall, service users, PostgreSQL listening address, file
   permissions, backup encryption/restore drill) must be run on the VPS (F10).
5. Dependency vulnerability scanning/SBOM and CI security checks (F12).
6. Simple/Advanced modes and workspace templates (F8).

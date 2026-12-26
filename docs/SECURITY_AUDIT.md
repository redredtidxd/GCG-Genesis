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

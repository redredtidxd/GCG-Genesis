# Genesis v0.9.1 — Privacy and data handling

This document describes what GCG Genesis stores and sends. It is a technical
description, not a legal opinion or a compliance certification.

## What Genesis collects and stores

| Data | Where | Why |
| --- | --- | --- |
| Account name, email, Argon2id password hash, role | Database `users` | Authentication |
| Email verification/login timestamps, session metadata (IP, user agent, last seen) | Database `users`, `user_sessions` | Security and session management |
| SHA-256 hashes of session, CSRF, reset, verification, and agent tokens | Database | Revocation and one-time use without storing raw secrets |
| Projects, models, architecture versions, tokenizer versions, dataset metadata and source files | Database + `GENESIS_ARTIFACT_ROOT` | Platform workspaces |
| Pipeline artifacts, training jobs, metrics, errors, checkpoints | Database + artifact store | Reproducible training |
| Workers, enrollment metadata, hardware capabilities, GPU telemetry timestamps | Database | Scheduling and monitoring |
| Compute environments and GPU snapshots reported by agents | Database | GPU Watcher |
| Google Drive connection: Google email, encrypted OAuth tokens, granted scope, import records | Database | Read-only Drive browse and import when you connect Google Drive |
| Compute Agent release metadata, artifact checksums, and installed release files | Database and configured agent distribution directory | Serving verified official agent downloads |
| Import records, provenance, compatibility reports | Database | Traceability |
| Audit events (auth and admin actions) | Database | Security review |
| Tutorial progress (completed lessons) | Database | Learning workflow |

Secrets (raw passwords, raw tokens, SMTP password) are not stored in plain text in the
database. SMTP credentials are configuration in the environment file, not in the database.

## Hardware categories and privacy

Genesis keeps three hardware categories separate and never presents one as another:

1. **Hosting-server hardware** (the Genesis VPS): only admin/owner can read it through the
   operator endpoints (`/system/hardware`, `/system/diagnostics`, `/system/security`). Regular
   users never receive server CPU, RAM, disk, OS, kernel, PyTorch, CUDA or GPU details from any
   backend response, including `/training/capabilities`. The Setup & System page shows regular
   users only browser-reported hints (platform, logical threads, approximate memory) and compute
   they connected to their own account, with a link to connect a computer.
2. **Local computer hardware:** reported only by an official agent the user installs and pairs.
3. **Remote worker / compute environment hardware:** reported by an authorized worker or GPU
   Watcher agent and visible only to its owning account.

## Where data is stored and who can access it

- Database and artifact root are on the Genesis server or mounted storage you control.
- Every project, model, dataset, tokenizer, job, checkpoint, worker, compute environment,
  and import is scoped to the owning account. Another account receives **404**.
- The first account is the workspace owner. Later accounts are `member` accounts with
  isolated data. The schema has a `role` field as a basis for future organizations/roles.
- Operators with server/database/artifact access can read all stored data. Protect the
  server, environment file, database, backups, and artifact storage accordingly.

## What is sent to external services

Genesis itself does not send analytics or data to GCG.

- **Google Drive (optional, read-only):** Genesis requests only
  `https://www.googleapis.com/auth/drive.readonly` (no write, sharing, openid, or email
  scopes). It lists folders/files and downloads only files you explicitly select for import
  into your Genesis account or for a paired agent you control. Access and refresh tokens are
  encrypted at rest with `GENESIS_INTEGRATION_ENCRYPTION_KEY`; disconnecting revokes and
  deletes them. Drive data is never sold, shared with other Genesis users, or used for
  advertising. Genesis does not edit, upload, share, or delete Drive files.
- **Google Colab agent (official, user-initiated):** the notebook you run sends agent
  version, runtime status, workload declaration, GPU name, memory total/used, and GPU
  utilization to the Genesis URL you configure. It does not send prompts, checkpoints,
  Google credentials, or cookies to Genesis. If you explicitly select a dataset stored in
  your Genesis account, the paired agent can download that one dataset version into the
  runtime using its short-lived bearer token. The agent does not receive training jobs and
  cannot write to Google Drive.
- **Google Drive account identity:** the connected account email is read from Drive's about
  endpoint with the same read-only scope so the UI can show which account is linked.
- **Workers:** a worker exchanges heartbeats, capabilities, job state, and checkpoint
  metadata with the API, and uses the configured database/artifact storage. Jobs run
  where the worker runs; dataset and checkpoint bytes are read from shared storage, not
  uploaded to a third party.
- **Compute Agent (M5.1):** the standalone agent sends only its version, real hardware and
  runtime reports, and the owner-authorized isolated job state, progress, and result data to
  the configured Genesis URL. It does not send files, personal data, credentials, commands,
  or datasets.
- **SMTP provider:** your configured mail server receives the recipient email, subject,
  and recovery/verification link body. Nothing else is sent by Genesis.
- **Reverse proxy / hosting provider:** normal network metadata (IP, TLS) is processed by
  your chosen provider.

## Datasets, checkpoints, logs, and exports

- Original uploaded dataset files are kept as content-addressed artifacts and are never
  modified by the pipeline. Pipeline artifacts are immutable JSONL files.
- Checkpoints are verified archives with SHA-256 checksums. They are stored in the
  artifact store until deleted or removed by retention policies (pinning protects them).
- The desktop app / Compute Agent explains in its UI and on the Download Desktop App page what it
  shares (paired hardware, heartbeats, isolated probe progress/results), that it never reads
  personal files, history, passwords or credentials, cannot run arbitrary commands, and never
  enables Windows auto-start without consent. Users can pause/stop/disconnect or uninstall it,
  and revoke the worker in Genesis at any time.
- Exports (`GET /api/v1/auth/account/export`) are owner-scoped JSON generated on request.
  They exclude password hashes, token hashes, CSRF secrets, and artifact file bytes.
- Application logs contain error codes and job metadata; they do not log passwords,
  session cookies, raw tokens, or SMTP passwords.

## Retention and deletion

- Data remains until the owner deletes resources, deletes the account, or the operator
  removes backups and server data.
- Account deletion requires the current password and explicit confirmation. It deletes
  the account, sessions, projects, models, datasets, tokenizers, pipeline runs, jobs,
  checkpoints, experiments, evaluations, compute environments, workers, imports, and
  unreferenced artifact files. If the owner is deleted, the oldest remaining account is
  promoted to owner.
- Deleting a checkpoint removes its archive unless it is pinned or in use by an active
  resumed job.
- Backups are created only when the operator runs the backup tool. Retention of backups
  is entirely the operator's policy. Backups are not encrypted unless the operator sets
  `GENESIS_BACKUP_ENCRYPTION_KEY`; protect backup files accordingly.

## How to delete or export your data

1. Settings → Data and account → **Download my data** (owner-scoped JSON export).
2. To delete: Settings → Data and account → **Delete account**, enter your password and
   confirm. Deletion signs out all sessions immediately.
3. Google Drive: Google Drive page → **Disconnect** (revokes tokens with Google and removes the
   stored connection). Previously imported files stay in your Genesis account until deleted.
4. Operators should delete backups separately according to their policy.

## Legal pages

The public SPA routes `/privacy` and `/terms` contain the user-facing Privacy Policy and Terms
of Service. Legal entity details, contact email, jurisdiction, and final retention periods are
marked as pending confirmation before publication.

## What is not claimed

Genesis does not claim GDPR, HIPAA, SOC 2, or other legal compliance or certification.
Use it with real personal or sensitive data only after your own assessment, access
controls, HTTPS, backups, and retention policy are in place.

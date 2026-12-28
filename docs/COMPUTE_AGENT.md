# Genesis Compute Agent

## Publishing verified packages on the server

Run once after installing or updating:

```bash
sudo bash /opt/genesis/deploy/scripts/publish-agent-dist.sh
```

The script reads `agent/release.json`, copies the artifacts present in `agent/dist` (and
downloads the official Linux CI artifacts from the `agent-vX.Y.Z` GitHub release when they are
missing locally) into `GENESIS_AGENT_DIST_DIR` (default `/var/lib/genesis/agent-dist`), computes
SHA-256 for every file and writes `SHA256SUMS`. Production Readiness `agents` turns `ok` only
when every manifest artifact exists with its hash; partial packages are a warning. The download
page shows size and SHA-256 for each package; verify with `sha256sum <file>` after download.

Remote workers/agents must use `https://genesis-gcg.duckdns.org` (the public HTTPS domain),
never the raw IP over HTTP: TrustedHost rejects unknown hosts and the worker token must not
travel in clear text. (M5.1)

## Overview

Genesis Compute Agent is a standalone desktop agent that runs on a computer you own. It does
not require the full Genesis application or PostgreSQL to be installed on that computer.

The agent connects to a Genesis server using a URL and a single-use pairing code, reports real
hardware and runtime data, and runs only the owner-authorized isolated jobs that the owner sends
from Genesis. It also ships official binaries for Windows and Linux; the backend can serve the
release catalog and verified downloads.

## What the agent does and does not do

The agent can:

- Pair with a registered worker using a one-time, expiring pairing code.
- Report real CPU, RAM, disk, GPU, driver, CUDA, PyTorch, and runtime information.
- Claim and complete owner-authorized isolated jobs.
- Show connection, hardware, active jobs, job history, resource usage, and logs in a desktop
  window.
- Run in background mode, but only when the user chooses it.
- Check for, download, and verify updates from the configured Genesis server.
- Disconnect or stop, and cancel jobs when the owner requests it.

The agent cannot:

- Install or require Genesis, PostgreSQL, or the backend on its own machine.
- Run arbitrary commands or access personal files during job execution.
- Start on its own with Windows (the installer writes no auto-start entry).
- Execute an update that has not been verified.
- Assume CUDA or a GPU before CUDA is verified with PyTorch.

## Requirements

- At least 4 GB of RAM and 300 MB of free disk space for the agent and its isolated job
  workspace.
- A Windows 10/11 x64 or Linux x86_64 machine for the matching official package.
- A Genesis URL. HTTPS is required in production; plain HTTP is allowed only for localhost or
  when the user explicitly enables trusted local-network HTTP.
- An optional Python installation with PyTorch for PyTorch/CUDA verification and training
  probes. CPU-only jobs work without it.

## Release artifacts

The release manifest is `agent/release.json`. Release version `1.0.0`, tag
`agent-v1.0.0`, protocol version `1`, and minimum Genesis version `0.9.0`.

| Key | File | Platform | Kind | Packaging |
| --- | --- | --- | --- | --- |
| `windows-x64-installer` | `GenesisComputeAgent-1.0.0-windows-x64-setup.exe` | Windows 10/11 x64 | installer | Inno Setup, per-user install |
| `windows-x64-zip` | `GenesisComputeAgent-1.0.0-windows-x64-portable.zip` | Windows 10/11 x64 | portable | ZIP |
| `linux-amd64-deb` | `GenesisComputeAgent-1.0.0-linux-amd64.deb` | Linux x86_64 | package | Debian/Ubuntu package |
| `linux-amd64-tar` | `GenesisComputeAgent-1.0.0-linux-amd64-portable.tar.gz` | Linux x86_64 | portable | tarball |

Release automation lives in `.github/workflows/agent-release.yml`. Pushing a tag `agent-v*` runs
the Windows and Linux build jobs, smoke-tests the binaries and packages, generates
`SHA256SUMS.txt`, `agent-release-metadata.json`, and `RELEASE_NOTES.md`, and publishes a GitHub
Release. The release workflow can also be dispatched manually; publishing only happens for a
tag push or an explicit dispatch from an `agent-v*` tag ref.

The backend reads the same manifest through `backend/app/services/agent_release_service.py`.
Each asset is available only when its file exists in the configured agent distribution directory.
Downloads set the `X-Checksum-SHA256` and `X-Agent-Artifact` headers.

## Building artifacts locally

Requirements for local Windows builds: Python with PyInstaller 6.22.2 and Inno Setup 6.
Requirements for local Linux builds: Python with PyInstaller 6.22.2 and `dpkg-deb`.

```bash
# Windows: installer and portable ZIP
python agent/build_agent.py

# Linux: .deb and portable tarball
python agent/build_agent.py --target linux

# Generate release checksums, metadata, and notes from a distribution directory
python agent/release_metadata.py --dist agent/dist --output agent/dist/release
```

`agent/build/` and `agent/dist/` are gitignored. `agent/release.json` and
`agent/build_agent.py` are source files.

## Install

### Windows installer

1. Download `GenesisComputeAgent-1.0.0-windows-x64-setup.exe` and verify its SHA-256.
2. Run the `.exe` and follow the installer prompts.
3. The installer installs per user, without administrator rights, and does not add a
   Windows auto-start entry. A desktop shortcut is optional.

### Windows portable ZIP

1. Download `GenesisComputeAgent-1.0.0-windows-x64-portable.zip`, verify its SHA-256.
2. Extract to a folder you control.
3. Run `GenesisComputeAgent.exe`.

### Linux .deb

1. Download `GenesisComputeAgent-1.0.0-linux-amd64.deb`, verify its SHA-256.
2. Install with: `sudo apt install ./GenesisComputeAgent-1.0.0-linux-amd64.deb`.
3. Run `genesis-compute-agent` from the application menu or a terminal.

### Linux portable tarball

1. Download `GenesisComputeAgent-1.0.0-linux-amd64-portable.tar.gz`, verify its SHA-256.
2. Extract with: `tar -xzf GenesisComputeAgent-1.0.0-linux-amd64-portable.tar.gz`.
3. Run `./GenesisComputeAgent/GenesisComputeAgent`.

## Pairing with Genesis

Genesis Compute Agent pairs only with a Workers pairing code from **Workers → Add Worker**
(`gcg_wkr_enroll_...`). It does not accept GPU Watcher pairing codes (`gcg_pair_...`). GPU Watcher
monitoring uses its own agent (`agent/gpu_watcher_agent.py` or the Colab notebook) and a code from
**GPU Watcher → Add environment**. Do not mix the two codes.

Use the Workers page in the Genesis UI:

1. Open **Workers**.
2. Choose **Add Worker** (or **Connect an External Computer** for the full flow).
3. Fill in the worker identity: name, optional description, environment, and optional tags.
4. Generate a single-use pairing code. The code is shown once and expires automatically (10
   minutes by default).
5. On the target computer, install the agent, open the agent window, enter the Genesis URL
   and the pairing code, then click **Connect**.
6. The agent detects hardware, enrolls with the supplied capabilities, and connects as the
   worker.

Pairing code rules:

- The code is single-use: after enrollment it cannot be reused.
- The code expires; an expired code is rejected.
- Generating a new pairing code for a pending or offline worker invalidates previous codes.
- Regenerating a code revokes the previous worker credentials.
- Raw worker tokens are never shown in the UI. The UI only shows the one-time pairing code.

## Agent window and command line

The agent window shows connection status, the Genesis URL, the linked worker, hardware and GPU
data, active jobs, job history, resource usage, and logs. Buttons include:

- **Connect**, **Disconnect**
- **Pause** / **Resume**
- **Stop**
- **Run in background** / **Stop background** (optional; the agent never starts in the
  background with Windows automatically)
- **Check updates** and **Download verified update**

Command line options for the frozen executable or `agent/run_agent.py`:

- `--version`
- `--help`
- `--detect-hardware`
- `--python-runtime <path>` to select the Python runtime used for PyTorch/CUDA probing
- `--api-url <url>` to set the saved Genesis URL
- `--pairing-code <code>` for a one-time connect
- `--run` to run without a window
- `--background` to detach into a background process
- `--stop-background`
- `--check-update` / `--download-update`
- `--allow-insecure-http` to permit plain HTTP for a non-local URL
- `--job-dir <path>` and `--job-mode <cpu|torch>` are internal job child options

## Hardware detection

Hardware is detected from real system data; missing values are reported as missing, never
invented. On Windows the agent uses registry and `GetLogicalProcessorInformationEx` data;
on Linux it reads `/proc` and platform information. GPU data comes from `nvidia-smi` or WMI
fallbacks. PyTorch/CUDA data comes from the selected Python runtime.

A Windows 11 x64 build host reported 20 logical cores, 12 physical cores, about 32.5 GB RAM,
an RTX 4060 with 8188 MB VRAM, driver version 610.88, CUDA capability 8.9, PyTorch
2.14.1+cu126, and CUDA 12.6. These values are machine-specific.

GPU availability is not assumed. A GPU is available only when CUDA is verified with PyTorch on
the selected runtime.

## Isolated jobs and limits

Only two job kinds are allowlisted:

- `hardware_test`: a bounded CPU SHA-256 benchmark. It can also run a PyTorch hardware probe
  when a PyTorch runtime is available.
- `training_smoke`: a short PyTorch training probe using the verified runtime.

Job request rules (owner -> backend -> agent):

- `duration_seconds`: integer 1..60 (hardware_test)
- `steps`: integer 1..200 (training_smoke)
- `device`: `auto`, `cpu`, or `cuda`

Agent job limits are intersected with the job limits and clamped to safe defaults:

- CPU threads: 1..8 (default 2)
- Memory: 128..4096 MB (default 1024 MB)
- Disk: 16..2048 MB (default 256 MB)
- Timeout: 1..300 s (default 60 s)

Each job gets a dedicated work directory under the agent app home, for example
`work/jobs/<job-id>`. Child processes receive a minimal environment with no Genesis token and
no user profile. Job logs are stored in the job work directory and the local agent log file.
Job work directories are removed when the job finishes or is cancelled.

Cancellation is cooperative:

- The owner can cancel a queued job.
- For a running job, the owner request sets the cancel flag; the agent stops the job and reports
  it as `cancelled`.

Results are strictly validated by the backend (`HardwareTestResult` and
`TrainingSmokeResult` schemas). A job never reports a result before the backend accepts it.

## Updates

Update checks read the release catalog from the configured Genesis server:
`GET /api/v1/agent/releases/latest`.

When a newer version exists, the agent can download the matching platform artifact:
`GET /api/v1/agent/download/{asset_key}`.

The agent verifies:

- The SHA-256 in the release manifest is 64 lowercase hex characters.
- The downloaded SHA-256 matches the manifest value.
- When the response provides `X-Checksum-SHA256`, it matches the downloaded SHA-256.
- When the response provides `X-Agent-Artifact`, it matches the expected asset filename.

Verified updates are saved in the agent updates folder. They are never executed automatically;
the user opens the downloaded installer or package manually to update.

## Backend endpoints

Worker and agent protocol (bearer worker token; no browser session or CSRF):

- `POST /api/v1/workers/enroll`
- `GET /api/v1/workers/me`
- `POST /api/v1/workers/heartbeat`
- `POST /api/v1/workers/me/rotate`
- `POST /api/v1/workers/me/offline`
- `GET /api/v1/workers/me/jobs/next`
- `POST /api/v1/workers/me/jobs/{id}/progress`
- `POST /api/v1/workers/me/jobs/{id}/result`

Owner endpoints (session + CSRF where noted):

- `GET /api/v1/workers`, `POST /api/v1/workers`
- `GET /api/v1/workers/compatibility`
- `POST /api/v1/workers/{id}/pairing-code`
- `GET /api/v1/workers/{id}`
- `GET /api/v1/workers/{id}/remote-jobs`, `POST /api/v1/workers/{id}/remote-jobs`
- `GET /api/v1/workers/{id}/remote-jobs/{jobId}`
- `POST /api/v1/workers/{id}/remote-jobs/{jobId}/cancel`
- `GET /api/v1/workers/{id}/events`
- `GET /api/v1/workers/{id}/jobs`
- `POST /api/v1/workers/{id}/rotate-credentials`
- `POST /api/v1/workers/{id}/enable`, `/disable`, `/drain`, `/revoke`
- `DELETE /api/v1/workers/{id}`

Release endpoints:

- `GET /api/v1/agent/releases/latest`
- `GET /api/v1/agent/download/{asset_key}`

## Backend configuration for the release service

- `GENESIS_AGENT_DIST_DIR`: directory with the compiled release artifacts. Default is
  `<repo>/agent/dist`.
- `GENESIS_AGENT_GITHUB_REPO`: repository slug used to build release page and download URLs.
  Default: `redredtidxd/GCG-Genesis`.
- `GENESIS_AGENT_RELEASE_TAG`: fallback tag used when the manifest has none.
  Default: `agent-v1.0.0`.

## Verification status and known limitations

Tested in this repository:

- Windows artifacts: built and smoke-tested on Windows 11 x64. Local checks covered the
  interactive installer wizard (Next/Install/Finish and optional launch) and interactive
  uninstaller flow, as well as `--version`, `--help`, `--detect-hardware`, portable ZIP
  extraction, silent installer verification, silent uninstaller verification, and the
  absence of any auto-start registry entry.
- Linux artifacts: built and smoke-tested on Ubuntu 22.04 by the GitHub Actions release
  workflow (`.github/workflows/agent-release.yml`). Checks cover `--version`, `--help`,
  `--detect-hardware`, tarball extraction, `.deb` install/remove, and a headless GUI launch
  under Xvfb. The generated release checksums matched the downloaded artifacts.
- End-to-end local run: a frozen Windows agent paired with a live local Genesis backend
  using SQLite, reported real hardware, heartbeated, executed an isolated `hardware_test`
  job, went offline gracefully, reconnected with the saved credential, rejected a reused
  pairing code, verified and saved a downloaded update without executing it, and was
  rejected after owner revocation.

Known limitations:

- Linux artifacts are built and tested in CI; they were not runtime-validated on the Windows
  build host, and real Linux hardware was not available for manual testing.
- The interactive Windows installer UI flow was exercised locally, but CI automates only the
  silent install/uninstall verification.
- Real CUDA GPU hardware was not available in the build or CI environment; CUDA remains
  unverified unless a suitable local GPU and Python runtime report it.
- macOS is not packaged or officially supported in 1.0.0. Platform hooks for configuration
  paths, hardware detection, and asset matching are prepared for a future macOS release.
- PyTorch/CUDA verification requires a Python runtime; without it, CUDA is not reported as
  available.
- Artifacts are not guaranteed byte-identical across rebuilds; always verify SHA-256 before
  running an installer or package.

For security details, see [SECURITY.md](SECURITY.md). For data handling, see
[PRIVACY.md](PRIVACY.md).

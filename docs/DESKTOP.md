# Genesis Desktop (v0.9.0)

The desktop client is in `desktop/`. It is a thin **Electron** shell around the
Genesis web interface. Electron was chosen because the existing `panelcosasservidor`
v1 already uses Electron 28/Node and the machine has Node/npm; Tauri 2 would require
downloading the Rust/Tauri toolchain and WebView build dependencies that were not
available locally. The frontend is not rewritten: the desktop app loads the same
built UI from the remote Genesis server.

## Features

- Server URL configuration, saved in the user data folder (`config.json`). Accepts
  `http://IP:8090` (the default no-domain installation) and `https://...`.
- Connection check against `/api/v1/health` (shows real version/status).
- "Open Genesis" loads the remote UI in a hardened BrowserWindow (context isolation,
  no Node integration in remote pages, external links open in the default browser).
- Optional local hardware agent: create a compute environment in GPU Watcher, copy the
  pairing code, enter it in the desktop app, and start the official Python agent
  (`agent/gpu_watcher_agent.py`, bundled in the installer). It reports real local GPU
  hardware; Python 3.9+ must be installed and on PATH. No training jobs are started.
- Logs view (in-memory session log plus log file in the user data folder).
- Clear error states and change-server/disconnect actions.

## Build and distribution

From the repository root:

```bash
cd desktop
npm install
npm run build:win        # NSIS installer + portable executable via electron-builder
```

Outputs go to `desktop/dist/`:
- `Genesis-Setup-0.9.0.exe` (NSIS installer, 73 MB)
- `Genesis-0.9.0-portable.exe` (portable single executable, 73 MB)

Built and checksummed in this delivery (Windows x64, unsigned):

```
9026fa547908b5e961173838abeb5f0af9f81515be84358174748a001d25a32b *Genesis-0.9.0-portable.exe
929537f097dcdba9c2f937bab5c1e1b93aa1d4bd1bcbdb40fbf8726f51c39a87 *Genesis-Setup-0.9.0.exe
```

`win.signAndEditExecutable` is `false` so the build can run without Windows symlink
privileges; signing and exe metadata editing stay disabled until you provide a
certificate and build with normal signing privileges.

Generate a SHA-256 manifest for distribution:

```bash
cd desktop/dist && sha256sum *.exe > SHA256SUMS.txt
```

Signing is not configured because no code-signing certificate is available. Windows
SmartScreen may warn about an unsigned build. To sign, set `CSC_LINK` and `CSC_KEY_PASSWORD`
(environment variables) before running `npm run build:win`.

There is **no public download page**. Publish the generated files and checksums on
your own release page/server, then distribute the URL.

## First use

1. Install the app (or run the portable executable).
2. Enter the Genesis server URL (`http://IP:8090` for the default no-domain installation,
   or `https://...` when TLS is configured) and select **Save and test**. Use HTTPS or a VPN
   on untrusted networks.
3. Select **Open Genesis** and sign in with your account.
4. Optional local agent: create a Colab-type compute environment in GPU Watcher, copy
   the pairing code, enter it in the local agent section, and select **Start agent**.
5. Stop the agent or close the app when finished.

## Uninstall and clean removal

- Windows Settings → Apps → Genesis → Uninstall removes the application and bundled
  agent files. The NSIS installer is configured not to keep per-user data.
- User data (server URL, logs) is stored in `%APPDATA%\GCG Genesis` and can be deleted
  manually after uninstall. The local agent token is never written to disk.

## What was verified

The Electron main/preload/renderer code can be syntax-checked without launching a
window, and the app can be packaged on this machine if Electron downloads succeed.
**Not verified in this delivery:** installing and clicking through the built Windows
installer, signing, and a real remote server login. Follow the steps above on your
computer and check the connection status and logs.

# Google Colab connection (v0.9.1)

## What is implemented

- An **authorized, user-initiated GPU Watcher agent** (`agent/gpu_watcher_agent.py`
  and `agent/colab_genesis_agent.ipynb`) for Colab.
- A **Colab compute provider** in Genesis: create environment → one-time pairing code →
  the notebook pairs → heartbeats arrive → environment shows **Connected** with the real
  GPU name, VRAM total/used, and utilization reported by `nvidia-smi` on the Colab
  runtime.
- Disconnect handling: stopping the notebook or losing the runtime stops heartbeats.
  After the heartbeat timeout (45 seconds by default) the environment becomes
  **Disconnected** and GPUs are shown as Unknown/Unavailable, never as free.
- Token security: the pairing code is one-time and short-lived; the agent keeps the
  temporary token in memory only and never stores Google credentials or cookies.
- The provider registry is extensible for other external providers.

## What is NOT implemented

**Automatic training job execution on Colab is not implemented.** Google does not
offer a public API to fully control Colab runtimes, so the agent intentionally does not
accept remote commands, download datasets, install training dependencies, or run jobs.
The Colab environment appears in GPU Watcher as monitored hardware only. For automated
remote training, use a registered Genesis worker on a Linux machine with a GPU (see
Help Center → Workers and `docs/DEPLOYMENT.md`). This limitation is also stated in the
Help Center article and in the Colab page in the UI.

## Step-by-step connection

1. Install Genesis on a server reachable from the internet over HTTPS (or a temporary
   HTTPS tunnel for testing). Colab must be able to call `/api/v1/compute/agent/*`.
2. Sign in to Genesis → **GPU Watcher** → **Add environment** → **Google Colab**.
3. Copy the one-time pairing code (10 minutes by default).
4. In your own Google account, open a new Colab notebook with a GPU runtime.
5. Upload `agent/gpu_watcher_agent.py` or open `agent/colab_genesis_agent.ipynb`.
6. Set `GENESIS_API_URL` to your Genesis URL and run the notebook cell. Enter the
   pairing code when prompted.
7. Confirm the environment shows **Connected** and the GPU appears with real VRAM.
8. Stop the cell to disconnect. Re-run with a new pairing code after token expiry
   (60 minutes default) or revocation.

## Verification performed in this delivery

The agent code was checked statically and through the backend compute-agent tests
(pair, heartbeat, stale/disconnect, GPU availability rules) using synthetic agent
payloads. **Not verified:** a real Colab runtime, a real Google account, a real GPU, and
a public HTTPS endpoint from Colab. Those require your Google account and network
access; follow the steps above and check the environment in GPU Watcher.

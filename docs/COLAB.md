# Google Colab, notebook and external GPU connections

## What is implemented

- An **authorized, user-initiated GPU Watcher agent** (`agent/gpu_watcher_agent.py`
  and `agent/colab_genesis_agent.ipynb`) for Colab, Kaggle and any GPU runtime.
- Public, repository-backed downloads served by the API so the notebook and commands in
  the UI always use the current agent:
  - `GET /api/v1/compute/agent/script/gpu_watcher_agent.py`
  - `GET /api/v1/compute/agent/notebook/colab_genesis_agent.ipynb`
- GPU Watcher provider presets in the UI:
  - Notebooks: Google Colab, Kaggle Notebooks.
  - GPU cloud: RunPod, Vast.ai, Lambda Cloud, Paperspace, Lightning AI.
  - Servers and custom: Custom / other GPU server, Remote Linux server (SSH), Local GPU (this PC).
- When an environment is created, the pairing panel shows:
  - For Colab: an **Open in Google Colab** button, the notebook download and the agent script download.
  - For Kaggle: a Kaggle link, the notebook download and the agent script download.
  - For all other providers: a ready-to-run command with the Genesis URL and pairing code,
    plus the agent script download.
- A **Colab/Kaggle compute provider** in Genesis: create environment → one-time pairing code →
  notebook cell or command pairs → heartbeats arrive → environment shows **Connected** with the
  real GPU name, VRAM total/used, and utilization reported by `nvidia-smi` on the runtime.
- Disconnect handling: stopping the notebook or losing the runtime stops heartbeats.
  After the heartbeat timeout (45 seconds by default) the environment becomes
  **Disconnected** and GPUs are shown as Unknown/Unavailable, never as free.
- Token security: the pairing code is one-time and short-lived; the agent keeps the
  temporary token in memory only and never stores Google credentials or cookies.
- The notebook cell downloads the current agent script from the Genesis URL, so it does not
  embed a stale copy.
- Optional dataset download: after pairing, the agent can list dataset versions owned by the
  Genesis account that created the environment (`GET /api/v1/compute/agent/datasets`) and
  download one version the user selects (`GET /api/v1/compute/agent/datasets/{id}/download`)
  into `./genesis_dataset/`. You can set `GENESIS_DATASET_ID` in the notebook or pass
  `--dataset dataset_id`, `dataset_id/version_id`, or a list number. Access is owner-scoped and
  uses the temporary agent bearer token.
- Google Drive stays read-only (`drive.readonly`). Datasets imported from Drive into Genesis
  Dataset Manager can be downloaded into the runtime; Genesis cannot upload results back to
  Drive, so export results manually if you need them outside the runtime.
- Rate limits: heartbeats use a separate per-token bucket. On 429 the agent honors
  `Retry-After` with progressive backoff, and stops after 8 consecutive failures instead of
  retrying forever. Workers and Compute Agent follow the same bounded backoff.

## What is NOT implemented

**Automatic training job execution on Colab or Kaggle is not implemented.** Google does not
offer a public API to fully control Colab runtimes, so the GPU Watcher agent intentionally
does not accept remote commands, install training dependencies, modify training files, or run
training jobs. Dataset download into the runtime requires an explicit user selection.
The environment appears in GPU Watcher as monitored hardware only, and a disconnected or
expired session never shows a GPU as available.

For real isolated training or hardware jobs on a rented GPU cloud server or your own machine,
use **Workers → Add Worker** and **Genesis Compute Agent**. The Workers wizard shows a copyable
Linux command for rented/cloud GPU servers; it downloads the official Linux tarball, pairs with
a Workers code and runs the agent headless with `--run`.

## Step-by-step connection

1. Install Genesis on a server reachable from the internet over HTTPS. The GPU runtime must
   reach `/api/v1/compute/agent/*`.
2. Sign in to Genesis → **GPU Watcher** → **Add environment** → choose your provider and name it.
3. Copy the one-time pairing code (10 minutes by default).
4. Follow the pairing panel:
   - **Google Colab:** click **Open in Google Colab**, select a GPU runtime, enter the Genesis
     URL and the code when the notebook cell asks.
   - **Kaggle:** click **Open Kaggle**, enable GPU and Internet in the notebook settings, import
     the downloaded `.ipynb`, and run the cell.
   - **RunPod, Vast.ai, Lambda, Paperspace, Lightning AI, custom server, remote Linux, local PC:**
     copy the ready-to-run command into the GPU server terminal (SSH or web terminal).
5. Confirm the environment shows **Connected** and the GPU appears with real VRAM.
6. Stop the cell/command or terminate the server to disconnect. Re-run with a new pairing code
   after token expiry (60 minutes default) or revocation.

## Verification performed

The backend tests cover provider values, public notebook/script downloads, the dataset agent
endpoints with owner isolation, and agent backoff/retry limits using synthetic requests and
mocks (no real Google/Colab connection). A real Colab/Kaggle runtime, real Google Drive OAuth,
and real rented GPU cloud accounts require your own accounts and credentials; follow the steps
above and check GPU Watcher.

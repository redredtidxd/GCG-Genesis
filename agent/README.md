# GCG Genesis GPU Watcher Agent

The official, user-initiated agent for GPU Watcher. It reports hardware and
runtime status from a compute session you control. It never starts training jobs.

## Google Colab (explicit user flow)

1. Open a new Google Colab notebook in your own Google account.
2. In Genesis, open **GPU Watcher** and create a **Colab** environment. Copy the
   one-time pairing code (valid for 10 minutes by default).
3. In Colab, open `agent/colab_genesis_agent.ipynb` (from this repository) and
   set `GENESIS_API_URL` to the Genesis URL reachable from Colab (HTTPS in
   production).
4. Run the notebook cells. Enter the pairing code when prompted. The notebook
   runs only the official agent in `gpu_watcher_agent.py`.
5. Genesis reports the environment as Connected only after valid heartbeats
   arrive. If the notebook or runtime stops, the environment becomes
   Disconnected after the heartbeat timeout (45 seconds by default) and GPUs
   show Unknown.

The agent does not automate Google login, inspect private Google account data,
bypass Colab restrictions, accept remote commands, or read your files. It calls
`nvidia-smi` and sends only agent version, runtime status, workload declaration
and GPU name/memory/utilization to the Genesis URL you configure.

## Local test

```bash
python agent/gpu_watcher_agent.py \
  --api-url http://127.0.0.1:8000 \
  --pairing-code gcg_pair_... \
  --once
```

Without `--once` the agent sends heartbeats every 15 seconds (server value) until
you stop it with Ctrl+C; it then sends a best-effort disconnect report. The
temporary agent token (default 60 minutes) lives only in memory. If it expires
or is revoked, generate a new pairing code in Genesis and start the agent again.

## Requirements

Python 3.9+ and the standard library. `nvidia-smi` is optional: when it is absent
or fails, the agent reports zero GPUs and Genesis shows no GPU hardware. Use
`--workload-kind idle` (default) only when no external workload you know of is
using the GPU; high utilization or memory use still marks the GPU occupied.

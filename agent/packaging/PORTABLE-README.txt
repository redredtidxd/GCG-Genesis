# Portable Genesis Compute Agent - Quick Start

1. Start Genesis Compute Agent (`GenesisComputeAgent.exe` on Windows).
2. In Genesis, open Workers and choose Add Worker. Follow the four steps.
3. Copy the single-use pairing code shown in Genesis. It expires automatically and works once.
4. Enter your Genesis URL and the pairing code in the agent window, then click Connect.
5. Keep the agent open to share this computer's resources, or choose Run in background.
   The agent does not start with Windows unless you explicitly configure that yourself.

The agent reports real hardware and optional PyTorch/CUDA availability. It runs only
isolated, owner-authorized jobs (hardware tests and small training probes) that you send
from Genesis, within the CPU, RAM, disk, and time limits shown in the window.

Disconnect from the agent or revoke the worker in Genesis at any time. Revoking removes
access immediately. Updates are downloaded only after you ask, verified with SHA-256,
and never run automatically.

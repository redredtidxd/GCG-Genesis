"""Tkinter desktop interface for Genesis Compute Agent."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from . import AGENT_VERSION, APP_NAME
from .config import app_home, load_config, pid_path, save_config
from .runner import AgentCore

STATUS_LABELS = {
    "disconnected": "Disconnected",
    "connecting": "Connecting...",
    "online": "Connected",
    "paused": "Paused",
    "reconnecting": "Reconnecting...",
    "revoked": "Revoked / invalid credential",
    "error": "Connection error",
}


def _pid_alive(pid: int) -> bool:
    try:
        if os.name == "nt":
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def background_pid() -> int | None:
    try:
        data = json.loads(pid_path().read_text(encoding="utf-8"))
        pid = int(data.get("pid"))
        return pid if _pid_alive(pid) else None
    except Exception:
        return None


class AgentWindow:
    def __init__(self) -> None:
        self.core = AgentCore()
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} {AGENT_VERSION}")
        self.root.geometry("1020x760")
        self.root.minsize(900, 660)
        self._handoff = False
        self._closing = False
        self._last_log_count = 0
        self._last_status = None
        config = load_config()
        self.var_url = tk.StringVar(value=str(config.get("api_url") or ""))
        self.var_code = tk.StringVar()
        self.var_insecure = tk.BooleanVar(value=bool(config.get("allow_insecure_http")))
        self.var_runtime = tk.StringVar(value=str(config.get("python_runtime") or ""))
        self.var_max_cpu = tk.StringVar(value=str(config.get("max_cpu_threads") or 2))
        self.var_max_mem = tk.StringVar(value=str(config.get("max_memory_mb") or 1024))
        self.var_max_time = tk.StringVar(value=str(config.get("max_timeout_seconds") or 60))
        self.var_status = tk.StringVar(value="Disconnected")
        self.var_worker = tk.StringVar(value="No worker paired")
        self.var_heartbeat = tk.StringVar(value="Last heartbeat: never")
        self.var_background = tk.StringVar(value="")
        self.var_update_header = tk.StringVar(value=f"Installed version: {AGENT_VERSION}")
        self.var_pause = tk.StringVar(value="Pause")
        self._build()
        self.worker_thread = threading.Thread(target=self.core.run_forever, daemon=True)
        self.worker_thread.start()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        header = ttk.Frame(root, padding=(14, 10, 14, 4))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text=APP_NAME, font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(header, text=self.var_background, foreground="#8a5a00").grid(row=0, column=1, sticky="e", padx=8)
        ttk.Button(header, text="Check updates", command=self.core.request_check_update).grid(row=0, column=2, padx=4)
        ttk.Button(header, text="Run in background", command=self._run_background).grid(row=0, column=3, padx=4)
        ttk.Button(header, text="Stop background", command=self._stop_background).grid(row=0, column=4, padx=4)

        body = ttk.Frame(root, padding=(14, 4, 14, 10))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        conn = ttk.LabelFrame(body, text="Connection", padding=10)
        conn.grid(row=0, column=0, sticky="ew")
        conn.columnconfigure(1, weight=1)
        conn.columnconfigure(3, weight=1)
        ttk.Label(conn, text="Genesis URL").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        ttk.Entry(conn, textvariable=self.var_url).grid(row=0, column=1, sticky="ew", pady=3)
        ttk.Label(conn, text="Pairing code").grid(row=0, column=2, sticky="w", padx=(12, 6), pady=3)
        ttk.Entry(conn, textvariable=self.var_code, show="*").grid(row=0, column=3, sticky="ew", pady=3)
        ttk.Label(
            conn,
            text="The pairing code is single use, expires automatically, and is never saved on this computer.",
            foreground="#555555",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 3))
        options = ttk.Frame(conn)
        options.grid(row=2, column=0, columnspan=4, sticky="ew", pady=3)
        ttk.Checkbutton(options, text="Allow unencrypted HTTP (trusted local network only)", variable=self.var_insecure).grid(row=0, column=0, sticky="w")
        ttk.Label(options, text="Optional Python with PyTorch").grid(row=0, column=1, sticky="e", padx=(16, 4))
        ttk.Entry(options, textvariable=self.var_runtime, width=34).grid(row=0, column=2, sticky="w")
        buttons = ttk.Frame(conn)
        buttons.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        self.btn_connect = ttk.Button(buttons, text="Connect", command=self._connect)
        self.btn_connect.grid(row=0, column=0)
        self.btn_disconnect = ttk.Button(buttons, text="Disconnect", command=self.core.request_disconnect)
        self.btn_disconnect.grid(row=0, column=1, padx=6)
        self.btn_pause = ttk.Button(buttons, textvariable=self.var_pause, command=self._toggle_pause)
        self.btn_pause.grid(row=0, column=2, padx=6)
        self.btn_stop = ttk.Button(buttons, text="Stop", command=self._stop_agent)
        self.btn_stop.grid(row=0, column=3, padx=6)
        ttk.Label(buttons, textvariable=self.var_status, font=("Segoe UI", 10, "bold")).grid(row=0, column=4, sticky="w", padx=(18, 4))
        ttk.Label(buttons, textvariable=self.var_worker).grid(row=0, column=5, sticky="w", padx=4)

        limits = ttk.Frame(conn)
        limits.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        ttk.Label(limits, text="Local limits (the agent never exceeds these):").grid(row=0, column=0, sticky="w")
        ttk.Label(limits, text="CPU threads").grid(row=0, column=1, padx=(12, 3))
        ttk.Entry(limits, textvariable=self.var_max_cpu, width=5).grid(row=0, column=2)
        ttk.Label(limits, text="RAM MB").grid(row=0, column=3, padx=(10, 3))
        ttk.Entry(limits, textvariable=self.var_max_mem, width=6).grid(row=0, column=4)
        ttk.Label(limits, text="Timeout s").grid(row=0, column=5, padx=(10, 3))
        ttk.Entry(limits, textvariable=self.var_max_time, width=5).grid(row=0, column=6)
        ttk.Button(limits, text="Save limits", command=self._save_limits).grid(row=0, column=7, padx=(10, 0))

        notebook = ttk.Notebook(body)
        notebook.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.notebook = notebook

        # This computer tab
        computer = ttk.Frame(notebook, padding=10)
        notebook.add(computer, text="This Computer")
        computer.columnconfigure(0, weight=1)
        self.hardware_text = tk.Text(computer, height=14, wrap="word", font=("Consolas", 9.5), relief="flat", background="#f7f7f8")
        self.hardware_text.grid(row=0, column=0, sticky="nsew")
        computer.rowconfigure(0, weight=1)
        ttk.Label(computer, textvariable=self.var_heartbeat, foreground="#555555").grid(row=1, column=0, sticky="w", pady=(6, 0))

        # Jobs tab
        jobs = ttk.Frame(notebook, padding=10)
        notebook.add(jobs, text="Jobs")
        jobs.columnconfigure(0, weight=1)
        jobs.rowconfigure(1, weight=1)
        jobs.rowconfigure(3, weight=1)
        ttk.Label(jobs, text="Active job", font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        self.active_text = tk.Text(jobs, height=5, wrap="word", font=("Consolas", 9.5), relief="flat", background="#f7f7f8")
        self.active_text.grid(row=1, column=0, sticky="nsew", pady=(2, 8))
        ttk.Label(jobs, text="Job history (local, last 50)", font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="w")
        columns = ("id", "kind", "status", "duration", "detail")
        self.history_tree = ttk.Treeview(jobs, columns=columns, show="headings", height=8)
        for column, label, width in (
            ("id", "Job", 80),
            ("kind", "Type", 110),
            ("status", "Status", 90),
            ("duration", "Duration", 80),
            ("detail", "Result / error", 420),
        ):
            self.history_tree.heading(column, text=label)
            self.history_tree.column(column, width=width, anchor="w")
        self.history_tree.grid(row=3, column=0, sticky="nsew", pady=(2, 0))

        # Logs tab
        logs = ttk.Frame(notebook, padding=10)
        notebook.add(logs, text="Logs")
        logs.columnconfigure(0, weight=1)
        logs.rowconfigure(0, weight=1)
        self.log_text = tk.Text(logs, wrap="word", font=("Consolas", 9), relief="flat", background="#111418", foreground="#d7dde5")
        self.log_text.grid(row=0, column=0, sticky="nsew")

        # Updates tab
        updates = ttk.Frame(notebook, padding=10)
        notebook.add(updates, text="Updates")
        updates.columnconfigure(0, weight=1)
        updates.rowconfigure(1, weight=1)
        top = ttk.Frame(updates)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, textvariable=self.var_update_header, font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Button(top, text="Check updates", command=self.core.request_check_update).grid(row=0, column=1, padx=4)
        ttk.Button(top, text="Download verified update", command=self.core.request_download_update).grid(row=0, column=2, padx=4)
        self.update_text = tk.Text(updates, height=16, wrap="word", font=("Consolas", 9.5), relief="flat", background="#f7f7f8")
        self.update_text.grid(row=1, column=0, sticky="nsew", pady=(6, 0))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _connect(self) -> None:
        url = self.var_url.get().strip()
        code = self.var_code.get().strip()
        if not url:
            messagebox.showinfo(APP_NAME, "Enter the Genesis URL (for example https://genesis.example.com).")
            return
        try:
            config = load_config()
            save_config(
                {
                    **config,
                    "api_url": url.rstrip("/"),
                    "allow_insecure_http": bool(self.var_insecure.get()),
                    "python_runtime": self.var_runtime.get().strip(),
                }
            )
        except ValueError:
            pass
        self.var_code.set("")
        self.core.request_connect(url, code)

    def _save_limits(self) -> None:
        try:
            config = load_config()
            save_config(
                {
                    **config,
                    "max_cpu_threads": int(self.var_max_cpu.get() or 2),
                    "max_memory_mb": int(self.var_max_mem.get() or 1024),
                    "max_timeout_seconds": int(self.var_max_time.get() or 60),
                }
            )
            self.core.log("Local job limits saved.")
        except ValueError:
            messagebox.showerror(APP_NAME, "Limits must be whole numbers.")
        self._load_config_into_fields()

    def _load_config_into_fields(self) -> None:
        config = load_config()
        self.var_max_cpu.set(str(config.get("max_cpu_threads") or 2))
        self.var_max_mem.set(str(config.get("max_memory_mb") or 1024))
        self.var_max_time.set(str(config.get("max_timeout_seconds") or 60))

    def _toggle_pause(self) -> None:
        snapshot = self.core.snapshot()
        self.core.request_pause(not bool(snapshot.get("paused")))

    def _stop_agent(self) -> None:
        self.core.request_stop()

    def _background_command(self) -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, "--background"]
        return [sys.executable, str(Path(__file__).resolve().parents[1] / "run_agent.py"), "--background"]

    def _run_background(self) -> None:
        snapshot = self.core.snapshot()
        if snapshot.get("active_job"):
            messagebox.showinfo(APP_NAME, "Wait for the active job to finish or cancel it before switching to background mode.")
            return
        if background_pid():
            messagebox.showinfo(APP_NAME, "A background agent is already running.")
            return
        if not load_config().get("worker_token"):
            messagebox.showinfo(APP_NAME, "Connect once first so the background agent can reuse this computer's credential.")
            return
        stop_file = app_home() / "agent.stop"
        try:
            stop_file.unlink()
        except OSError:
            pass
        kwargs: dict[str, Any] = {"cwd": str(app_home())}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        try:
            subprocess.Popen(self._background_command(), **kwargs)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Could not start background mode: {exc}")
            return
        self._handoff = True
        self.core.detach()
        self._closing = True
        self.root.after(300, self.root.destroy)

    def _stop_background(self) -> None:
        pid = background_pid()
        if not pid:
            messagebox.showinfo(APP_NAME, "No background agent is running.")
            return
        stop_file = app_home() / "agent.stop"
        try:
            stop_file.write_text("stop", encoding="utf-8")
        except OSError:
            pass
        self.core.log("Background agent stop requested.")

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if not self._handoff:
            self.core.shutdown()
            deadline = time.time() + 3.0
            while self.worker_thread.is_alive() and time.time() < deadline:
                time.sleep(0.05)
        self.root.after(50, self.root.destroy)

    # ------------------------------------------------------------------
    # Render loop
    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        if self._closing:
            return
        snapshot = self.core.snapshot()
        status = snapshot.get("status") or "disconnected"
        label = STATUS_LABELS.get(status, status)
        if snapshot.get("error"):
            label = f"{label}: {snapshot['error']}"
        self.var_status.set(label)
        worker = snapshot.get("worker") or {}
        if worker:
            self.var_worker.set(f"Worker: {worker.get('display_name') or worker.get('name')} ({worker.get('status')})")
        else:
            self.var_worker.set("No worker paired")
        self.var_heartbeat.set(f"Last heartbeat: {snapshot.get('last_heartbeat') or 'never'}")
        self.var_pause.set("Resume" if snapshot.get("paused") else "Pause")
        connected = status in ("online", "paused", "reconnecting", "connecting")
        self.btn_connect.configure(state="disabled" if connected else "normal")
        self.btn_disconnect.configure(state="normal" if (connected or worker) else "disabled")
        self.btn_pause.configure(state="normal" if connected and status != "connecting" else "disabled")
        self.btn_stop.configure(state="normal" if connected else "disabled")

        pid = background_pid()
        self.var_background.set("Background agent running" if pid else "")
        background_running = bool(pid)

        hardware = snapshot.get("hardware") or {}
        worker_hw = worker.get("hardware") or {}
        utilization = snapshot.get("utilization") or {}
        lines: list[str] = []
        if self._last_status != status:
            self._last_status = status
            self.notebook.tab(0, text="This Computer")
        if hardware:
            lines.append(f"Operating system : {hardware.get('os_name')} {hardware.get('os_version')} ({hardware.get('architecture')})")
            lines.append(f"CPU              : {hardware.get('cpu_model') or 'Unavailable'}")
            physical = hardware.get("cpu_physical_cores")
            lines.append(f"CPU cores        : {hardware.get('cpu_count')} logical" + (f", {physical} physical" if physical else ""))
            lines.append(f"RAM total        : {hardware.get('ram_total_mb')} MB" + (f" (available {hardware.get('ram_available_mb')} MB)" if hardware.get('ram_available_mb') is not None else ""))
            lines.append("")
            gpus = hardware.get("gpus") or []
            lines.append("GPU detected:")
            if not gpus:
                lines.append("  None detected. This computer can offer CPU-only participation.")
            for gpu in gpus:
                lines.append(
                    f"  [{gpu.get('index')}] {gpu.get('name')} - VRAM {gpu.get('memory_total_mb')} MB"
                    + (f", used {gpu.get('memory_used_mb')} MB" if gpu.get('memory_used_mb') is not None else "")
                    + (f", driver {gpu.get('driver_version')}" if gpu.get('driver_version') else "")
                    + (f", CUDA compute {gpu.get('cuda_capability')}" if gpu.get('cuda_capability') else "")
                    + (" - verified available" if gpu.get("available") else " - detected, not verified as CUDA runtime")
                )
            lines.append("")
            lines.append(f"PyTorch          : {hardware.get('torch_version') or 'Not available'}" + (f" (Python {hardware.get('python_version')})" if hardware.get('python_runtime') else ""))
            lines.append(f"CUDA runtime     : {'Available ' + str(hardware.get('cuda_version') or '') if hardware.get('cuda_available') else 'Not available'}")
            lines.append(f"Bool precisions  : {', '.join(hardware.get('precisions') or []) or 'None (no PyTorch)'}")
            lines.append(f"Strategies       : {', '.join(hardware.get('supported_strategies') or []) or 'None (no PyTorch)'}")
            if hardware.get("python_runtime"):
                lines.append(f"Runtime Python   : {hardware.get('python_runtime')}")
            else:
                lines.append("Runtime Python   : Not configured (set a Python interpreter with PyTorch to offer PyTorch/CUDA jobs)")
        else:
            lines.append("Hardware has not been detected yet. Press Connect.")
        if worker_hw:
            lines.append("")
            lines.append("Verified by Genesis:")
            lines.append(
                f"  Worker status {worker.get('status')} | heartbeat fresh: {worker.get('heartbeat_fresh')} | "
                f"GPU reported: {len(worker_hw.get('gpus') or [])} | CUDA: {worker_hw.get('cuda_available')} | PyTorch: {worker_hw.get('torch_installed')}"
            )
            lines.append(f"  Last heartbeat recorded by Genesis: {worker.get('last_heartbeat_at')}")
        if utilization:
            lines.append("")
            lines.append("Local resource usage:")
            lines.append(f"  CPU {utilization.get('cpu_utilization_percent')}% | RAM used {utilization.get('ram_used_mb')} MB, available {utilization.get('ram_available_mb')} MB | Disk free {utilization.get('disk_free_mb')} MB")
            for gpu in utilization.get("gpus") or []:
                lines.append(
                    f"  GPU {gpu.get('index')}: {gpu.get('utilization_percent')}% | VRAM {gpu.get('memory_used_mb')}/{gpu.get('memory_total_mb')} MB | temp {gpu.get('temperature_c')} C"
                )
        self._set_text(self.hardware_text, "\n".join(lines))

        active = snapshot.get("active_job")
        if active:
            limits = active.get("limits") or {}
            active_text = (
                f"Job {active.get('id')}\nType: {active.get('kind')} | Phase: {active.get('phase')} | Progress: {active.get('progress')}%\n"
                f"{active.get('message')}\nLimits: timeout {limits.get('timeout_seconds')}s, memory {limits.get('memory_limit_mb')} MB, "
                f"disk {limits.get('disk_limit_mb')} MB, CPU threads {limits.get('cpu_threads')}"
            )
        else:
            active_text = "No active job. The agent only runs jobs that the Genesis owner explicitly assigns."
        self._set_text(self.active_text, active_text)

        history = snapshot.get("history") or []
        existing = self.history_tree.get_children()
        signature = [item.get("id") for item in history]
        if [self.history_tree.item(i, "values")[0] for i in existing] != [str(h.get("id"))[:8] for h in history]:
            for item in existing:
                self.history_tree.delete(item)
            for item in history:
                result = item.get("result") or {}
                detail = ""
                if item.get("error_code"):
                    detail = f"{item.get('error_code')}: {item.get('error_message') or ''}"
                elif result:
                    detail = ", ".join(f"{key}={value}" for key, value in list(result.items())[:4])
                self.history_tree.insert(
                    "",
                    "end",
                    values=(
                        str(item.get("id"))[:8],
                        item.get("kind"),
                        item.get("status"),
                        f"{item.get('duration_seconds')}s",
                        detail[:220],
                    ),
                )

        logs = snapshot.get("logs") or []
        if len(logs) != self._last_log_count:
            self._last_log_count = len(logs)
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("1.0", "\n".join(logs[-200:]))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        update = snapshot.get("update")
        download = snapshot.get("update_download")
        update_lines = [f"Installed version: {AGENT_VERSION}", ""]
        if update:
            if update.get("error"):
                update_lines.append(f"Update check failed: {update['error']}")
            else:
                update_lines.append(f"Latest version on this Genesis server: {update.get('latest_version')}")
                update_lines.append(f"Published: {update.get('released_at') or 'unknown'}")
                update_lines.append("")
                update_lines.append("Update available: YES" if update.get("update_available") else "Update available: no (you are up to date)")
                if update.get("update_available"):
                    update_lines.append("")
                    update_lines.append("Changelog:")
                    for item in update.get("changelog") or []:
                        update_lines.append(f"  - {item}")
                    if update.get("notes"):
                        update_lines.append("")
                        update_lines.append("Notes:")
                        for item in update.get("notes") or []:
                            update_lines.append(f"  - {item}")
                    update_lines.append("")
                    available_assets = update.get("assets") or []
                    if available_assets:
                        update_lines.append("Verified download artifacts hosted by Genesis:")
                        for asset in available_assets:
                            update_lines.append(f"  - {asset.get('filename')} ({asset.get('size_bytes')} bytes, SHA-256 {asset.get('sha256')})")
                    else:
                        update_lines.append("No compiled update artifact is hosted on this server yet.")
        else:
            update_lines.append("Press 'Check updates' to compare this version with the release published by Genesis.")
        if download:
            update_lines.append("")
            if download.get("error"):
                update_lines.append(f"Update download: ERROR - {download['error']}")
            elif download.get("status") == "verified":
                update_lines.append(f"Update downloaded and verified (SHA-256 {download.get('sha256')}).")
                update_lines.append(f"Saved to: {download.get('path')}")
                update_lines.append(str(download.get("next_step") or ""))
                update_lines.append("Genesis never downloads or runs an update without SHA-256 verification.")
            elif download.get("status") == "downloading":
                update_lines.append(f"Downloading {download.get('filename')}...")
        update_lines.append("")
        update_lines.append("No update is executed silently. Downloaded updates are verified and left for you to run.")
        header = f"Installed version: {AGENT_VERSION}"
        if update and not update.get("error"):
            header += f" | latest: {update.get('latest_version')}"
            if update.get("update_available"):
                header += " | update available"
        self.var_update_header.set(header)
        self._set_text(self.update_text, "\n".join(update_lines))

        self.var_background.set("Background agent running" if background_running else "")
        self.root.after(350, self._refresh)

    @staticmethod
    def _set_text(widget: tk.Text, text: str) -> None:
        if widget.get("1.0", "end-1c") == text:
            return
        if str(widget.cget("state")) == "disabled":
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
            widget.configure(state="disabled")
        else:
            widget.delete("1.0", "end")
            widget.insert("1.0", text)

    def run(self) -> None:
        self.root.mainloop()


def launch_gui() -> int:
    try:
        window = AgentWindow()
    except tk.TclError as exc:
        print(f"Genesis Compute Agent cannot open a window ({exc}). Use --run for headless mode.")
        return 2
    window.run()
    return 0

"""Entry point for Genesis Compute Agent (GUI, headless, background, and job child)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

# Make the package importable both from source and from a frozen executable.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def _run_job_child(workdir: str, mode: str) -> int:
    from genesis_compute_agent.job_runner import run_cpu_job

    if mode != "cpu":
        return 2
    return run_cpu_job(Path(workdir))


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="GenesisComputeAgent", add_help=True)
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--detect-hardware", action="store_true")
    parser.add_argument("--python-runtime", default="")
    parser.add_argument("--api-url", default="")
    parser.add_argument("--pairing-code", default="")
    parser.add_argument("--run", action="store_true", help="Run without a window (headless)")
    parser.add_argument("--duration", type=float, default=0.0, help="Stop headless agent after N seconds")
    parser.add_argument("--background", action="store_true", help="Run in background using the saved credential")
    parser.add_argument("--stop-background", action="store_true")
    parser.add_argument("--check-update", action="store_true")
    parser.add_argument("--download-update", action="store_true")
    parser.add_argument("--allow-insecure-http", action="store_true")
    # Internal child-process arguments.
    parser.add_argument("--job-dir", default="")
    parser.add_argument("--job-mode", default="cpu")
    args = parser.parse_args(argv)

    if args.job_dir:
        return _run_job_child(args.job_dir, args.job_mode)

    from genesis_compute_agent import AGENT_VERSION, APP_NAME
    from genesis_compute_agent.config import (
        app_home,
        load_config,
        pid_path,
        save_config,
    )

    if args.version:
        print(f"{APP_NAME} {AGENT_VERSION}")
        return 0

    if args.detect_hardware:
        from genesis_compute_agent.hardware import detect_hardware

        detected = detect_hardware(args.python_runtime)
        _print_json({"agent_version": AGENT_VERSION, **detected})
        return 0

    if args.python_runtime:
        config = load_config()
        save_config({**config, "python_runtime": args.python_runtime})
    if args.api_url:
        config = load_config()
        save_config({**config, "api_url": args.api_url.rstrip("/")})
    if args.allow_insecure_http:
        config = load_config()
        save_config({**config, "allow_insecure_http": True})

    if args.stop_background:
        stop_file = app_home() / "agent.stop"
        try:
            stop_file.write_text("stop", encoding="utf-8")
        except OSError:
            pass
        print("Background stop requested.")
        return 0

    from genesis_compute_agent.runner import AgentCore

    def _logger(line: str) -> None:
        print(line, flush=True)

    if args.run or args.background:
        core = AgentCore(on_log=_logger if not args.background else None)
        if args.background:
            stop_file = app_home() / "agent.stop"
            try:
                stop_file.unlink()
            except OSError:
                pass
            pid_path().write_text(json.dumps({"pid": os.getpid(), "started_at": time.time()}), encoding="utf-8")
            config = load_config()
            if not config.get("api_url") or not config.get("worker_token"):
                core.log("Background agent has no saved credential. Connect once from the window or with --run first.")
                return 1
            core.request_connect(str(config.get("api_url")), "")
            holder: dict[str, threading.Thread | None] = {"thread": None}

            def _run() -> None:
                core.run_forever()

            thread = threading.Thread(target=_run, daemon=True)
            holder["thread"] = thread
            thread.start()
            try:
                while thread.is_alive():
                    if stop_file.is_file():
                        core.request_stop()
                    time.sleep(0.4)
            except KeyboardInterrupt:
                core.request_stop()
            finally:
                thread.join(timeout=10)
                for path in (pid_path(), stop_file):
                    try:
                        path.unlink()
                    except OSError:
                        pass
            return 0
        ok = core.connect(args.api_url, args.pairing_code)
        if not ok and not core.snapshot().get("status") in ("online", "reconnected"):
            if args.duration <= 0:
                return 1
        deadline = args.duration if args.duration > 0 else None
        core.run_forever(max_seconds=deadline)
        if deadline is None:
            return 0
        snapshot = core.snapshot()
        return 0 if snapshot.get("status") in ("disconnected", "online", "paused", "reconnecting") else 1

    if args.check_update or args.download_update:
        core = AgentCore()
        core._cmd_check_update()
        snapshot = core.snapshot()
        if args.download_update and (snapshot.get("update") or {}).get("update_available"):
            core._cmd_download_update()
            snapshot = core.snapshot()
        _print_json({"update": snapshot.get("update"), "download": snapshot.get("update_download")})
        return 0 if not (snapshot.get("update") or {}).get("error") else 1

    from genesis_compute_agent.ui import launch_gui

    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())

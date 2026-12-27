"""Standalone tests for the Genesis Compute Agent core.

Run from the repository root with:

    python -m unittest discover -s agent/tests -v

These tests use only the Python standard library. They cover real hardware
detection, the allowlisted job runner and result validation, and update
download verification against a local HTTP server (valid and tampered files).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from genesis_compute_agent.hardware import detect_hardware  # noqa: E402
from genesis_compute_agent.job_runner import run_cpu_job  # noqa: E402
from genesis_compute_agent.runner import AgentCore, validate_result  # noqa: E402


def _platform_asset(version: str, payload: bytes) -> tuple[str, dict]:
    if sys.platform.startswith("win"):
        key = "windows-x64-installer"
        os_name = "windows"
        arch = "x64"
        filename = f"GenesisComputeAgent-{version}-windows-x64-setup.exe"
    else:
        key = "linux-amd64-deb"
        os_name = "linux"
        arch = "x64"
        filename = f"GenesisComputeAgent-{version}-linux-amd64.deb"
    asset = {
        "key": key,
        "os": os_name,
        "arch": arch,
        "kind": "installer" if os_name == "windows" else "deb",
        "label": "Test artifact",
        "filename": filename,
        "available": True,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size_bytes": len(payload),
        "download_url": f"/api/v1/agent/download/{key}",
    }
    return key, asset


class _ReleaseServer:
    def __init__(self, release: dict, artifacts: dict[str, tuple[bytes, str, str | None]]):
        self.release = release
        self.artifacts = artifacts

        class Handler(BaseHTTPRequestHandler):
            server_version = "GenesisAgentTest/1.0"

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/api/v1/agent/releases/latest":
                    body = json.dumps(self.server.release).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                prefix = "/api/v1/agent/download/"
                if self.path.startswith(prefix):
                    key = self.path[len(prefix) :]
                    entry = self.server.artifacts.get(key)
                    if entry is not None:
                        payload, filename, checksum = entry
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(len(payload)))
                        self.send_header("X-Agent-Artifact", filename)
                        if checksum is not None:
                            self.send_header("X-Checksum-SHA256", checksum)
                        else:
                            self.send_header("X-Checksum-SHA256", "0" * 64)
                        self.end_headers()
                        self.wfile.write(payload)
                        return
                self.send_response(404)
                self.end_headers()

            def log_message(self, _format: str, *_args) -> None:
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.release = release
        self.httpd.artifacts = artifacts
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "_ReleaseServer":
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


class AgentHardwareTests(unittest.TestCase):
    def test_detect_hardware_reports_real_values(self) -> None:
        detected = detect_hardware()
        caps = detected["capabilities"]
        self.assertIn(caps["os_name"], {"Windows", "Linux", "macOS"})
        self.assertGreaterEqual(caps["cpu_count"], 1)
        self.assertTrue(caps["cpu_model"])
        self.assertIsInstance(caps["ram_total_mb"], int)
        self.assertGreaterEqual(caps["ram_total_mb"], 128)
        self.assertIn("gpu_info", caps)
        self.assertIsInstance(caps["gpu_info"], list)
        for gpu in caps["gpu_info"]:
            self.assertGreater(gpu["memory_total_mb"], 0)
            self.assertIn("available", gpu)
        self.assertIsInstance(caps["cuda_available"], bool)


class AgentJobTests(unittest.TestCase):
    def test_cpu_probe_runs_in_workdir_and_passes_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "job"
            workdir.mkdir()
            (workdir / "spec.json").write_text(
                json.dumps(
                    {
                        "mode": "cpu_probe",
                        "limits": {"duration_seconds": 1, "timeout_seconds": 1, "cpu_threads": 1},
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(run_cpu_job(workdir), 0)
            result = json.loads((workdir / "result.json").read_text(encoding="utf-8"))
            ok, reason = validate_result("hardware_test", result)
            self.assertTrue(ok, reason)
            self.assertTrue(result["test_passed"])
            self.assertGreater(result["cpu_iterations"], 0)
            self.assertEqual(len(result["sha256_sample"]), 64)
            self.assertEqual(result["device"], "cpu")

    def test_validation_rejects_malformed_or_unknown_results(self) -> None:
        self.assertFalse(validate_result("hardware_test", {"test_passed": True})[0])
        self.assertFalse(validate_result("training_smoke", {"test_passed": True})[0])
        self.assertFalse(validate_result("arbitrary_command", {})[0])


class AgentUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._old_home = os.environ.get("GENESIS_AGENT_HOME")
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["GENESIS_AGENT_HOME"] = self._tmp.name
        self.home = Path(self._tmp.name)

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("GENESIS_AGENT_HOME", None)
        else:
            os.environ["GENESIS_AGENT_HOME"] = self._old_home
        self._tmp.cleanup()

    def _configure(self, url: str) -> None:
        from genesis_compute_agent.config import save_config

        save_config({"api_url": url, "allow_insecure_http": True})

    def _release_and_artifact(self, payload: bytes, version: str = "1.0.1") -> tuple[dict, dict]:
        key, asset = _platform_asset(version, payload)
        release = {
            "name": "Genesis Compute Agent",
            "version": version,
            "tag": f"agent-v{version}",
            "released_at": "2026-12-27",
            "changelog": ["Test release"],
            "notes": ["Test notes"],
            "assets": [asset],
            "available": True,
        }
        artifacts = {key: (payload, asset["filename"], asset["sha256"])}
        return release, artifacts

    def test_update_is_verified_and_saved_without_execution(self) -> None:
        payload = b"verified update payload"
        release, artifacts = self._release_and_artifact(payload)
        with _ReleaseServer(release, artifacts) as server:
            self._configure(server.url)
            core = AgentCore()
            core._cmd_check_update()
            update = core.snapshot()["update"]
            self.assertTrue(update["update_available"])
            self.assertEqual(update["current_version"], "1.0.0")
            self.assertEqual(update["latest_version"], "1.0.1")

            core._cmd_download_update()
            download = core.snapshot()["update_download"]
            self.assertEqual(download["status"], "verified", download)
            self.assertEqual(download["sha256"], hashlib.sha256(payload).hexdigest())
            saved = self.home / "updates" / Path(download["filename"]).name
            self.assertTrue(saved.is_file())
            self.assertEqual(saved.read_bytes(), payload)

    def test_tampered_update_is_rejected_and_not_saved(self) -> None:
        payload = b"expected update payload"
        release, artifacts = self._release_and_artifact(payload)
        key = next(iter(artifacts))
        # Serve different bytes than the manifest digest declares.
        artifacts[key] = (b"tampered bytes", artifacts[key][1], artifacts[key][2])
        with _ReleaseServer(release, artifacts) as server:
            self._configure(server.url)
            core = AgentCore()
            core._cmd_check_update()
            core._cmd_download_update()
            download = core.snapshot()["update_download"]
            self.assertEqual(download["status"], "error")
            self.assertIn("verification failed", download["error"].lower())
            updates = self.home / "updates"
            self.assertFalse(updates.exists() and any(updates.iterdir()))

    def test_mismatched_checksum_header_is_rejected(self) -> None:
        payload = b"payload with bad header"
        release, artifacts = self._release_and_artifact(payload)
        key = next(iter(artifacts))
        artifact = artifacts[key]
        artifacts[key] = (artifact[0], artifact[1], "f" * 64)
        with _ReleaseServer(release, artifacts) as server:
            self._configure(server.url)
            core = AgentCore()
            core._cmd_check_update()
            core._cmd_download_update()
            self.assertEqual(core.snapshot()["update_download"]["status"], "error")
            updates = self.home / "updates"
            self.assertFalse(updates.exists() and any(updates.iterdir()))


if __name__ == "__main__":
    unittest.main()

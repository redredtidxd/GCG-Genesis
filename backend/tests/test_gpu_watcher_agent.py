"""GPU Watcher agent download/backoff/dataset behavior with a local fake runtime."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

AGENT_PATH = Path(__file__).resolve().parents[2] / "agent" / "gpu_watcher_agent.py"


def _load_agent():
    spec = importlib.util.spec_from_file_location("gpu_watcher_agent_under_test", AGENT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_watcher_stops_after_repeated_429_with_progressive_backoff(monkeypatch):
    agent = _load_agent()
    monkeypatch.setattr(
        agent,
        "pair",
        lambda api_url, code: {
            "agent_token": "gcg_agent_test",
            "environment_name": "Colab T4",
            "heartbeat_interval_seconds": 15,
        },
    )
    monkeypatch.setattr(
        agent,
        "send_heartbeat",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            agent.AgentError("rate limited", status=429, retry_after=30)
        ),
    )
    sleeps: list[float] = []
    monkeypatch.setattr(agent, "time", SimpleNamespace(sleep=sleeps.append))
    args = agent.build_parser().parse_args(
        [
            "--api-url",
            "https://genesis.example",
            "--pairing-code",
            "gcg_pair_test",
            "--no-dataset-prompt",
        ]
    )
    assert agent.run(args) == 1
    assert len(sleeps) == 7
    assert sleeps[0] == 30
    assert sleeps[1] == 60
    assert sleeps[2] == 120
    assert sleeps[3] == 240
    assert sleeps[-1] == 300
    assert sleeps == sorted(sleeps)


def test_watcher_dataset_selection_and_download(monkeypatch, tmp_path):
    agent = _load_agent()
    monkeypatch.setattr(
        agent,
        "list_datasets",
        lambda api_url, token: [
            {
                "dataset_id": "ds-1",
                "version_id": "ver-1",
                "dataset_name": "Corpus",
                "version": "v0.1",
                "format": "txt",
                "record_count": 2,
            }
        ],
    )
    assert agent.select_dataset("https://genesis.example", "tok", "ds-1") == ("ds-1", "ver-1")
    assert agent.select_dataset("https://genesis.example", "tok", "1") == ("ds-1", "ver-1")
    assert agent.select_dataset("https://genesis.example", "tok", "ds-1/ver-1") == (
        "ds-1",
        "ver-1",
    )

    captured: dict[str, object] = {}

    class FakeResponse:
        headers = {"Content-Disposition": 'attachment; filename="corpus.txt"'}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"alpha\nbeta\n"

    def fake_urlopen(request, timeout=60):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        return FakeResponse()

    monkeypatch.setattr(agent.urllib.request, "urlopen", fake_urlopen)
    path = agent.download_dataset(
        "https://genesis.example",
        "gcg_agent_test",
        "ds-1",
        "ver-1",
        target_dir=str(tmp_path),
    )
    assert Path(path).name == "corpus.txt"
    assert Path(path).read_bytes() == b"alpha\nbeta\n"
    assert captured["url"].endswith("/api/v1/compute/agent/datasets/ds-1/download?version_id=ver-1")
    assert captured["authorization"] == "Bearer gcg_agent_test"

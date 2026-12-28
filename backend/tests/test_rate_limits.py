"""Rate limit category, key isolation, Retry-After and heartbeat separation tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.rate_limit import clear_memory_windows
from app.core.request_limits import RateLimitRule, classify_request, rate_limit_key
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from tests.conftest import OWNER_PAYLOAD

API = "/api/v1"


def _settings(**overrides) -> Settings:
    values = {
        "environment": "development",
        "auto_migrate": False,
        "database_url": "sqlite://",
        "allowed_hosts": "testserver,localhost,127.0.0.1",
        "allowed_origins": "http://localhost:5173,http://testserver",
        "api_rate_limit_per_minute": 2,
        "upload_rate_limit_per_minute": 1,
        "auth_rate_limit_per_minute": 100,
        "oauth_rate_limit_per_minute": 100,
        "public_rate_limit_per_minute": 1,
        "agent_rate_limit_per_minute": 2,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_request_classification_separates_buckets():
    settings = _settings()
    classify = lambda path, upload=False: classify_request(  # noqa: E731
        path, api_prefix="/api/v1", settings=settings, is_upload=upload
    )

    assert classify("/api/v1/health") is None
    assert classify("/api/v1/health/ready") is None
    assert classify("/api/v1/status").bucket == "public"
    assert classify("/api/v1/compute/agent/script/gpu_watcher_agent.py").bucket == "public"
    assert classify("/api/v1/compute/agent/notebook/colab_genesis_agent.ipynb").bucket == "public"
    assert classify("/api/v1/auth/login").bucket == "auth"
    assert classify("/api/v1/integrations/google-drive/connect").bucket == "oauth"
    assert classify("/api/v1/integrations/google-drive/callback").bucket == "oauth"
    assert classify("/api/v1/compute/agent/heartbeat").bucket == "agent"
    assert classify("/api/v1/compute/agent/datasets").bucket == "agent"
    assert classify("/api/v1/workers/heartbeat").bucket == "agent"
    assert classify("/api/v1/compute/agent/heartbeat", upload=True).bucket == "agent"
    assert classify("/api/v1/datasets/d/versions/import", upload=True).bucket == "upload"
    assert classify("/api/v1/datasets/d/versions/import", upload=False).bucket == "api"
    assert classify("/static/app.js") is None

    upload_rule = classify("/api/v1/datasets/d/versions/import", upload=True)
    assert upload_rule.limit == settings.upload_rate_limit_per_minute
    assert classify("/api/v1/projects").limit == settings.api_rate_limit_per_minute


def test_rate_limit_keys_never_store_raw_credentials_and_isolate_clients():
    api_rule = RateLimitRule("api", 60)
    upload_rule = RateLimitRule("upload", 30)
    agent_rule = RateLimitRule("agent", 1200)
    auth_rule = RateLimitRule("auth", 120)

    key_a = rate_limit_key(
        api_rule, session_cookie="session-secret-a", client_host="203.0.113.5"
    )
    key_b = rate_limit_key(
        api_rule, session_cookie="session-secret-b", client_host="203.0.113.5"
    )
    assert key_a != key_b
    assert key_a.startswith("api:session:")
    assert "session-secret-a" not in key_a
    # Same session on a different IP keeps the same session allowance.
    assert key_a == rate_limit_key(
        api_rule, session_cookie="session-secret-a", client_host="198.51.100.9"
    )
    # Different buckets never share a counter even with the same session.
    assert rate_limit_key(
        upload_rule, session_cookie="session-secret-a", client_host="203.0.113.5"
    ) != key_a

    agent_token_a = rate_limit_key(
        agent_rule,
        session_cookie=None,
        client_host="127.0.0.1",
        authorization="Bearer gcg_agent_token-a",
    )
    agent_token_b = rate_limit_key(
        agent_rule,
        session_cookie=None,
        client_host="127.0.0.1",
        authorization="Bearer gcg_agent_token-b",
    )
    assert agent_token_a != agent_token_b
    assert agent_token_a.startswith("agent:token:")
    assert "gcg_agent_token-a" not in agent_token_a
    # Agent heartbeats do not fall into the shared API bucket.
    assert not agent_token_a.startswith("api:")

    # Auth stays per IP, not per session cookie.
    auth_key = rate_limit_key(
        auth_rule, session_cookie="session-secret-a", client_host="203.0.113.5"
    )
    assert auth_key == "auth:ip:203.0.113.5"


def test_429_has_retry_after_bucket_and_does_not_block_other_sessions_or_agents():
    clear_memory_windows()
    settings = _settings()
    app = create_app(settings)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            setup = client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
            assert setup.status_code == 201, setup.text

            first = client.get(f"{API}/projects")
            second = client.get(f"{API}/projects")
            assert first.status_code == 200
            assert second.status_code == 200

            limited = client.get(f"{API}/projects")
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "rate_limited"
            retry_after = limited.headers["retry-after"]
            assert retry_after.isdigit() and int(retry_after) > 0
            assert limited.headers["x-ratelimit-bucket"] == "api"
            assert len(limited.headers["x-request-id"]) == 32

            # A different browser/session on the same IP keeps its own API allowance.
            other = TestClient(app)
            assert other.get(f"{API}/projects").status_code == 401

            # Agent heartbeats use their own token-scoped bucket: three invalid
            # heartbeats hit the agent limit without consuming the API bucket.
            for _ in range(2):
                beat = client.post(
                    f"{API}/compute/agent/heartbeat",
                    json={
                        "agent_version": "test/1.0",
                        "runtime_status": "active",
                        "workload": {"kind": "idle", "job_id": None},
                        "gpus": [],
                    },
                    headers={"Authorization": "Bearer gcg_agent_invalid-token"},
                )
                assert beat.status_code == 401, beat.text
            agent_limited = client.post(
                f"{API}/compute/agent/heartbeat",
                json={
                    "agent_version": "test/1.0",
                    "runtime_status": "active",
                    "workload": {"kind": "idle", "job_id": None},
                    "gpus": [],
                },
                headers={"Authorization": "Bearer gcg_agent_invalid-token"},
            )
            assert agent_limited.status_code == 429
            assert agent_limited.headers["x-ratelimit-bucket"] == "agent"
            assert int(agent_limited.headers["retry-after"]) > 0

            # Even while that IP is limited on the API bucket, public downloads and
            # health checks stay available.
            assert client.get(f"{API}/health").status_code == 200
            with client.stream(
                "GET", f"{API}/compute/agent/script/gpu_watcher_agent.py"
            ) as script:
                assert script.status_code == 200
        second_public = TestClient(app).get(
            f"{API}/compute/agent/script/gpu_watcher_agent.py"
        )
        assert second_public.status_code == 429
        assert second_public.headers["x-ratelimit-bucket"] == "public"
        assert int(second_public.headers["retry-after"]) > 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        clear_memory_windows()


def test_worker_heartbeat_backoff_stops_after_max_failures(monkeypatch):
    import urllib.error

    from app.worker.heartbeat import WorkerHeartbeat

    def fail(*args, **kwargs):
        headers = {"Retry-After": "20"}
        raise urllib.error.HTTPError(
            "https://genesis.example/api/v1/workers/heartbeat", 429, "Too Many", headers, None
        )

    monkeypatch.setattr("app.worker.heartbeat.urllib.request.urlopen", fail)
    heartbeat = WorkerHeartbeat(
        "https://genesis.example",
        "gcg_wkr_test",
        interval_seconds=2,
        max_failures=3,
    )
    waits = []
    for _ in range(3):
        assert heartbeat.send_once() is None
        waits.append(heartbeat.wait_seconds)
    assert heartbeat.stopped is True
    assert heartbeat.consecutive_failures == 3
    assert "stopped after 3 consecutive failures" in (heartbeat.last_error or "")
    assert waits == sorted(waits)
    assert waits[-1] == 20


class _FakeRedisServer:
    """Minimal RESP server that verifies the Redis backend protocol locally."""

    def __init__(self):
        import socket
        import threading

        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._stopped = False
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(8)
        self._socket.settimeout(0.2)
        self.port = self._socket.getsockname()[1]
        self.url = f"redis://127.0.0.1:{self.port}/0"
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    def _accept_loop(self):
        while not self._stopped:
            try:
                conn, _ = self._socket.accept()
            except OSError:
                continue
            except Exception:
                continue
            import threading

            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            reader = conn.makefile("rb")
            while not self._stopped:
                line = reader.readline()
                if not line:
                    break
                if not line.startswith(b"*"):
                    break
                count = int(line[1:])
                args = []
                for _ in range(count):
                    size_line = reader.readline()
                    size = int(size_line[1:])
                    data = reader.read(size)
                    reader.read(2)
                    args.append(data.decode("utf-8"))
                reply = self._dispatch(args)
                conn.sendall(reply)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch(self, args):
        command = args[0].upper() if args else ""
        if command == "PING":
            return b"+PONG\r\n"
        if command in {"AUTH", "SELECT"}:
            return b"+OK\r\n"
        if command == "INCR":
            with self._lock:
                self._counts[args[1]] = self._counts.get(args[1], 0) + 1
                value = self._counts[args[1]]
            return f":{value}\r\n".encode()
        if command == "EXPIRE":
            return b":1\r\n"
        if command == "TTL":
            return b":60\r\n"
        if command == "DEL":
            removed = 0
            with self._lock:
                for key in args[1:]:
                    if self._counts.pop(key, None) is not None:
                        removed += 1
            return f":{removed}\r\n".encode()
        if command == "GET":
            with self._lock:
                value = self._counts.get(args[1])
            if value is None:
                return b"$-1\r\n"
            raw = str(value).encode()
            return b"$" + str(len(raw)).encode() + b"\r\n" + raw + b"\r\n"
        if command == "KEYS":
            prefix = args[1].rstrip("*") if args else ""
            with self._lock:
                keys = [key for key in self._counts if key.startswith(prefix)]
            parts = [f"*{len(keys)}\r\n".encode()]
            for key in keys:
                raw = key.encode()
                parts.append(b"$" + str(len(raw)).encode() + b"\r\n" + raw + b"\r\n")
            return b"".join(parts)
        return b"-ERR unknown command\r\n"

    def close(self):
        self._stopped = True
        try:
            self._socket.close()
        except OSError:
            pass


def test_redis_backend_shares_counters_and_falls_back_to_memory(monkeypatch):
    from types import SimpleNamespace

    from app.core import rate_limit as rate_limit_module

    server = _FakeRedisServer()
    try:
        monkeypatch.setattr(
            rate_limit_module,
            "get_settings",
            lambda: SimpleNamespace(redis_url=server.url),
        )
        rate_limit_module.reset_backend_cache()
        rate_limit_module.clear_memory_windows()

        # Two separate clients represent two API processes sharing one Redis.
        first = rate_limit_module.RedisRateLimitBackend(server.url)
        second = rate_limit_module.RedisRateLimitBackend(server.url)
        assert first.increment("api:session:shared", 60) == (1, 60)
        assert second.increment("api:session:shared", 60) == (2, 60)
        assert first.increment("api:session:shared", 60) == (3, 60)

        for _ in range(3):
            allowed, _retry = rate_limit_module.consume("api:session:limit", 3, 60)
            assert allowed is True
        allowed, retry_after = rate_limit_module.consume("api:session:limit", 3, 60)
        assert allowed is False
        assert retry_after > 0

        # Unreachable Redis falls back to the per-process memory window.
        monkeypatch.setattr(
            rate_limit_module,
            "get_settings",
            lambda: SimpleNamespace(redis_url="redis://127.0.0.1:1/0"),
        )
        rate_limit_module.reset_backend_cache()
        rate_limit_module.clear_memory_windows()
        for _ in range(2):
            allowed, _retry = rate_limit_module.consume("api:session:fallback", 2, 60)
            assert allowed is True
        allowed, retry_after = rate_limit_module.consume("api:session:fallback", 2, 60)
        assert allowed is False
        assert retry_after > 0
    finally:
        server.close()
        rate_limit_module.reset_backend_cache()
        rate_limit_module.clear_memory_windows()

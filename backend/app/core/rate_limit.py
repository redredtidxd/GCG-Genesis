"""Shared rate limiting backed by Redis (stdlib RESP client, no extra dependency).

When GENESIS_REDIS_URL is configured and reachable, limit counters live in Redis
so every API process and server shares the same limits. If Redis is missing or
fails, the caller falls back to its in-memory limiter and logs a warning once,
so authentication never becomes unavailable because Redis is down.

Supported URL form: redis://[:password@]host[:port][/db]. rediss:// is treated
as unavailable (use a private network or TLS terminator for now).
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from urllib.parse import urlparse

from app.core.config import get_settings

logger = logging.getLogger("genesis.rate_limit")

_PREFIX = "genesis:rl:"


class RedisError(RuntimeError):
    pass


class _RespClient:
    """Minimal synchronous Redis client over a single socket."""

    def __init__(self, host: str, port: int, password: str | None, db: int, timeout: float = 1.5) -> None:
        self.host = host
        self.port = port
        self.password = password
        self.db = db
        self.timeout = timeout
        self._sock: socket.socket | None = None
        self._file = None

    def _connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.settimeout(self.timeout)
        self._sock = sock
        self._file = sock.makefile("rb")
        if self.password:
            self.command("AUTH", self.password)
        if self.db:
            self.command("SELECT", str(self.db))

    def close(self) -> None:
        try:
            if self._file is not None:
                self._file.close()
        except OSError:
            pass
        try:
            if self._sock is not None:
                self._sock.close()
        except OSError:
            pass
        self._file = None
        self._sock = None

    def _encode(self, *args: str) -> bytes:
        parts = [f"*{len(args)}\r\n".encode("ascii")]
        for arg in args:
            raw = arg.encode("utf-8")
            parts.append(f"${len(raw)}\r\n".encode("ascii"))
            parts.append(raw + b"\r\n")
        return b"".join(parts)

    def _read_line(self) -> bytes:
        assert self._file is not None
        line = self._file.readline()
        if not line:
            raise RedisError("connection closed by Redis")
        return line.rstrip(b"\r\n")

    def _read_reply(self):
        line = self._read_line()
        if not line:
            raise RedisError("empty Redis reply")
        kind, body = line[:1], line[1:]
        if kind == b"+":
            return body.decode("utf-8", errors="replace")
        if kind == b"-":
            raise RedisError(body.decode("utf-8", errors="replace"))
        if kind == b":":
            return int(body)
        if kind == b"$":
            length = int(body)
            if length < 0:
                return None
            assert self._file is not None
            data = self._file.read(length)
            self._file.read(2)  # CRLF
            return data.decode("utf-8", errors="replace")
        if kind == b"*":
            count = int(body)
            if count < 0:
                return None
            return [self._read_reply() for _ in range(count)]
        raise RedisError(f"unsupported Redis reply: {line[:40]!r}")

    def command(self, *args: str):
        for attempt in range(2):
            try:
                if self._sock is None:
                    self._connect()
                assert self._sock is not None
                self._sock.sendall(self._encode(*args))
                return self._read_reply()
            except (OSError, RedisError, ValueError):
                self.close()
                if attempt == 1:
                    raise RedisError("Redis request failed") from None
        raise RedisError("Redis request failed")


class RedisRateLimitBackend:
    def __init__(self, url: str) -> None:
        self.url = url
        self._client: _RespClient | None = None
        self._lock = threading.Lock()
        self._down_until = 0.0

    def _get_client(self) -> _RespClient:
        if self._client is None:
            parsed = urlparse(self.url)
            if parsed.scheme not in {"redis", "rediss"}:
                raise RedisError("unsupported GENESIS_REDIS_URL scheme")
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 6379
            password = parsed.password
            db = 0
            if parsed.path and parsed.path.strip("/").isdigit():
                db = int(parsed.path.strip("/"))
            self._client = _RespClient(host, port, password, db)
        return self._client

    def _run(self, *args: str):
        with self._lock:
            if time.monotonic() < self._down_until:
                raise RedisError("Redis temporarily unavailable")
            client = self._get_client()
            try:
                return client.command(*args)
            except RedisError:
                self._client = None
                self._down_until = time.monotonic() + 5.0
                raise

    def ping(self) -> bool:
        try:
            return self._run("PING") == "PONG"
        except RedisError:
            return False

    def increment(self, key: str, window_seconds: int) -> tuple[int, int]:
        full_key = f"{_PREFIX}{key}"
        count = int(self._run("INCR", full_key) or 0)
        if count == 1:
            self._run("EXPIRE", full_key, str(max(1, int(window_seconds))))
        ttl = int(self._run("TTL", full_key) or 0)
        if ttl < 0:
            self._run("EXPIRE", full_key, str(max(1, int(window_seconds))))
            ttl = max(1, int(window_seconds))
        return count, ttl

    def count(self, key: str) -> tuple[int, int]:
        full_key = f"{_PREFIX}{key}"
        count = int(self._run("GET", full_key) or 0)
        if count <= 0:
            return 0, 0
        ttl = int(self._run("TTL", full_key) or 0)
        return count, max(1, ttl)

    def delete(self, key: str) -> None:
        self._run("DEL", f"{_PREFIX}{key}")

    def delete_prefix(self, prefix: str) -> None:
        keys = self._run("KEYS", f"{_PREFIX}{prefix}*") or []
        if keys:
            self._run("DEL", *[str(item) for item in keys])


_backend_lock = threading.Lock()
_backend: RedisRateLimitBackend | None = None
_backend_url: str | None = None


def backend() -> RedisRateLimitBackend | None:
    """Return the Redis backend when GENESIS_REDIS_URL is configured."""

    global _backend, _backend_url
    url = (get_settings().redis_url or "").strip()
    if not url or url.startswith("rediss://"):
        return None
    with _backend_lock:
        if _backend is None or _backend_url != url:
            _backend = RedisRateLimitBackend(url)
            _backend_url = url
        return _backend


def reset_backend_cache() -> None:
    global _backend, _backend_url
    with _backend_lock:
        _backend = None
        _backend_url = None


def redis_status() -> tuple[bool, str]:
    url = (get_settings().redis_url or "").strip()
    if not url:
        return False, "GENESIS_REDIS_URL is not configured; limits are per process."
    if url.startswith("rediss://"):
        return False, "rediss:// is not supported by the built-in Redis client."
    store = backend()
    if store is not None and store.ping():
        return True, "Redis is reachable; shared rate limits are active."
    return False, "Redis is configured but not reachable; in-memory fallback is active."


def clear_redis_counts() -> None:
    store = backend()
    if store is None:
        return
    try:
        store.delete_prefix("")
    except RedisError:
        pass


# Fallback fixed-window counter used when Redis is not configured/reachable.
_memory_lock = threading.Lock()
_memory_windows: dict[str, tuple[int, float]] = {}


def consume(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Count one request against a shared fixed window key.

    Returns (allowed, retry_after_seconds). Uses Redis when available, otherwise
    a bounded per-process counter so a Redis outage never blocks requests.
    """

    store = backend()
    if store is not None:
        try:
            count, ttl = store.increment(key, window_seconds)
            if count > limit:
                return False, max(1, ttl)
            return True, 0
        except RedisError:
            pass
    now = time.monotonic()
    with _memory_lock:
        entry = _memory_windows.get(key)
        if entry is None or entry[1] <= now:
            entry = (0, now + window_seconds)
        count, expires = entry
        count += 1
        _memory_windows[key] = (count, expires)
        if len(_memory_windows) > 10_000:
            for stale in [k for k, (_, exp) in _memory_windows.items() if exp <= now][:2000]:
                _memory_windows.pop(stale, None)
        if count > limit:
            return False, max(1, int(expires - now))
    return True, 0


def clear_memory_windows() -> None:
    with _memory_lock:
        _memory_windows.clear()

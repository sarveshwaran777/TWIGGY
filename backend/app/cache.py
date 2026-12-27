from __future__ import annotations

import asyncio
import json
import queue
import socket
import threading
import time
import uuid
from collections import defaultdict
from typing import Any, Optional
from urllib.parse import urlparse

from app.config import settings

try:
    import redis as sync_redis
    import redis.asyncio as aioredis
except Exception:  # pragma: no cover - optional when redis-py package absent
    sync_redis = None
    aioredis = None


class MinimalRespSyncClient:
    """Thread-safe pooled synchronous Redis RESP2 TCP client used when redis-py is absent."""

    _IDEMPOTENT_CMDS = {"PING", "GET", "SET", "DEL", "EXPIRE", "KEYS"}

    def __init__(self, url: str, timeout: float = 1.5, max_connections: int = 64) -> None:
        parsed = urlparse(url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 6379
        self.password = parsed.password
        self.db = int((parsed.path or "/0").lstrip("/") or "0")
        self.timeout = timeout
        self._pool: queue.LifoQueue[tuple[socket.socket, Any]] = queue.LifoQueue(maxsize=max(4, max_connections))

    def _encode_cmd(self, *args: Any) -> bytes:
        parts = [f"*{len(args)}\r\n".encode("utf-8")]
        for a in args:
            b = str(a).encode("utf-8")
            parts.append(f"${len(b)}\r\n".encode("utf-8") + b + b"\r\n")
        return b"".join(parts)

    def _read_line(self, f) -> bytes:
        line = f.readline()
        if not line:
            raise ConnectionError("Redis connection closed")
        return line[:-2] if line.endswith(b"\r\n") else line.rstrip(b"\n")

    def _read_resp(self, f) -> Any:
        prefix = f.read(1)
        if not prefix:
            raise ConnectionError("Empty RESP response")
        if prefix == b"+":
            return self._read_line(f).decode("utf-8", errors="replace")
        if prefix == b"-":
            raise RuntimeError(self._read_line(f).decode("utf-8", errors="replace"))
        if prefix == b":":
            return int(self._read_line(f))
        if prefix == b"$":
            length = int(self._read_line(f))
            if length == -1:
                return None
            data = f.read(length)
            f.read(2)  # \r\n
            return data.decode("utf-8", errors="replace")
        if prefix == b"*":
            count = int(self._read_line(f))
            if count == -1:
                return None
            return [self._read_resp(f) for _ in range(count)]
        raise RuntimeError(f"Unsupported RESP prefix: {prefix!r}")

    def _open_conn(self) -> tuple[socket.socket, Any]:
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.settimeout(self.timeout)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        f = sock.makefile("rb")
        if self.password:
            sock.sendall(self._encode_cmd("AUTH", self.password))
            self._read_resp(f)
        if self.db:
            sock.sendall(self._encode_cmd("SELECT", self.db))
            self._read_resp(f)
        return (sock, f)

    def _discard_conn(self, sock: socket.socket, f: Any) -> None:
        try:
            f.close()
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass

    def _acquire_conn(self) -> tuple[socket.socket, Any, bool]:
        try:
            sock, f = self._pool.get_nowait()
            return (sock, f, True)
        except queue.Empty:
            sock, f = self._open_conn()
            return (sock, f, False)

    def _release_conn(self, sock: socket.socket, f: Any) -> None:
        try:
            self._pool.put_nowait((sock, f))
        except queue.Full:
            self._discard_conn(sock, f)

    def close_all(self) -> None:
        while True:
            try:
                sock, f = self._pool.get_nowait()
                self._discard_conn(sock, f)
            except queue.Empty:
                break

    def execute(self, *args: Any) -> Any:
        cmd = str(args[0]).upper() if args else ""
        sock, f, from_pool = self._acquire_conn()
        try:
            sock.sendall(self._encode_cmd(*args))
            res = self._read_resp(f)
            self._release_conn(sock, f)
            return res
        except (ConnectionError, OSError):
            self._discard_conn(sock, f)
            if from_pool or cmd in self._IDEMPOTENT_CMDS:
                sock2, f2 = self._open_conn()
                try:
                    sock2.sendall(self._encode_cmd(*args))
                    res = self._read_resp(f2)
                    self._release_conn(sock2, f2)
                    return res
                except Exception:
                    self._discard_conn(sock2, f2)
                    raise
            raise


class CacheAndEventBus:
    """Redis-backed cache, distributed lock manager, and pub/sub bus with safe local fallback."""

    def __init__(self, max_memory_entries: int = 4096) -> None:
        self._redis = None
        self._sync_redis = None
        self._resp_url: str = ""
        self._resp_client: Optional[MinimalRespSyncClient] = None
        self._lock = threading.RLock()
        self._max_memory_entries = max_memory_entries
        self._memory_cache: dict[str, tuple[float, Any]] = {}
        self._memory_locks: dict[str, tuple[float, str]] = {}
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._stats = {
            "hits": 0,
            "misses": 0,
            "writes": 0,
            "invalidations": 0,
            "locks_acquired": 0,
            "redis_ops": 0,
            "redis_errors": 0,
            "rate_limit_redis_ops": 0,
            "rate_limit_fallback_ops": 0,
        }

    def _get_sync_backend(self) -> tuple[str, Any]:
        url = (settings.REDIS_URL or "").strip()
        if not url:
            self._sync_redis = None
            if self._resp_client is not None:
                self._resp_client.close_all()
            self._resp_client = None
            self._resp_url = ""
            return ("memory", None)
        with self._lock:
            if url != self._resp_url:
                self._resp_url = url
                self._sync_redis = None
                if self._resp_client is not None:
                    self._resp_client.close_all()
                self._resp_client = None
                if sync_redis is not None:
                    try:
                        c = sync_redis.from_url(
                            url,
                            decode_responses=True,
                            socket_timeout=1.5,
                            socket_connect_timeout=1.5,
                            max_connections=settings.REDIS_MAX_CONNECTIONS,
                            retry_on_timeout=True,
                        )
                        c.ping()
                        self._sync_redis = c
                    except Exception:
                        self._sync_redis = None
                else:
                    self._resp_client = MinimalRespSyncClient(
                        url,
                        timeout=1.5,
                        max_connections=settings.REDIS_MAX_CONNECTIONS,
                    )
            if self._sync_redis is not None:
                return ("redis_py", self._sync_redis)
            if self._resp_client is not None:
                return ("resp_socket", self._resp_client)
        return ("memory", None)

    async def init(self) -> None:
        if settings.REDIS_URL and aioredis is not None:
            try:
                client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
                await client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        self._get_sync_backend()

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None
        if self._sync_redis is not None:
            try:
                self._sync_redis.close()
            except Exception:
                pass
            self._sync_redis = None
        if self._resp_client is not None:
            self._resp_client.close_all()
            self._resp_client = None

    def mode(self) -> str:
        kind, _ = self._get_sync_backend()
        if self._redis is not None or kind == "redis_py":
            return "redis"
        if kind == "resp_socket":
            return "redis_resp_socket"
        return "in_memory_fallback"

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._stats["hits"] + self._stats["misses"]
            hit_rate = round((self._stats["hits"] / total) * 100.0, 2) if total > 0 else 0.0
            return {
                "mode": self.mode(),
                **self._stats,
                "hit_rate_percent": hit_rate,
                "memory_keys": len(self._memory_cache),
            }

    def reset_all(self) -> None:
        with self._lock:
            self._memory_cache.clear()
            self._memory_locks.clear()
            for k in self._stats:
                self._stats[k] = 0
            if self._resp_client is not None:
                self._resp_client.close_all()

    def get_sync(self, key: str) -> Optional[Any]:
        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                val = client.get(key)
                if val is not None:
                    with self._lock:
                        self._stats["hits"] += 1
                    return json.loads(val)
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                val = client.execute("GET", key)
                if val is not None:
                    with self._lock:
                        self._stats["hits"] += 1
                    return json.loads(val)
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1

        with self._lock:
            entry = self._memory_cache.get(key)
            if not entry:
                self._stats["misses"] += 1
                return None
            expires_at, val = entry
            if expires_at and time.time() > expires_at:
                self._memory_cache.pop(key, None)
                self._stats["misses"] += 1
                return None
            self._stats["hits"] += 1
            return val

    def set_sync(self, key: str, value: Any, ttl_seconds: int = 120) -> None:
        encoded = json.dumps(value)
        with self._lock:
            self._stats["writes"] += 1
            if len(self._memory_cache) >= self._max_memory_entries:
                # Evict oldest key cleanly
                oldest = next(iter(self._memory_cache))
                self._memory_cache.pop(oldest, None)
            expires_at = time.time() + ttl_seconds if ttl_seconds > 0 else 0.0
            self._memory_cache[key] = (expires_at, value)

        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                client.setex(key, max(1, ttl_seconds), encoded)
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                client.execute("SET", key, encoded, "EX", max(1, ttl_seconds))
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1

    def invalidate_prefix_sync(self, prefix: str) -> int:
        removed = 0
        with self._lock:
            keys = [k for k in self._memory_cache if k.startswith(prefix)]
            for k in keys:
                self._memory_cache.pop(k, None)
                removed += 1
            self._stats["invalidations"] += removed

        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                rkeys = list(client.scan_iter(match=f"{prefix}*", count=200))
                if rkeys:
                    client.delete(*rkeys)
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                rkeys = client.execute("KEYS", f"{prefix}*") or []
                if rkeys:
                    client.execute("DEL", *rkeys)
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        return removed

    def acquire_lock_sync(self, lock_key: str, ttl_ms: int = 3000) -> Optional[str]:
        """Acquire a short-lived distributed coordination lock (returns token or None)."""
        token = uuid.uuid4().hex
        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                ok = client.set(lock_key, token, nx=True, px=max(100, ttl_ms))
                if ok:
                    with self._lock:
                        self._stats["locks_acquired"] += 1
                    return token
                return None
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                res = client.execute("SET", lock_key, token, "NX", "PX", max(100, ttl_ms))
                if res == "OK":
                    with self._lock:
                        self._stats["locks_acquired"] += 1
                    return token
                return None
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1

        now = time.time()
        with self._lock:
            existing = self._memory_locks.get(lock_key)
            if existing and existing[0] > now:
                return None
            self._memory_locks[lock_key] = (now + ttl_ms / 1000.0, token)
            self._stats["locks_acquired"] += 1
            return token

    def release_lock_sync(self, lock_key: str, token: Optional[str]) -> None:
        if not token:
            return
        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                cur = client.get(lock_key)
                if cur == token:
                    client.delete(lock_key)
                return
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                cur = client.execute("GET", lock_key)
                if cur == token:
                    client.execute("DEL", lock_key)
                return
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1

        with self._lock:
            existing = self._memory_locks.get(lock_key)
            if existing and existing[1] == token:
                self._memory_locks.pop(lock_key, None)

    def incr_window_sync(self, bucket_key: str, window_seconds: int) -> Optional[int]:
        """Increment a rate-limit window counter in Redis if connected; returns None to trigger local fallback."""
        kind, client = self._get_sync_backend()
        if kind == "redis_py":
            try:
                self._stats["redis_ops"] += 1
                val = int(client.incr(bucket_key))
                if val == 1:
                    client.expire(bucket_key, max(1, window_seconds))
                with self._lock:
                    self._stats["rate_limit_redis_ops"] += 1
                return val
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
                return None
        elif kind == "resp_socket":
            try:
                self._stats["redis_ops"] += 1
                val = int(client.execute("INCR", bucket_key))
                if val == 1:
                    client.execute("EXPIRE", bucket_key, max(1, window_seconds))
                with self._lock:
                    self._stats["rate_limit_redis_ops"] += 1
                return val
            except Exception:
                with self._lock:
                    self._stats["redis_errors"] += 1
                return None
        return None

    def record_rate_limit_fallback(self) -> None:
        with self._lock:
            self._stats["rate_limit_fallback_ops"] += 1

    async def get_json(self, key: str) -> Optional[Any]:
        return self.get_sync(key)

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        self.set_sync(key, value, ttl_seconds=ttl_seconds)

    async def publish_event(self, channel: str, event: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(channel, [])):
            await q.put(event)
        if self._redis is not None:
            try:
                await self._redis.publish(channel, json.dumps(event))
            except Exception:
                pass

    def subscribe(self, channel: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[channel].append(q)
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(channel)
        if subs and q in subs:
            subs.remove(q)


cache_bus = CacheAndEventBus()

from __future__ import annotations

import fnmatch
import socket
import socketserver
import threading
import time
from typing import Any

from fastapi.testclient import TestClient

from app.cache import cache_bus
from app.config import settings
from app.core.rate_limit import rate_limiter
from app.main import app


class _FakeRespStore:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.kv: dict[str, tuple[Any, float | None]] = {}

    def _get_live(self, key: str):
        item = self.kv.get(key)
        if not item:
            return None
        val, exp = item
        if exp is not None and time.time() > exp:
            self.kv.pop(key, None)
            return None
        return val

    def handle(self, parts: list[str]) -> bytes:
        cmd = parts[0].upper()
        with self.lock:
            if cmd == "PING":
                return b"+PONG\r\n"
            if cmd in {"AUTH", "SELECT"}:
                return b"+OK\r\n"
            if cmd == "GET":
                val = self._get_live(parts[1])
                if val is None:
                    return b"$-1\r\n"
                s = str(val).encode("utf-8")
                return f"${len(s)}\r\n".encode("utf-8") + s + b"\r\n"
            if cmd == "SET":
                key, val = parts[1], parts[2]
                nx = False
                ttl: float | None = None
                i = 3
                while i < len(parts):
                    opt = parts[i].upper()
                    if opt == "NX":
                        nx = True
                        i += 1
                    elif opt == "EX" and i + 1 < len(parts):
                        ttl = time.time() + int(parts[i + 1])
                        i += 2
                    elif opt == "PX" and i + 1 < len(parts):
                        ttl = time.time() + int(parts[i + 1]) / 1000.0
                        i += 2
                    else:
                        i += 1
                if nx and self._get_live(key) is not None:
                    return b"$-1\r\n"
                self.kv[key] = (val, ttl)
                return b"+OK\r\n"
            if cmd == "INCR":
                key = parts[1]
                cur = self._get_live(key)
                nxt = (int(cur) if cur is not None else 0) + 1
                exp = self.kv[key][1] if key in self.kv else None
                self.kv[key] = (str(nxt), exp)
                return f":{nxt}\r\n".encode("utf-8")
            if cmd == "EXPIRE":
                key, sec = parts[1], int(parts[2])
                if key not in self.kv:
                    return b":0\r\n"
                self.kv[key] = (self.kv[key][0], time.time() + sec)
                return b":1\r\n"
            if cmd == "KEYS":
                pat = parts[1]
                matched = [k for k in list(self.kv.keys()) if self._get_live(k) is not None and fnmatch.fnmatch(k, pat)]
                out = [f"*{len(matched)}\r\n".encode("utf-8")]
                for k in matched:
                    kb = k.encode("utf-8")
                    out.append(f"${len(kb)}\r\n".encode("utf-8") + kb + b"\r\n")
                return b"".join(out)
            if cmd == "DEL":
                cnt = 0
                for k in parts[1:]:
                    if self.kv.pop(k, None) is not None:
                        cnt += 1
                return f":{cnt}\r\n".encode("utf-8")
            return b"-ERR unknown command\r\n"


def _make_resp_server(store: _FakeRespStore):
    active_sockets: set = set()
    active_lock = threading.Lock()

    class Handler(socketserver.StreamRequestHandler):
        def setup(self):
            with active_lock:
                active_sockets.add(self.request)
            super().setup()

        def finish(self):
            with active_lock:
                active_sockets.discard(self.request)
            try:
                super().finish()
            except OSError:
                pass

        def handle(self):
            while True:
                try:
                    line = self.rfile.readline()
                except OSError:
                    break
                if not line:
                    break
                if line.startswith(b"*"):
                    argc = int(line[1:].strip())
                    args = []
                    for _ in range(argc):
                        sz = int(self.rfile.readline()[1:].strip())
                        arg = self.rfile.read(sz).decode("utf-8")
                        self.rfile.read(2)
                        args.append(arg)
                    self.wfile.write(store.handle(args))
                    self.wfile.flush()

    class ThreadedTCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True

        def server_close(self):
            super().server_close()
            with active_lock:
                socks = list(active_sockets)
                active_sockets.clear()
            for s in socks:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass

    return ThreadedTCP(("127.0.0.1", 0), Handler)


def test_redis_resp_cache_locks_rate_limit_and_failover():
    store = _FakeRespStore()
    srv = _make_resp_server(store)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    old_redis = settings.REDIS_URL
    old_limit = settings.RATE_LIMIT_PER_MINUTE
    old_enabled = settings.RATE_LIMIT_ENABLED
    cache_bus.reset_all()
    rate_limiter.reset()

    try:
        settings.REDIS_URL = f"redis://127.0.0.1:{port}/0"

        # 1. Cache read/write/hit-rate + prefix invalidation over real TCP RESP2 socket
        cache_bus.set_sync("search:blore:veg", {"count": 12}, ttl_seconds=60)
        cache_bus._memory_cache.clear()  # Force read directly from TCP RESP server!
        assert cache_bus.get_sync("search:blore:veg") == {"count": 12}
        assert cache_bus.get_sync("search:missing") is None
        st = cache_bus.stats()
        assert st["mode"] in {"redis", "redis_resp_socket"}
        assert st["redis_ops"] >= 3
        assert st["hits"] >= 1 and st["misses"] >= 1

        cache_bus.invalidate_prefix_sync("search:")
        assert cache_bus.get_sync("search:blore:veg") is None

        # 2. Distributed lock mutual exclusion
        tok1 = cache_bus.acquire_lock_sync("lock:sim_test", ttl_ms=5000)
        tok2 = cache_bus.acquire_lock_sync("lock:sim_test", ttl_ms=5000)
        assert tok1 is not None and tok2 is None
        cache_bus.release_lock_sync("lock:sim_test", tok1)
        tok3 = cache_bus.acquire_lock_sync("lock:sim_test", ttl_ms=5000)
        assert tok3 is not None
        cache_bus.release_lock_sync("lock:sim_test", tok3)

        # 3. Distributed rate limiting over Redis
        settings.RATE_LIMIT_ENABLED = True
        settings.RATE_LIMIT_PER_MINUTE = 3
        with TestClient(app) as client:
            tok = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
            hdr = {"Authorization": f"Bearer {tok}"}
            codes = [client.get("/api/v1/profile", headers=hdr).status_code for _ in range(4)]
            assert codes == [200, 200, 200, 429]
            assert cache_bus.stats()["rate_limit_redis_ops"] >= 4

            # 4. Shut down Redis TCP server mid-flight -> automatic failover without crashes!
            srv.shutdown()
            srv.server_close()

            tok_failover = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
            hdr_f = {"Authorization": f"Bearer {tok_failover}"}
            res_ok = client.get("/api/v1/profile", headers=hdr_f)
            assert res_ok.status_code == 200
            assert cache_bus.stats()["redis_errors"] >= 1
            assert cache_bus.stats()["rate_limit_fallback_ops"] >= 1
    finally:
        settings.REDIS_URL = old_redis
        settings.RATE_LIMIT_PER_MINUTE = old_limit
        settings.RATE_LIMIT_ENABLED = old_enabled
        cache_bus.reset_all()
        rate_limiter.reset()
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass

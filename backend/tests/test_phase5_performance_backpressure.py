from __future__ import annotations

import socketserver
import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from app.cache import MinimalRespSyncClient
from app.config import settings
from app.core import middleware as mw_mod
from app.core.observability import metrics_registry
from app.core.rate_limit import rate_limiter
from app.database import engine, pool_status
from app.main import app, handle_db_pool_overload


def _start_local_resp_server():
    kv: dict[str, str] = {}
    lock = threading.Lock()

    class Handler(socketserver.StreamRequestHandler):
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
                    cmd = args[0].upper()
                    with lock:
                        if cmd == "PING":
                            resp = b"+PONG\r\n"
                        elif cmd == "SET":
                            kv[args[1]] = args[2]
                            resp = b"+OK\r\n"
                        elif cmd == "GET":
                            v = kv.get(args[1])
                            if v is None:
                                resp = b"$-1\r\n"
                            else:
                                b = v.encode("utf-8")
                                resp = f"${len(b)}\r\n".encode("utf-8") + b + b"\r\n"
                        else:
                            resp = b"+OK\r\n"
                    self.wfile.write(resp)
                    self.wfile.flush()

    class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 128

    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_database_pool_sizing_headroom():
    info = pool_status()
    assert info["pool_class"] == "QueuePool"
    # Ensure SQLite file & PostgreSQL both allocate >= 32 base pooled slots (not default 5+10)
    assert info["size"] >= 32


def test_minimal_resp_client_socket_pooling_and_reconnect():
    srv = _start_local_resp_server()
    port = srv.server_address[1]
    url = f"redis://127.0.0.1:{port}/0"
    client = MinimalRespSyncClient(url, timeout=1.5, max_connections=16)

    def _op(i: int) -> str | None:
        client.execute("SET", f"pool:k:{i}", f"v{i}", "EX", 30)
        return client.execute("GET", f"pool:k:{i}")

    try:
        with ThreadPoolExecutor(max_workers=24) as pool:
            vals = list(pool.map(_op, range(48)))
        assert vals == [f"v{i}" for i in range(48)]
        assert client._pool.qsize() <= 16

        # Simulate stale pooled socket closed remotely; idempotent GET must transparently reconnect
        sock, f, from_pool = client._acquire_conn()
        assert from_pool is True
        sock.close()
        f.close()
        client._release_conn(sock, f)
        assert client.execute("GET", "pool:k:0") == "v0"
    finally:
        client.close_all()
        srv.shutdown()
        srv.server_close()


def test_backpressure_503_and_health_probe_exemption():
    old_max = settings.MAX_IN_FLIGHT_REQUESTS
    old_rl = settings.RATE_LIMIT_ENABLED
    rate_limiter.reset()
    settings.RATE_LIMIT_ENABLED = False
    settings.MAX_IN_FLIGHT_REQUESTS = 5

    before_rejects = metrics_registry.snapshot()["overload_rejections"]
    try:
        with TestClient(app) as client:
            with mw_mod._inflight_lock:
                mw_mod._inflight_requests = 5
            try:
                shed = client.get("/api/v1/restaurants?city=Bengaluru&limit=5")
                assert shed.status_code == 503
                assert shed.headers.get("retry-after") == "1"
                assert "backpressure" in shed.json()["detail"].lower()

                # Health probes must stay responsive even during backpressure shedding
                live = client.get("/api/v1/health/live")
                assert live.status_code == 200
            finally:
                with mw_mod._inflight_lock:
                    mw_mod._inflight_requests = 0

        after_rejects = metrics_registry.snapshot()["overload_rejections"]
        assert after_rejects >= before_rejects + 1
    finally:
        settings.MAX_IN_FLIGHT_REQUESTS = old_max
        settings.RATE_LIMIT_ENABLED = old_rl


def test_db_pool_timeout_maps_to_graceful_503():
    import asyncio
    from starlette.requests import Request

    req = Request({"type": "http", "method": "GET", "path": "/api/v1/restaurants", "headers": []})
    resp = asyncio.run(handle_db_pool_overload(req, SQLAlchemyTimeoutError("QueuePool limit reached")))
    assert resp.status_code == 503
    assert resp.headers.get("retry-after") == "2"


def test_unfiltered_restaurant_search_sql_pushdown():
    observed_sql: list[str] = []

    def _cap(conn, cursor, statement, parameters, context, executemany):
        if "FROM restaurants" in statement:
            observed_sql.append(statement)

    event.listen(engine, "before_cursor_execute", _cap)
    try:
        with TestClient(app) as client:
            r = client.get("/api/v1/restaurants?city=Bengaluru&limit=5")
            assert r.status_code == 200
            assert len(r.json()) == 5
    finally:
        event.remove(engine, "before_cursor_execute", _cap)

    assert any("LIMIT" in sql.upper() for sql in observed_sql)


def test_restaurant_delivery_time_max_eta_filter():
    with TestClient(app) as client:
        all_blr = client.get("/api/v1/restaurants?city=Bengaluru&limit=30").json()
        assert len(all_blr) == 20
        fast = client.get("/api/v1/restaurants?city=Bengaluru&max_eta=35&limit=30").json()
        assert 0 < len(fast) < len(all_blr)
        assert all(r["eta_minutes"] is not None and r["eta_minutes"] <= 35 for r in fast)

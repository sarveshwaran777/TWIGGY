from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
MCP_DIR = ROOT_DIR / "mcp-server"
FRONTEND_DIR = ROOT_DIR / "frontend"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _MiniRespStore:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.kv: dict[str, tuple[Any, float | None]] = {}

    def _get(self, k: str):
        item = self.kv.get(k)
        if not item:
            return None
        v, exp = item
        if exp is not None and time.time() > exp:
            self.kv.pop(k, None)
            return None
        return v

    def handle(self, parts: list[str]) -> bytes:
        import fnmatch

        cmd = parts[0].upper()
        with self.lock:
            if cmd == "PING":
                return b"+PONG\r\n"
            if cmd in {"AUTH", "SELECT"}:
                return b"+OK\r\n"
            if cmd == "GET":
                v = self._get(parts[1])
                if v is None:
                    return b"$-1\r\n"
                b = str(v).encode("utf-8")
                return f"${len(b)}\r\n".encode("utf-8") + b + b"\r\n"
            if cmd == "SET":
                k, v = parts[1], parts[2]
                nx, ttl, i = False, None, 3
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
                if nx and self._get(k) is not None:
                    return b"$-1\r\n"
                self.kv[k] = (v, ttl)
                return b"+OK\r\n"
            if cmd == "INCR":
                k = parts[1]
                cur = self._get(k)
                nxt = (int(cur) if cur is not None else 0) + 1
                exp = self.kv[k][1] if k in self.kv else None
                self.kv[k] = (str(nxt), exp)
                return f":{nxt}\r\n".encode("utf-8")
            if cmd == "EXPIRE":
                k, sec = parts[1], int(parts[2])
                if k not in self.kv:
                    return b":0\r\n"
                self.kv[k] = (self.kv[k][0], time.time() + sec)
                return b":1\r\n"
            if cmd == "KEYS":
                pat = parts[1]
                matched = [k for k in list(self.kv.keys()) if self._get(k) is not None and fnmatch.fnmatch(k, pat)]
                out = [f"*{len(matched)}\r\n".encode("utf-8")]
                for k in matched:
                    kb = k.encode("utf-8")
                    out.append(f"${len(kb)}\r\n".encode("utf-8") + kb + b"\r\n")
                return b"".join(out)
            if cmd == "DEL":
                cnt = sum(1 for k in parts[1:] if self.kv.pop(k, None) is not None)
                return f":{cnt}\r\n".encode("utf-8")
            return b"-ERR unsupported\r\n"


def _start_resp_server(store: _MiniRespStore):
    active_sockets: set = set()
    active_lock = threading.Lock()

    class Handler(socketserver.StreamRequestHandler):
        def setup(self):
            try:
                self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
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
        request_queue_size = 256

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

    srv = ThreadedTCP(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _wait_http(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    with httpx.Client(timeout=2.0, trust_env=False) as client:
        while time.time() < deadline:
            try:
                r = client.get(url)
                if r.status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.25)
    raise TimeoutError(f"Timed out waiting for {url}")


def _mcp_rpc(client: httpx.Client, mcp_url: str, token: str, payload: dict[str, Any], session_id: str | None = None) -> tuple[int, dict[str, Any], str | None]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "x-mcp-client": "live-http-e2e",
    }
    if session_id:
        headers["mcp-session-id"] = session_id
    r = client.post(mcp_url, headers=headers, json=payload)
    sid = r.headers.get("mcp-session-id") or session_id
    text = r.text
    parsed: dict[str, Any] = {}
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        for line in text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    parsed = json.loads(raw)
    elif text:
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = {"raw": text}
    return r.status_code, parsed, sid


def run_live_http_e2e() -> dict[str, Any]:
    api_port = _free_port()
    mcp_port = _free_port()
    web_port = _free_port()

    resp_store = _MiniRespStore()
    resp_srv = _start_resp_server(resp_store)
    resp_port = resp_srv.server_address[1]
    redis_url = f"redis://127.0.0.1:{resp_port}/0"

    api_url = f"http://127.0.0.1:{api_port}"
    mcp_url = f"http://127.0.0.1:{mcp_port}/mcp"
    web_url = f"http://127.0.0.1:{web_port}"

    common_env = {
        **os.environ,
        "REDIS_URL": redis_url,
        "SIMULATOR_ENABLED": "false",
        "RATE_LIMIT_ENABLED": "true",
        "RATE_LIMIT_PER_MINUTE": "500",
        "AUTH_RATE_LIMIT_PER_MINUTE": "120",
        "BACKEND_URL": api_url,
        "MCP_PORT": str(mcp_port),
        "MCP_HOST": "127.0.0.1",
        "PORT": str(web_port),
        "NEXT_PUBLIC_API_URL": api_url,
        "NEXT_PUBLIC_MCP_URL": mcp_url,
    }
    backend_env = {**common_env}
    mcp_env = {**common_env, "PORT": str(mcp_port)}

    backend_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
            "--backlog",
            "2048",
        ],
        cwd=str(BACKEND_DIR),
        env=backend_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    mcp_proc = None
    web_proc = None
    checks: list[dict[str, Any]] = []

    try:
        _wait_http(f"{api_url}/api/v1/health/ready", timeout=30.0)
        mcp_proc = subprocess.Popen(
            ["node", "dist/index.js"],
            cwd=str(MCP_DIR),
            env=mcp_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_http(f"http://127.0.0.1:{mcp_port}/health", timeout=20.0)

        next_bin = FRONTEND_DIR / "node_modules" / "next" / "dist" / "bin" / "next"
        web_cmd = ["node", str(next_bin), "start", "-H", "127.0.0.1", "-p", str(web_port)]
        web_proc = subprocess.Popen(
            web_cmd,
            cwd=str(FRONTEND_DIR),
            env=common_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_http(f"{web_url}/", timeout=35.0)

        with httpx.Client(timeout=15.0, trust_env=False) as client:
            # 1. Authentication lifecycle over real HTTP
            email = f"live_{os.urandom(4).hex()}@example.com"
            reg = client.post(
                f"{api_url}/api/v1/auth/register",
                json={
                    "email": email,
                    "password": "StrongLivePassword123!",
                    "full_name": "Live HTTP Tester",
                    "city": "Bengaluru",
                    "diet": "veg",
                    "allergens": ["peanut"],
                    "default_budget": 600,
                },
            )
            assert reg.status_code in {200, 201}, f"reg={reg.status_code} {reg.text}"
            reg_tok = reg.json()["token"]
            log_res = client.post(f"{api_url}/api/v1/auth/login", json={"email": email, "password": "StrongLivePassword123!"})
            assert log_res.status_code == 200
            tok1 = log_res.json()["token"]
            ref_res = client.post(f"{api_url}/api/v1/auth/refresh", headers={"Authorization": f"Bearer {tok1}"})
            assert ref_res.status_code == 200
            tok = ref_res.json()["token"]
            # Old token revoked on refresh
            assert client.get(f"{api_url}/api/v1/profile", headers={"Authorization": f"Bearer {tok1}"}).status_code == 401
            hdr = {"Authorization": f"Bearer {tok}"}
            checks.append({"flow": "authentication_register_login_refresh", "passed": True})

            # 2. Restaurant search + menu retrieval + Redis RESP caching
            r_list = client.get(f"{api_url}/api/v1/restaurants?city=Bengaluru&diet=veg", headers=hdr)
            assert r_list.status_code == 200 and len(r_list.json()) > 0
            m_cold = client.get(f"{api_url}/api/v1/restaurants/R001/menu", headers=hdr)
            m_warm = client.get(f"{api_url}/api/v1/restaurants/R001/menu", headers=hdr)
            assert m_cold.status_code == 200 and len(m_warm.json()) == 25
            h_stat = client.get(f"{api_url}/api/v1/health").json()
            assert h_stat["cache"]["mode"] in {"redis", "redis_resp_socket"} and h_stat["cache"]["hits"] >= 1
            checks.append({"flow": "restaurant_search_menu_redis_cache", "passed": True, "cache_hits": h_stat["cache"]["hits"]})

            # 3. Allergy Shield + prompt-injected trust evaluation
            blk_peanut = client.post(f"{api_url}/api/v1/cart/items", headers=hdr, json={"dish_id": "D0010", "quantity": 1})
            blk_meat = client.post(f"{api_url}/api/v1/cart/items", headers=hdr, json={"dish_id": "D0002", "quantity": 1})
            assert blk_peanut.status_code == 422 and blk_meat.status_code == 422
            checks.append({"flow": "allergy_shield_and_diet_blocks", "passed": True})

            # 4. Multi-turn Genie Chat over live HTTP
            g1 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr, json={"message": "Find spicy vegetarian food under 350"}).json()
            g2 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr, json={"session_id": g1["session_id"], "message": "Add two"}).json()
            assert len(g1["recommendations"]) > 0 and bool(g2.get("clarifying_question"))
            checks.append({"flow": "genie_multi_turn_chat", "passed": True, "recs": len(g1["recommendations"])})

            # 5. Cart -> Stage-1 Preview -> Stage-2 Confirmation -> Replay guard + Sandbox Payment & Signed Webhook + Refund
            client.post(f"{api_url}/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1, "replace_existing_restaurant_cart": True})
            cart_out = client.get(f"{api_url}/api/v1/cart", headers=hdr).json()
            prev = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr, json={}).json()
            assert prev["tax_amount"] > 0 and cart_out["total_amount"] == prev["total_amount"]
            ord_r = client.post(f"{api_url}/api/v1/orders", headers=hdr, json={"confirmation_id": prev["confirmation_id"], "approved": True})
            assert ord_r.status_code == 201
            order_id = ord_r.json()["id"]
            replay_r = client.post(f"{api_url}/api/v1/orders", headers=hdr, json={"confirmation_id": prev["confirmation_id"], "approved": True})
            assert replay_r.status_code == 409

            pi = client.post(f"{api_url}/api/v1/payments/intents", headers=hdr, json={"order_id": order_id}).json()
            ts = int(time.time())
            wh_secret = os.environ.get("LOCAL_WEBHOOK_SECRET", "dev-only-webhook-signing-secret-2026")
            wh_bytes = json.dumps({"event_id": f"evt_live_{os.urandom(4).hex()}", "event_type": "payment.captured", "provider_intent_id": pi["provider_intent_id"]}).encode("utf-8")
            sig_hex = hmac.new(wh_secret.encode("utf-8"), f"{ts}.".encode("utf-8") + wh_bytes, hashlib.sha256).hexdigest()
            wh_ok = client.post(f"{api_url}/api/v1/webhooks/payments/local_sandbox", content=wh_bytes, headers={"X-Twiggy-Signature": f"t={ts},v1={sig_hex}"})
            assert wh_ok.status_code == 200 and wh_ok.json()["reconciled"] is True
            can_r = client.post(f"{api_url}/api/v1/orders/{order_id}/cancel", headers=hdr, json={"reason": "Live HTTP E2E cancel refund"})
            assert can_r.status_code == 200
            pay_stat = client.get(f"{api_url}/api/v1/payments/orders/{order_id}", headers=hdr).json()
            assert pay_stat["payments"][0]["status"] == "REFUNDED" and len(pay_stat["refunds"]) == 1
            checks.append({"flow": "checkout_payment_webhook_refund", "passed": True})

            # 6. Failed Payment Recovery (never auto-places replacement!)
            client.post(f"{api_url}/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
            p2 = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr, json={}).json()
            o2_id = client.post(f"{api_url}/api/v1/orders", headers=hdr, json={"confirmation_id": p2["confirmation_id"], "approved": True}).json()["id"]
            pi2 = client.post(f"{api_url}/api/v1/payments/intents", headers=hdr, json={"order_id": o2_id}).json()
            fail_res = client.post(f"{api_url}/api/v1/payments/{pi2['id']}/confirm", headers=hdr, json={"simulate_fail": True}).json()
            assert fail_res["status"] == "FAILED"
            rec_res = client.post(f"{api_url}/api/v1/recovery/{o2_id}", headers=hdr, json={}).json()
            assert rec_res["failure_classification"] == "PAYMENT_FAILURE" and rec_res["auto_placed"] is False and len(rec_res["candidates"]) > 0
            checks.append({"flow": "failed_payment_and_order_recovery", "passed": True})

            # 7. Group Ordering privacy & conflict isolation
            u2_tok = client.post(f"{api_url}/api/v1/eval/token", json={"diet": "jain", "allergens": ["dairy"], "city": "Bengaluru", "budget": 500}).json()["token"]
            u2_hdr = {"Authorization": f"Bearer {u2_tok}"}
            grp = client.post(f"{api_url}/api/v1/groups", headers=hdr, json={"name": "Live Group", "city": "Bengaluru"}).json()
            client.post(f"{api_url}/api/v1/groups/{grp['group_id']}/join", headers=u2_hdr, json={"invite_token": grp["invite_token"]})
            g_det = client.get(f"{api_url}/api/v1/groups/{grp['group_id']}", headers=hdr).json()
            assert all("my_diet" not in m for m in g_det["members"] if not m["is_self"])
            assert client.post(f"{api_url}/api/v1/groups/{grp['group_id']}/items", headers=hdr, json={"dish_id": "D0453", "shared_across_group": True}).status_code == 422
            checks.append({"flow": "group_ordering_privacy_and_conflicts", "passed": True})

            # 8. External MCP Streamable HTTP + shared Redis + shared user cart sync
            unauth = client.post(mcp_url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            assert unauth.status_code == 401
            sc, _, sid = _mcp_rpc(
                client,
                mcp_url,
                tok,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "live-e2e", "version": "1.0"}},
                },
            )
            assert sc == 200 and sid
            _mcp_rpc(client, mcp_url, tok, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
            sc_list, lst, _ = _mcp_rpc(client, mcp_url, tok, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
            assert sc_list == 200 and len(lst["result"]["tools"]) == 8

            # Hijack test across user 2
            sc_hijack, _, _ = _mcp_rpc(client, mcp_url, u2_tok, {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}}, sid)
            assert sc_hijack == 403

            # Execute add_to_cart via MCP and verify live REST cart synchronization
            _, mcp_add, _ = _mcp_rpc(client, mcp_url, tok, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "add_to_cart", "arguments": {"dish_id": "D0453", "quantity": 2}}}, sid)
            assert mcp_add["result"]["structuredContent"]["item_count"] == 2
            rest_cart = client.get(f"{api_url}/api/v1/cart", headers=hdr).json()
            assert rest_cart["item_count"] == 2
            checks.append({"flow": "mcp_streamable_http_and_cart_sync", "passed": True, "tools_count": 8})

            # 9. Redis interruption resilience over live HTTP servers
            resp_srv.shutdown()
            resp_srv.server_close()
            assert client.get(f"{api_url}/api/v1/restaurants?city=Mumbai&limit=5", headers=hdr).status_code == 200
            sc_after, _, _ = _mcp_rpc(client, mcp_url, tok, {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "view_cart", "arguments": {}}}, sid)
            assert sc_after == 200
            checks.append({"flow": "redis_unavailable_graceful_fallback", "passed": True})

            # 10. Next.js live HTTP routes
            routes_ok = True
            for route in ["/", "/restaurants", "/genie", "/onboarding", "/orders/preview", "/orders/payment", "/recovery", "/admin", "/pilot"]:
                rr = client.get(f"{web_url}{route}")
                if rr.status_code != 200:
                    routes_ok = False
            assert routes_ok
            checks.append({"flow": "nextjs_live_http_routes", "passed": True, "routes_checked": 9})

            # Logout cleanup
            assert client.post(f"{api_url}/api/v1/auth/logout", headers=hdr).status_code == 200
            assert client.post(f"{api_url}/api/v1/auth/logout", headers={"Authorization": f"Bearer {reg_tok}"}).status_code == 200

        report = {
            "mode": "live_multi_process_http_loopback",
            "endpoints": {"api_url": api_url, "mcp_url": mcp_url, "web_url": web_url, "redis_resp_url": redis_url},
            "total_checks": len(checks),
            "passed": sum(1 for c in checks if c["passed"]),
            "checks": checks,
        }
        (REPORTS_DIR / "live_http_e2e_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        for p in (web_proc, mcp_proc, backend_proc):
            if p is not None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()
        try:
            resp_srv.shutdown()
            resp_srv.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    print(json.dumps(run_live_http_e2e(), indent=2))

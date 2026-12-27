from __future__ import annotations

import argparse
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import psutil

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from app.cache import cache_bus  # noqa: E402
from app.config import settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.database import SessionLocal, pool_status  # noqa: E402
from app.main import app  # noqa: E402
from app.seed.importer import run_seed  # noqa: E402

try:
    from eval.live_http_e2e import _MiniRespStore, _free_port, _start_resp_server, _wait_http
except Exception:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from live_http_e2e import _MiniRespStore, _free_port, _start_resp_server, _wait_http


BASELINE_CONCURRENCY_8 = {
    "restaurant_search": {"throughput_rps": 16.55, "p50_ms": 454.96},
    "menu_retrieval": {"throughput_rps": 6.11, "p50_ms": 1266.29},
    "checkout_end_to_end": {"throughput_rps": 7.51, "p50_ms": 845.63},
    "genie_chat_turn": {"throughput_rps": 0.36, "p50_ms": 21646.51},
}


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil((p / 100.0) * len(s)) - 1))
    return round(s[idx], 2)


_tls = threading.local()


def _get_client(live_base_url: str | None) -> Any:
    c = getattr(_tls, "client", None)
    if c is None:
        if live_base_url:
            limits = httpx.Limits(max_connections=128, max_keepalive_connections=64)
            c = httpx.Client(base_url=live_base_url, timeout=30.0, limits=limits, trust_env=False)
        else:
            c = TestClient(app)
        _tls.client = c
    return c


def run_load_suite(live_http: bool = False, workers: int = 1) -> dict[str, Any]:
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()

    resp_srv = None
    backend_proc = None
    live_base_url: str | None = None
    old_rl = settings.RATE_LIMIT_ENABLED

    if live_http:
        api_port = _free_port()
        resp_srv = _start_resp_server(_MiniRespStore())
        resp_port = resp_srv.server_address[1]
        redis_url = f"redis://127.0.0.1:{resp_port}/0"
        live_base_url = f"http://127.0.0.1:{api_port}"
        env = {
            **os.environ,
            "SIMULATOR_ENABLED": "false",
            "RATE_LIMIT_ENABLED": "false",
            "REDIS_URL": redis_url,
            "DB_POOL_SIZE": "32",
            "DB_MAX_OVERFLOW": "68",
            "REDIS_MAX_CONNECTIONS": "64",
            "MAX_IN_FLIGHT_REQUESTS": "256",
        }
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
                "--workers",
                str(max(1, workers)),
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_http(f"{live_base_url}/api/v1/health/ready", timeout=30.0)
        boot_client = httpx.Client(base_url=live_base_url, timeout=15.0, trust_env=False)
    else:
        settings.SIMULATOR_ENABLED = False
        settings.RATE_LIMIT_ENABLED = False
        rate_limiter.reset()
        cache_bus.reset_all()
        boot_client = TestClient(app)

    try:
        tokens: list[str] = []
        for city in ["Bengaluru", "Mumbai", "Delhi", "Hyderabad"]:
            t = boot_client.post(
                "/api/v1/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": city, "budget": 600},
            ).json()["token"]
            tokens.append(t)

        # Pre-mint a pool of isolated users so authenticated_checkout measures checkout without repeated eval minting
        auth_checkout_tokens = [
            boot_client.post(
                "/api/v1/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 600},
            ).json()["token"]
            for _ in range(100)
        ]

        proc = psutil.Process(backend_proc.pid if backend_proc else os.getpid())

        def _get_server_telemetry() -> dict[str, Any]:
            if live_http:
                h = boot_client.get("/api/v1/health").json()
                return {
                    "cache": h.get("cache", {}),
                    "db_pool": h.get("database", {}),
                }
            return {"cache": cache_bus.stats(), "db_pool": pool_status()}

        def _bench(tier_c: int, name: str, count: int, fn) -> dict[str, Any]:
            latencies: list[float] = []
            errors = 0
            lock_errors = 0
            before = _get_server_telemetry()["cache"]
            proc.cpu_percent(interval=None)
            t0 = time.perf_counter()

            def _wrapped(idx: int) -> tuple[float, bool, bool]:
                try:
                    return fn(idx)
                except Exception as exc:
                    return (0.0, False, "locked" in str(exc).lower())

            with ThreadPoolExecutor(max_workers=tier_c) as pool:
                futs = [pool.submit(_wrapped, i) for i in range(count)]
                for f in futs:
                    dt, ok, is_lock = f.result()
                    if dt > 0:
                        latencies.append(dt)
                    if not ok:
                        errors += 1
                    if is_lock:
                        lock_errors += 1

            total_sec = max(0.001, time.perf_counter() - t0)
            cpu_pct = round(proc.cpu_percent(interval=None), 1)
            mem_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
            after_tel = _get_server_telemetry()
            after = after_tel["cache"]
            d_hits = after.get("hits", 0) - before.get("hits", 0)
            d_misses = after.get("misses", 0) - before.get("misses", 0)
            hit_rate = round((d_hits / max(1, d_hits + d_misses)) * 100.0, 2) if (d_hits + d_misses) > 0 else 0.0

            return {
                "concurrency": tier_c,
                "workload": name,
                "requests": count,
                "errors": errors,
                "error_rate_percent": round((errors / max(1, count)) * 100.0, 2),
                "lock_contention_errors": lock_errors,
                "duration_sec": round(total_sec, 3),
                "throughput_rps": round(count / total_sec, 2),
                "latency_ms": {
                    "p50": _pct(latencies, 50),
                    "p95": _pct(latencies, 95),
                    "p99": _pct(latencies, 99),
                    "max": round(max(latencies) if latencies else 0.0, 2),
                },
                "cpu_percent": cpu_pct,
                "memory_rss_mb": mem_mb,
                "cache_hits": d_hits,
                "cache_misses": d_misses,
                "cache_hit_rate_percent": hit_rate,
                "db_pool": after_tel["db_pool"],
            }

        def do_search(i: int) -> tuple[float, bool, bool]:
            hdr = {"Authorization": f"Bearer {tokens[i % len(tokens)]}"}
            c = _get_client(live_base_url)
            t0 = time.perf_counter()
            r = c.get("/api/v1/restaurants?city=Bengaluru&limit=25", headers=hdr)
            return ((time.perf_counter() - t0) * 1000.0, r.status_code == 200, r.status_code >= 500)

        def do_menu(i: int) -> tuple[float, bool, bool]:
            hdr = {"Authorization": f"Bearer {tokens[i % len(tokens)]}"}
            rid = f"R{(i % 20) + 1:03d}"
            c = _get_client(live_base_url)
            t0 = time.perf_counter()
            r = c.get(f"/api/v1/restaurants/{rid}/menu", headers=hdr)
            return ((time.perf_counter() - t0) * 1000.0, r.status_code == 200, r.status_code >= 500)

        def do_genie(i: int) -> tuple[float, bool, bool]:
            hdr = {"Authorization": f"Bearer {tokens[i % len(tokens)]}"}
            c = _get_client(live_base_url)
            t0 = time.perf_counter()
            r = c.post("/api/v1/genie/chat", headers=hdr, json={"message": "Find vegetarian food under 350"})
            return ((time.perf_counter() - t0) * 1000.0, r.status_code == 200, r.status_code >= 500)

        def do_checkout_auth(i: int) -> tuple[float, bool, bool]:
            c = _get_client(live_base_url)
            hdr = {"Authorization": f"Bearer {auth_checkout_tokens[i % len(auth_checkout_tokens)]}"}
            t0 = time.perf_counter()
            a = c.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
            p = c.post("/api/v1/orders/preview", headers=hdr, json={})
            if a.status_code != 200 or p.status_code != 200:
                return ((time.perf_counter() - t0) * 1000.0, False, max(a.status_code, p.status_code) >= 500)
            o = c.post("/api/v1/orders", headers=hdr, json={"confirmation_id": p.json()["confirmation_id"], "approved": True})
            return ((time.perf_counter() - t0) * 1000.0, o.status_code == 201, o.status_code >= 500)

        def do_checkout_with_token(i: int) -> tuple[float, bool, bool]:
            c = _get_client(live_base_url)
            t0 = time.perf_counter()
            tok_r = c.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500})
            if tok_r.status_code != 200:
                return ((time.perf_counter() - t0) * 1000.0, False, tok_r.status_code >= 500)
            hdr = {"Authorization": f"Bearer {tok_r.json()['token']}"}
            a = c.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
            p = c.post("/api/v1/orders/preview", headers=hdr, json={})
            if a.status_code != 200 or p.status_code != 200:
                return ((time.perf_counter() - t0) * 1000.0, False, max(a.status_code, p.status_code) >= 500)
            o = c.post("/api/v1/orders", headers=hdr, json={"confirmation_id": p.json()["confirmation_id"], "approved": True})
            return ((time.perf_counter() - t0) * 1000.0, o.status_code == 201, o.status_code >= 500)

        # Concurrency tiers: 1, 8, 25, 50, 100
        tiers = [
            (1, 8, 8, 4, 4),
            (8, 32, 32, 12, 12),
            (25, 50, 50, 25, 25),
            (50, 100, 100, 50, 25),
            (100, 100, 100, 50, 25),
        ]

        all_results: list[dict[str, Any]] = []
        do_search(0)
        for c_num, n_search, n_menu, n_chat, n_chk in tiers:
            all_results.append(_bench(c_num, "restaurant_search", n_search, do_search))
            all_results.append(_bench(c_num, "menu_retrieval", n_menu, do_menu))
            all_results.append(_bench(c_num, "checkout_authenticated", n_chk, do_checkout_auth))
            all_results.append(_bench(c_num, "checkout_with_token_mint", n_chk, do_checkout_with_token))
            all_results.append(_bench(c_num, "genie_chat_turn", n_chat, do_genie))

        tel = _get_server_telemetry()
        c8_map = {w["workload"]: w for w in all_results if w["concurrency"] == 8}
        comparison = {
            "restaurant_search": {
                "baseline_rps": BASELINE_CONCURRENCY_8["restaurant_search"]["throughput_rps"],
                "live_http_rps": c8_map["restaurant_search"]["throughput_rps"],
                "baseline_p50_ms": BASELINE_CONCURRENCY_8["restaurant_search"]["p50_ms"],
                "live_http_p50_ms": c8_map["restaurant_search"]["latency_ms"]["p50"],
            },
            "menu_retrieval": {
                "baseline_rps": BASELINE_CONCURRENCY_8["menu_retrieval"]["throughput_rps"],
                "live_http_rps": c8_map["menu_retrieval"]["throughput_rps"],
                "baseline_p50_ms": BASELINE_CONCURRENCY_8["menu_retrieval"]["p50_ms"],
                "live_http_p50_ms": c8_map["menu_retrieval"]["latency_ms"]["p50"],
            },
            "checkout_authenticated": {
                "baseline_rps": BASELINE_CONCURRENCY_8["checkout_end_to_end"]["throughput_rps"],
                "live_http_rps": c8_map["checkout_authenticated"]["throughput_rps"],
                "baseline_p50_ms": BASELINE_CONCURRENCY_8["checkout_end_to_end"]["p50_ms"],
                "live_http_p50_ms": c8_map["checkout_authenticated"]["latency_ms"]["p50"],
            },
            "checkout_with_token_mint": {
                "baseline_rps": BASELINE_CONCURRENCY_8["checkout_end_to_end"]["throughput_rps"],
                "live_http_rps": c8_map["checkout_with_token_mint"]["throughput_rps"],
                "baseline_p50_ms": BASELINE_CONCURRENCY_8["checkout_end_to_end"]["p50_ms"],
                "live_http_p50_ms": c8_map["checkout_with_token_mint"]["latency_ms"]["p50"],
            },
            "genie_chat_turn": {
                "baseline_rps": BASELINE_CONCURRENCY_8["genie_chat_turn"]["throughput_rps"],
                "live_http_rps": c8_map["genie_chat_turn"]["throughput_rps"],
                "baseline_p50_ms": BASELINE_CONCURRENCY_8["genie_chat_turn"]["p50_ms"],
                "live_http_p50_ms": c8_map["genie_chat_turn"]["latency_ms"]["p50"],
            },
        }

        report = {
            "mode": "live_http_uvicorn_with_tcp_resp_cache" if live_http else "in_process_testclient",
            "environment": {
                "database_pool": tel["db_pool"],
                "cache_final": tel["cache"],
                "postgresql_live_executed": False,
                "standalone_redis_daemon": False,
                "limitation": "Live PostgreSQL and external Redis daemon unavailable (local Docker/DB binaries missing and Railway trial expired).",
            },
            "comparison_at_concurrency_8": comparison,
            "workloads": all_results,
        }
        out_name = "production_load_test_report.json" if live_http else "load_test_report.json"
        (REPORTS_DIR / out_name).write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        settings.RATE_LIMIT_ENABLED = old_rl
        rate_limiter.reset()
        try:
            boot_client.close()
        except Exception:
            pass
        if backend_proc is not None:
            backend_proc.terminate()
            try:
                backend_proc.wait(timeout=5)
            except Exception:
                backend_proc.kill()
        if resp_srv is not None:
            try:
                resp_srv.shutdown()
                resp_srv.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-http", action="store_true", help="Benchmark against real live uvicorn TCP HTTP server")
    parser.add_argument("--workers", type=int, default=1, help="Number of uvicorn workers for live HTTP benchmark")
    args = parser.parse_args()
    out = run_load_suite(live_http=args.live_http, workers=args.workers)
    print(json.dumps(out["comparison_at_concurrency_8"], indent=2))

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from eval.live_http_e2e import _MiniRespStore, _free_port, _start_resp_server, _wait_http  # noqa: E402


def _spawn_uvicorn(port: int, workers: int, env_extra: dict[str, str]) -> subprocess.Popen:
    env = {**os.environ, "SIMULATOR_ENABLED": "false", **env_extra}
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--backlog",
            "2048",
            "--workers",
            str(workers),
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def run_probe() -> dict[str, Any]:
    store = _MiniRespStore()
    resp_srv = _start_resp_server(store)
    redis_url = f"redis://127.0.0.1:{resp_srv.server_address[1]}/0"

    # Part A: 2-worker uvicorn process sharing TCP RESP2 Redis for cache & distributed 429
    p_multi = _free_port()
    base_multi = f"http://127.0.0.1:{p_multi}"
    proc_multi = _spawn_uvicorn(
        p_multi,
        workers=2,
        env_extra={
            "REDIS_URL": redis_url,
            "RATE_LIMIT_ENABLED": "true",
            "RATE_LIMIT_PER_MINUTE": "120",
            "AUTH_RATE_LIMIT_PER_MINUTE": "120",
            "DB_POOL_SIZE": "32",
            "DB_MAX_OVERFLOW": "68",
            "MAX_IN_FLIGHT_REQUESTS": "256",
        },
    )
    try:
        _wait_http(f"{base_multi}/api/v1/health/ready", timeout=35.0)
        limits = httpx.Limits(max_connections=128, max_keepalive_connections=64)
        with httpx.Client(base_url=base_multi, timeout=30.0, limits=limits, trust_env=False) as c:
            tok = c.post(
                "/api/v1/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            ).json()["token"]
            hdr = {"Authorization": f"Bearer {tok}"}

            # C=100 search burst across 2 OS worker processes with RATE_LIMIT_ENABLED=true (limit 120/min)
            def _search(_i: int) -> int:
                return c.get("/api/v1/restaurants?city=Bengaluru&limit=25", headers=hdr).status_code

            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=100) as pool:
                statuses = list(pool.map(_search, range(100)))
            dt_sec = round(time.perf_counter() - t0, 3)

            ok_cnt = sum(1 for s in statuses if s == 200)
            r429_pre = sum(1 for s in statuses if s == 429)
            err_5xx = sum(1 for s in statuses if s >= 500)

            # Immediately push past 120/min across the shared Redis RESP2 counter to trigger 429 Retry-After
            probe_one = c.get("/api/v1/restaurants?city=Bengaluru&limit=25", headers=hdr)
            rem_header = probe_one.headers.get("x-ratelimit-remaining")
            health_snap = c.get("/api/v1/health").json()
            burst_after = [c.get("/api/v1/restaurants?city=Bengaluru&limit=25", headers=hdr).status_code for _ in range(140)]
            r429_triggered = sum(1 for s in burst_after if s == 429)
            rl_probe = {
                "workers": 2,
                "cache_mode": health_snap.get("cache_mode"),
                "rate_limit_redis_ops": health_snap.get("cache", {}).get("rate_limit_redis_ops"),
                "x_ratelimit_remaining_after_100": rem_header,
                "c100_search_requests": 100,
                "c100_duration_sec": dt_sec,
                "c100_status_200": ok_cnt,
                "c100_status_429": r429_pre,
                "c100_status_5xx": err_5xx,
                "rate_limit_exceed_status_429": r429_triggered,
                "passed": ok_cnt >= 95 and err_5xx == 0 and r429_triggered >= 10,
            }
    finally:
        proc_multi.terminate()
        try:
            proc_multi.wait(timeout=8)
        except Exception:
            proc_multi.kill()

    # Part B: Strict backpressure & graceful 503 overload check (MAX_IN_FLIGHT_REQUESTS=4)
    p_bp = _free_port()
    base_bp = f"http://127.0.0.1:{p_bp}"
    proc_bp = _spawn_uvicorn(
        p_bp,
        workers=1,
        env_extra={
            "REDIS_URL": redis_url,
            "RATE_LIMIT_ENABLED": "true",
            "RATE_LIMIT_PER_MINUTE": "500",
            "MAX_IN_FLIGHT_REQUESTS": "4",
        },
    )
    try:
        _wait_http(f"{base_bp}/api/v1/health/ready", timeout=30.0)
        limits = httpx.Limits(max_connections=64, max_keepalive_connections=32)
        with httpx.Client(base_url=base_bp, timeout=30.0, limits=limits, trust_env=False) as c:
            tok_bp = c.post(
                "/api/v1/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            ).json()["token"]
            hdr_bp = {"Authorization": f"Bearer {tok_bp}"}

            # Fire 36 heavy diet+allergen filtered searches concurrently when MAX_IN_FLIGHT_REQUESTS=4
            def _heavy(_i: int) -> tuple[int, str | None]:
                r = c.get("/api/v1/restaurants?city=Bengaluru&diet=veg&exclude_allergens=peanut", headers=hdr_bp)
                return (r.status_code, r.headers.get("retry-after"))

            with ThreadPoolExecutor(max_workers=24) as pool:
                bp_results = list(pool.map(_heavy, range(36)))

            bp_200 = sum(1 for s, _ in bp_results if s == 200)
            bp_503 = sum(1 for s, ra in bp_results if s == 503 and ra == "1")
            bp_500 = sum(1 for s, _ in bp_results if s == 500)
            health_live = c.get("/api/v1/health/live").status_code
            bp_probe = {
                "max_in_flight_limit": 4,
                "concurrent_requests": 36,
                "status_200": bp_200,
                "graceful_503_with_retry_after": bp_503,
                "unhandled_500": bp_500,
                "health_live_during_load": health_live,
                "passed": bp_200 >= 1 and bp_503 >= 1 and bp_500 == 0 and health_live == 200,
            }
    finally:
        proc_bp.terminate()
        try:
            proc_bp.wait(timeout=8)
        except Exception:
            proc_bp.kill()
        try:
            resp_srv.shutdown()
            resp_srv.server_close()
        except Exception:
            pass

    out = {"multiworker_c100_and_rate_limit": rl_probe, "graceful_backpressure_503": bp_probe}
    (REPORTS_DIR / "overload_and_multiworker_report.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    assert rl_probe["passed"], f"Multiworker/rate-limit probe failed: {rl_probe}"
    assert bp_probe["passed"], f"Backpressure probe failed: {bp_probe}"
    return out


if __name__ == "__main__":
    print(json.dumps(run_probe(), indent=2))

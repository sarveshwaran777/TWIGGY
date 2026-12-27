# Twiggy Genie — Phase 6 Live Redis Verification Report

## 1. Honest Execution Scope
- **External `redis-server` / Managed Cloud Redis Executed?**: **No (`false`)** — `redis-server`, `memurai`, and `docker` are unavailable locally, and managed Redis awaits cloud provisioning authorization.
- **Pooled Multi-Process Live TCP RESP2 Verification Executed?**: **Yes (`true`)**. Both FastAPI (`uvicorn` single-worker and 2-worker OS processes) and Node.js `mcp-server` connected over real TCP sockets (`redis://127.0.0.1:<port>/0`) to a live RESP2 protocol store across `eval/live_http_e2e.py`, `eval/load_test.py --live-http`, `eval/overload_and_multiworker_check.py`, `mcp-server/tests/mcp.test.ts`, and `test_phase_b_redis.py`.

## 2. Post-Edit Verified Redis Capabilities

| Control / Workload | Verification Run | Result | Observed Evidence |
|---|---|---|---|
| **Catalog & Provenance Caching (Live HTTP 5-Tier)** | `eval/load_test.py --live-http` (`production_load_test_report.json`) | **97.53% Hit Rate (`0` Errors)** | `mode: redis_resp_socket`, `hits: 6,121`, `misses: 155`, `writes: 155`, `redis_ops: 6,431`, **`redis_errors: 0`** |
| **Shared Rate Limiting Across Multi-Worker Processes** | `eval/overload_and_multiworker_check.py` (`workers=2`, limit `120/min`) | **Passed** | Shared TCP `rl:*` counter tracked `100` concurrent bursts across 2 workers (`x_ratelimit_remaining_after_100: "19"`, `rate_limit_redis_ops: 55`), then returned **`121` HTTP `429`** responses on overshoot |
| **Keep-Alive Socket Pool & Stale Socket Reconnect** | `test_minimal_resp_client_socket_pooling_and_reconnect` (`test_phase5_performance_backpressure.py`) | **Passed** | Bounded `LifoQueue` pool (`max_connections=64`), `TCP_NODELAY`, clean reconnect on closed peer socket |
| **Cache Invalidations & Expiry** | `test_phase_b_redis.py` | **Passed** | `invalidate_prefix_sync("search:")` & TTL expiration verified over real RESP2 socket |
| **Forced Connection Teardown Failover (`SHUT_RDWR`)** | `test_phase_b_redis.py` + `eval/live_http_e2e.py` (`redis_unavailable_graceful_fallback`) | **Passed** | After `server_close()` sends `SHUT_RDWR` across open keep-alive handler sockets, both FastAPI and Node MCP downgrade cleanly to in-memory TTL fallback with zero `5xx` errors |
| **Checkout Price Freshness & User Isolation** | `eval/live_http_e2e.py` + `test_phase_c_performance.py` | **Passed** | `evaluate_cart_safety(..., use_cache=False)`, `preview_order`, and `place_order` always read live un-cached transactional DB rows |

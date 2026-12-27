# Twiggy Genie — Phase 5 Live Redis Report

## 1. Execution Scope (Honest Disclosure)
- **External `redis-server` Daemon / Cloud Managed Redis Executed?**: **No (`false`)** — neither `redis-server`/`memurai`, `docker`, nor the Python `redis` package is installed locally, and cloud Redis provisioning awaits an active cloud host.
- **Live Pooled Multi-Process TCP RESP2 Socket Store Executed?**: **Yes (`true`)**. FastAPI (`uvicorn` single-worker and 2-worker OS processes) and Node.js `mcp-server` (`dist/index.js`) connected over real TCP loopback sockets (`redis://127.0.0.1:<port>/0`) to an active RESP2 protocol server during `eval/load_test.py --live-http`, `eval/live_http_e2e.py`, `eval/overload_and_multiworker_check.py`, `mcp-server/tests/mcp.test.ts`, and `backend/tests/test_phase_b_redis.py`.

## 2. Phase 5 Redis Hardening & Verified Telemetry

### TCP Keep-Alive Pooling Fix ([backend/app/cache.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/cache.py))
- Replaced per-command ephemeral `socket.create_connection()` calls in `MinimalRespSyncClient` with a thread-safe `queue.LifoQueue(maxsize=REDIS_MAX_CONNECTIONS=64)` socket pool (`TCP_NODELAY`), plus automatic stale-socket retry for idempotent RESP operations and configured `redis-py` pooling (`max_connections=64, retry_on_timeout=True`) when `redis` is installed in Docker/staging.
- Tested connection pool bounded reuse (`qsize() <= 16` across `24` concurrent threads / `48` operations) and transparent reconnect after remote socket closure in `test_minimal_resp_client_socket_pooling_and_reconnect` ([test_phase5_performance_backpressure.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase5_performance_backpressure.py)).

### Verified Multi-Process Behaviors

| Capability Tested | Outcome | Observed Evidence |
|---|---|---|
| **5-Tier Live HTTP Cache Efficiency (`1..100` concurrency)** | **`97.83%` Hit Rate, `0` Errors** | [eval/reports/production_load_test_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/production_load_test_report.json): `6,140` hits, `136` misses, `136` writes, `6,412` `redis_ops`, **`0` `redis_errors`** (down from `8` errors prior to pooling) |
| **Multi-Process Shared Rate Limiting (`workers=2`)** | **Passed** | [eval/reports/overload_and_multiworker_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/overload_and_multiworker_report.json): two independent OS worker processes shared `rl:*` counters over TCP RESP2 (`rate_limit_redis_ops: 52`, `x_ratelimit_remaining_after_100: "19"`, then **`121` HTTP `429`** responses when breaching `120/min`) |
| **MCP Distributed Rate Limiting** | **Passed** | `mcp-server/tests/mcp.test.ts` (`5/5` passed): verified Node `mcp_rl:*` counter throttling (`429`) & automatic local fallback |
| **Cache Invalidation & Distributed Locking** | **Passed** | `test_phase_b_redis.py`: `invalidate_prefix_sync("search:")` & `acquire_lock_sync` (`SET ... NX PX`) mutual exclusion |
| **Forced Socket-Drop Failover (`SHUT_RDWR`)** | **Passed** | After fixing test TCP servers to close active client handler sockets via `shutdown(SHUT_RDWR)` + `close()`, both `test_phase_b_redis.py` and `eval/live_http_e2e.py` (`redis_unavailable_graceful_fallback`) verified clean failover to in-memory TTL fallback with zero `5xx` errors (`rate_limit_fallback_ops >= 1`) |
| **No Stale Checkout Prices & Per-User Isolation** | **Passed** | Checkout calls bypass provenance cache (`use_cache=False`) and read transactional DB rows; carts/orders are never stored in Redis |

## 3. Pending Production Verification
Once a live `redis:7-alpine` / managed Redis 7 daemon is provisioned, execute the existing suites with `REDIS_URL=redis://...` to verify Redis AOF persistence, server restart recovery, and multi-worker Sentinel/managed HA failover.

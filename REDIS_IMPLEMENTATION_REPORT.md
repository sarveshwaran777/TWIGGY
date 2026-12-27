# Twiggy Genie — Redis Implementation Report

## 1. Unified Redis & Safe Fallback Architecture (`backend/app/cache.py`)
`CacheAndEventBus` provides seamless Redis connectivity (`redis` / `redis.asyncio` when installed, plus built-in synchronous `MinimalRespSyncClient` over standard TCP sockets for environments without `redis-py`) and automatic fail-safe downgrade to a bounded thread-safe in-memory TTL store when `REDIS_URL` is unset or unreachable.

## 2. Implemented Redis Workloads & Safety Boundaries

| Workload | Cache / Key Pattern | TTL / Policy | Safety & Consistency Controls |
|---|---|---|---|
| **API Rate Limiting** | `rl:<bucket>:<window_slot>` | Windowed `INCR` + `EXPIRE` (`60s`) | Sliding-window in-memory fallback guarantees availability during Redis outages |
| **MCP Distributed Throttling** | `mcp_rl:<user_id>:<slot>` | Windowed `INCR` + `EXPIRE` (`60s`) | Node `net` RESP2 client in [mcp-server/src/rateLimiter.ts](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/src/rateLimiter.ts) |
| **Menu Dish Catalog** | `catalog:menu:<restaurant_id>` | `CACHE_TTL_MENU_SECONDS` (`120s`) | Invalidated on `run_seed()` & review updates; live `Restaurant.is_open` & per-user Allergy Shield ALWAYS evaluated on live constraints |
| **Catalog Versions & Trust** | `catalog:rest_versions`, `trust:latest_scores`, `trust:eval:<rid>` | `120s` | Invalidated on `run_seed()`, `submit_restaurant_feedback()`, and `resolve_trust_review()` |
| **Dish Safety Provenance** | `prov:rest:<restaurant_id>` | `CACHE_TTL_PROVENANCE_SECONDS` (`300s`) | Batched per restaurant; checkout (`evaluate_cart_safety`, `preview_order`, `place_order`) bypasses provenance cache and reads live DB |
| **Simulator Lock Coordination** | `lock:simulator_tick` | `SET NX PX 3500` | Prevents duplicate order transitions across concurrent worker/backend instances |

**Transactional Boundary Rule**: Durable entities (`carts`, `order_confirmations`, `orders`, `payments`, `safety_assessments`) NEVER rely on Redis as system of record; checkout confirmation hashing and single-use locking stay 100% transactional inside the SQL database.

## 3. Verification Results
- `backend/tests/test_phase_b_redis.py`: **1 / 1 passed** against an embedded localhost TCP RESP2 Redis harness: verified real socket `SET/GET/KEYS/DEL`, distributed lock mutual exclusion, Redis `INCR`/`EXPIRE` HTTP `429` throttling, hit-rate metrics (`hits`, `misses`, `hit_rate_percent`), and live failover when the TCP Redis server is terminated mid-flight.
- `mcp-server/tests/mcp.test.ts` (Test 5): **Passed** — verified TCP Redis RESP distributed rate limiting (`429`) and automatic memory fallback on disconnect.
- **Limitation**: External standalone `redis-server` daemon is not installed on this Windows host; production Redis Cluster / Sentinel testing awaits staging.

# Twiggy Genie — Phase 5 C=100 Performance Remediation & Backpressure Report

## 1. Root Cause Analysis of Phase 4 C=100 Failure
In Phase 4's live HTTP sweep, `C=100 restaurant_search` failed **`85 / 100` requests (`85.0%`)** while `cache_final.redis_errors` hit `8` and `db_pool` reported `size=5, checkedout=14, overflow=10`. Five compounding issues caused this:
1. **Default SQLAlchemy Pool Size on File SQLite**: [backend/app/database.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/database.py) left SQLite on SQLAlchemy's default `QueuePool(size=5, max_overflow=10)`, allowing at most `15` concurrent DB checkouts during a `100`-thread burst.
2. **Per-Command Ephemeral TCP Sockets in `MinimalRespSyncClient`**: [backend/app/cache.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/cache.py) opened and closed a fresh TCP handshake on every `GET`/`SET`/`INCR` against a `ThreadingTCPServer` whose default `request_queue_size` was `5`, dropping connections at `C=100`.
3. **Full Table Scan Before Slicing in Unfiltered Restaurant Search**: [backend/app/services/catalog_service.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/services/catalog_service.py) executed `.all()` on matching restaurants and sliced `[offset : offset + limit]` in Python instead of pushing `LIMIT`/`OFFSET` into SQL when dish safety filters are inactive.
4. **Default Low TCP Listen Backlog & Single Worker**: Single-worker `uvicorn` used default TCP accept backlog without configurable `WEB_CONCURRENCY`.
5. **Missing Explicit Overload Backpressure**: Requests queued indefinitely behind pool/worker limits instead of shedding excess load early with standard `HTTP 503` + `Retry-After`.

## 2. Remediations Implemented (Without Disabling Any Security or Safety Controls)
- **Database Pool Expansion**: Increased defaults in [backend/app/config.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/config.py) & [backend/app/database.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/database.py) to `DB_POOL_SIZE=32`, `DB_MAX_OVERFLOW=68` (`100` max concurrent checkouts per worker), and `DB_POOL_TIMEOUT=10`.
- **Keep-Alive Pooled RESP Client & Retry**: Added `queue.LifoQueue(max_connections=REDIS_MAX_CONNECTIONS=64)` socket pooling + `TCP_NODELAY` + idempotent stale-socket reconnect in `MinimalRespSyncClient`, plus explicit `max_connections` & `retry_on_timeout` on `redis-py`, and raised `request_queue_size=256` on test RESP harness servers.
- **SQL `LIMIT`/`OFFSET` Pushdown**: `search_restaurants()` now pushes `.offset(offset).limit(limit)` directly to SQL whenever dish-level dietary/allergen/price filtering is not requested (`test_unfiltered_restaurant_search_sql_pushdown` verified SQL `LIMIT`).
- **Explicit Graceful Backpressure (`503 Retry-After`) & Pool Timeout Handler**: Added `MAX_IN_FLIGHT_REQUESTS` (`160` default, configurable) shedding in [backend/app/core/middleware.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/core/middleware.py) (recording `overload_rejections` in [backend/app/core/observability.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/core/observability.py), returning `503` with `Retry-After: 1` while keeping `/health/*` probes responsive) and mapped `SQLAlchemyTimeoutError` -> `HTTP 503` (`Retry-After: 2`) in [backend/app/main.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/main.py).
- **Multi-Worker & Socket Backlog Configuration**: Updated [backend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/Dockerfile) (`--workers ${WEB_CONCURRENCY:-1} --backlog 2048`), [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) (`WEB_CONCURRENCY: "4"`), and [eval/load_test.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/load_test.py).

## 3. Measured Before vs. After Results

### A. Single-Worker `uvicorn` 5-Tier Live HTTP Benchmark ([eval/reports/production_load_test_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/production_load_test_report.json))

| Metric | Phase 4 Before Remediation | Phase 5 After Remediation | Delta |
|---|---|---|---|
| **`C=100 restaurant_search` Errors** | **85 / 100 (`85.0%`)** | **0 / 100 (`0.0%`)** | **-85 errors (100% resolved)** |
| **`C=100 restaurant_search` p50 / Throughput** | `654.09 ms` (85 failed) / `1.93 req/s` | **`431.26 ms`** (`100/100` OK) / **`5.24 req/s`** | `100%` success rate |
| **Total `redis_errors` Across Full Sweep** | `8` | **`0`** (`6,412` ops, `97.83%` hit rate) | **-100% Redis socket errors** |
| **`C=8 restaurant_search`** | `16.89 req/s` (`73.45 ms` p50) | **`24.01 req/s`** (**`56.67 ms`** p50) | `+42.2%` RPS, `-22.8%` p50 |
| **`C=8 menu_retrieval`** | `15.65 req/s` (`90.92 ms` p50) | **`23.31 req/s`** (**`65.26 ms`** p50) | `+48.9%` RPS, `-28.2%` p50 |
| **`C=8 checkout_authenticated`** | `4.28 req/s` (`600.92 ms` p50) | **`5.88 req/s`** (**`428.06 ms`** p50) | `+37.4%` RPS, `-28.8%` p50 |
| **`C=8 genie_chat_turn`** (Baseline was `0.36 req/s`, `21,646.51 ms`) | `1.47 req/s` (`4,560.57 ms` p50) | **`3.84 req/s`** (**`872.06 ms`** p50) | **`2.61x` RPS**, **`5.23x` faster p50 vs Ph4** (`24.8x` vs baseline) |

#### Complete Phase 5 Live HTTP Matrix (`C = 1, 8, 25, 50, 100` — `0` Errors, `0` Lock Errors Across Every Slice)

| Concurrency | Workload | Reqs | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | CPU % | RSS (MB) | Cache Hit % |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `restaurant_search` | 8 | 0 (0.0%) | 17.74 | 6.78 | 30.36 | 30.36 | 6.9% | 103.6 | 100.0% |
| 1 | `menu_retrieval` | 8 | 0 (0.0%) | 16.99 | 11.12 | 37.85 | 37.85 | 19.9% | 104.4 | 0.0% |
| 1 | `checkout_authenticated` | 4 | 0 (0.0%) | 5.07 | 100.05 | 163.27 | 163.27 | 47.6% | 106.7 | 0.0% |
| 1 | `checkout_with_token_mint` | 4 | 0 (0.0%) | 5.70 | 68.58 | 76.46 | 76.46 | 35.6% | 107.5 | 0.0% |
| 1 | `genie_chat_turn` | 4 | 0 (0.0%) | 5.45 | 67.59 | 119.20 | 119.20 | 36.2% | 115.9 | 48.97% |
| 8 | `restaurant_search` | 32 | 0 (0.0%) | 24.01 | 56.67 | 84.24 | 89.25 | 42.2% | 119.3 | 100.0% |
| 8 | `menu_retrieval` | 32 | 0 (0.0%) | 23.31 | 65.26 | 182.29 | 185.13 | 47.8% | 120.8 | 73.44% |
| 8 | `checkout_authenticated` | 12 | 0 (0.0%) | 5.88 | 428.06 | 932.17 | 932.17 | 61.2% | 119.3 | 0.0% |
| 8 | `checkout_with_token_mint` | 12 | 0 (0.0%) | 4.02 | 652.88 | 1129.42 | 1129.42 | 53.4% | 118.0 | 0.0% |
| 8 | `genie_chat_turn` | 12 | 0 (0.0%) | 3.84 | 872.06 | 1091.88 | 1091.88 | 42.5% | 116.8 | 100.0% |
| 25 | `restaurant_search` | 50 | 0 (0.0%) | 9.21 | 268.41 | 433.91 | 461.12 | 17.9% | 121.9 | 100.0% |
| 25 | `menu_retrieval` | 50 | 0 (0.0%) | 8.72 | 268.37 | 387.85 | 395.78 | 13.9% | 64.0 | 100.0% |
| 25 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.33 | 1726.70 | 2382.70 | 2442.87 | 43.0% | 71.7 | 0.0% |
| 25 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.36 | 1805.07 | 2686.20 | 2724.25 | 45.1% | 78.2 | 0.0% |
| 25 | `genie_chat_turn` | 25 | 0 (0.0%) | 3.26 | 2495.07 | 2979.07 | 2992.45 | 38.7% | 130.1 | 100.0% |
| 50 | `restaurant_search` | 100 | 0 (0.0%) | 9.34 | 650.72 | 906.70 | 925.58 | 16.8% | 119.2 | 100.0% |
| 50 | `menu_retrieval` | 100 | 0 (0.0%) | 9.18 | 752.53 | 955.28 | 985.96 | 13.6% | 81.6 | 100.0% |
| 50 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.18 | 2589.18 | 3064.78 | 3136.36 | 47.3% | 72.6 | 0.0% |
| 50 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 4.76 | 1332.79 | 1895.22 | 1909.96 | 42.8% | 78.6 | 0.0% |
| 50 | `genie_chat_turn` | 50 | 0 (0.0%) | 3.20 | 3851.55 | 5739.80 | 5756.75 | 36.7% | 125.6 | 100.0% |
| 100 | `restaurant_search` | 100 | **0 (0.0%)** | 5.24 | 431.26 | 1410.60 | 1567.47 | 8.5% | 53.0 | 100.0% |
| 100 | `menu_retrieval` | 100 | 0 (0.0%) | 5.01 | 1162.81 | 2227.40 | 2259.53 | 8.7% | 67.4 | 90.0% |
| 100 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.48 | 2470.36 | 2750.17 | 2850.96 | 40.2% | 94.4 | 0.0% |
| 100 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 4.43 | 1430.64 | 1885.91 | 1958.86 | 42.1% | 127.8 | 0.0% |
| 100 | `genie_chat_turn` | 50 | 0 (0.0%) | 5.31 | 2082.07 | 2582.77 | 2587.39 | 37.5% | 131.2 | 99.61% |

### B. Multi-Worker (`workers=2`), Rate Limiting & Backpressure Probe ([eval/reports/overload_and_multiworker_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/overload_and_multiworker_report.json))
- **2-Worker `uvicorn` @ `C=100` Search (`RATE_LIMIT_ENABLED=true`, `120/min`)**: Completed `100/100` HTTP `200` in **`0.524s`** (`0` `5xx`), `X-RateLimit-Remaining: 19`; continuing past `120` triggered **`121` HTTP `429`** responses across both OS worker processes.
- **Overload Shedding (`MAX_IN_FLIGHT_REQUESTS=4`, `36` concurrent filtered searches)**: `4` served `200`, `32` cleanly shed `503` with `Retry-After: 1`, `0` unhandled `500`, and `/api/v1/health/live` stayed `200`.

### C. Honest Limitation Remaining
While `C=100` reads and 2-worker HTTP handling now sustain zero errors locally, SQLite still serializes concurrent write commits (`checkout_authenticated` `p50=2,470 ms` at `C=100`); equivalent write-heavy testing against **live PostgreSQL 16** remains pending cloud DB provisioning.

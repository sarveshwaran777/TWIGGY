# Twiggy Genie — Phase 4 Production Load & Checkout Latency Report

## 1. Benchmark Configuration (`eval/load_test.py --live-http`)
- **Execution Mode**: `live_http_uvicorn_with_tcp_resp_cache` — real `uvicorn` child process bound to TCP socket + real embedded TCP RESP2 server (`_MiniRespStore`) + concurrent `ThreadPoolExecutor` threads using `httpx.Client(trust_env=False)`.
- **Database / Cache Runtime**: `sqlite` (`WAL` mode + `QueuePool(size=5)` in this SQLite environment; PostgreSQL `QueuePool(size=20, max_overflow=30)` was not executed live due to absent Docker/Postgres host) and `redis_resp_socket` cache (`6,036` hits, `160` misses, `97.42%` hit rate).
- **Raw Output**: [eval/reports/production_load_test_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/production_load_test_report.json).

## 2. Checkout Latency Investigation & Applied Optimizations
1. **Root Cause 1 — Synchronous `bcrypt(rounds=12)` inside `POST /api/v1/eval/token`**: Every eval token mint previously computed `bcrypt.gensalt(12)` + `hashpw` (`~250–350 ms` CPU lock per call) for ephemeral eval accounts that never use passwords. Replaced with `!eval_token_only:<hex>` plus an explicit `user.is_eval_user` login rejection in [backend/app/services/auth_service.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/services/auth_service.py) (verified `3/3` in `test_phase4_cloud_and_checkout.py`).
2. **Root Cause 2 — Cart & Safety Checkout Queries**: Replaced per-dish loop queries inside `evaluate_cart_safety` ([backend/app/innovations/allergy_shield.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/allergy_shield.py)) with un-cached bulk `preload_dish_provenance(..., use_cache=False)` (`<=4` queries preserving live safety freshness) and bulk `Dish` loading in [backend/app/services/cart_service.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/services/cart_service.py).
3. **Result on Concurrency `8` & E4 Suite**:
   - `checkout_with_token_mint` p50 at `C=8` over live TCP HTTP dropped to **`313.95 ms`** (vs **`845.63 ms`** earlier SQLite baseline); at `C=1`, `checkout_authenticated` p50 is **`86.52 ms`** and `checkout_with_token_mint` p50 is **`92.45 ms`**.
   - Full 40-intent E4 average latency dropped from **`192.72 ms`** (Phase 3) to **`36.75 ms`** (`5.24x` faster).

## 3. Baseline vs. Phase 4 Live HTTP Comparison (`C=8`)

| Workload | Earlier Baseline (`req/s`, `p50`) | Phase 4 Live TCP HTTP (`req/s`, `p50`) | Notes |
|---|---:|---:|---|
| `restaurant_search` | `16.55 req/s` / `454.96 ms` | **`16.89 req/s` / `73.45 ms`** | `6.2x` lower p50 over real TCP |
| `menu_retrieval` | `6.11 req/s` / `1,266.29 ms` | **`15.65 req/s` / `90.92 ms`** | `2.56x` throughput, `13.9x` lower p50 |
| `checkout_authenticated` | `7.51 req/s` / `845.63 ms` | **`4.28 req/s` / `600.92 ms`** | Pre-minted user JWT -> add + preview + order |
| `checkout_with_token_mint` | `7.51 req/s` / `845.63 ms` | **`4.61 req/s` / `313.95 ms`** | Eval mint + add + preview + order |
| `genie_chat_turn` | `0.36 req/s` / `21,646.51 ms` | **`1.47 req/s` / `4,560.57 ms`** | `4.1x` throughput, `4.7x` lower p50 over live HTTP |

## 4. Full Multi-Concurrency Live HTTP Results (`C = 1, 8, 25, 50, 100`)

| Concurrency | Workload | Reqs | Errors (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | CPU % | RSS (MB) | Cache Hit % | Lock Errs |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `restaurant_search` | 8 | 0 (0.0%) | 7.32 | 33.52 | 64.36 | 64.36 | 20.0% | 103.0 | 100.0% | 0 |
| 1 | `menu_retrieval` | 8 | 0 (0.0%) | 5.29 | 76.78 | 142.16 | 142.16 | 17.6% | 103.8 | 0.0% | 0 |
| 1 | `checkout_authenticated` | 4 | 0 (0.0%) | 3.21 | 86.52 | 182.71 | 182.71 | 27.6% | 106.3 | 0.0% | 0 |
| 1 | `checkout_with_token_mint` | 4 | 0 (0.0%) | 3.07 | 92.45 | 154.96 | 154.96 | 30.0% | 106.6 | 0.0% | 0 |
| 1 | `genie_chat_turn` | 4 | 0 (0.0%) | 0.85 | 946.56 | 1059.34 | 1059.34 | 24.8% | 115.1 | 48.97% | 0 |
| 8 | `restaurant_search` | 32 | 0 (0.0%) | 16.89 | 73.45 | 111.15 | 123.57 | 28.0% | 118.2 | 100.0% | 0 |
| 8 | `menu_retrieval` | 32 | 0 (0.0%) | 15.65 | 90.92 | 351.49 | 368.20 | 32.9% | 117.7 | 73.44% | 0 |
| 8 | `checkout_authenticated` | 12 | 0 (0.0%) | 4.28 | 600.92 | 1102.00 | 1102.00 | 52.9% | 118.3 | 0.0% | 0 |
| 8 | `checkout_with_token_mint` | 12 | 0 (0.0%) | 4.61 | 313.95 | 949.35 | 949.35 | 40.2% | 119.2 | 0.0% | 0 |
| 8 | `genie_chat_turn` | 12 | 0 (0.0%) | 1.47 | 4560.57 | 4653.67 | 4653.67 | 26.8% | 120.2 | 100.0% | 0 |
| 25 | `restaurant_search` | 50 | 0 (0.0%) | 9.34 | 227.95 | 348.92 | 372.48 | 19.6% | 117.7 | 100.0% | 0 |
| 25 | `menu_retrieval` | 50 | 0 (0.0%) | 9.35 | 269.04 | 353.02 | 381.75 | 18.4% | 97.5 | 100.0% | 0 |
| 25 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.55 | 1966.00 | 2252.49 | 2465.76 | 44.6% | 97.1 | 0.0% | 0 |
| 25 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.21 | 2264.41 | 2753.67 | 2795.53 | 43.3% | 71.2 | 0.0% | 0 |
| 25 | `genie_chat_turn` | 25 | 0 (0.0%) | 1.28 | 11379.86 | 14581.40 | 14586.00 | 25.7% | 123.6 | 100.0% | 0 |
| 50 | `restaurant_search` | 100 | 0 (0.0%) | 9.19 | 566.21 | 861.47 | 982.68 | 16.1% | 122.7 | 100.0% | 0 |
| 50 | `menu_retrieval` | 100 | 0 (0.0%) | 8.35 | 721.58 | 940.27 | 1015.37 | 16.4% | 71.9 | 100.0% | 0 |
| 50 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.46 | 2255.54 | 2630.73 | 2633.92 | 47.1% | 78.3 | 0.0% | 0 |
| 50 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.37 | 2055.91 | 2454.70 | 2624.93 | 45.4% | 79.1 | 0.0% | 0 |
| 50 | `genie_chat_turn` | 50 | 0 (0.0%) | 1.28 | 18478.63 | 29363.06 | 29366.70 | 24.2% | 118.6 | 99.61% | 0 |
| 100 | `restaurant_search` | 100 | **85 (85.0%)** | 1.93 | 654.09 | 693.12 | 693.12 | 5.2% | 74.2 | 71.67% | 0 |
| 100 | `menu_retrieval` | 100 | 0 (0.0%) | 4.86 | 1363.36 | 2644.15 | 2789.01 | 12.5% | 76.6 | 92.25% | 0 |
| 100 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.70 | 1891.68 | 2174.07 | 2211.91 | 49.0% | 86.5 | 0.0% | 0 |
| 100 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.31 | 1812.65 | 2617.59 | 2677.82 | 46.1% | 81.9 | 0.0% | 0 |
| 100 | `genie_chat_turn` | 50 | 0 (0.0%) | 1.27 | 19342.25 | 29229.87 | 29230.41 | 25.1% | 124.4 | 99.61% | 0 |

## 5. Honest Analysis of the C=100 `restaurant_search` Anomaly
- Across concurrency `1`, `8`, `25`, and `50`, every workload completed with **0 errors (`0.0%`)**, and at `C=100`, `menu_retrieval`, `checkout_authenticated`, `checkout_with_token_mint`, and `genie_chat_turn` all completed with **0 errors (`0.0%`)**.
- However, on the sudden `C=100` burst of `restaurant_search`, **85 / 100** requests errored (`db_pool` reached `checkedout: 14, overflow: 10` on SQLite `size=5`, while `cache_final.redis_errors` recorded `8` transient TCP errors against Python `ThreadingTCPServer`'s default `request_queue_size=5` listen backlog when 100 concurrent sockets struck a single-worker Windows `uvicorn` process simultaneously).
- This directly confirms the Phase 4 target architecture requirement: live cloud staging MUST run multi-worker FastAPI behind PostgreSQL (`DB_POOL_SIZE=20, DB_MAX_OVERFLOW=30`) + a persistent pooled Redis 7 server (`redis://`) rather than single-worker Windows `uvicorn` + SQLite + test TCP socket store.

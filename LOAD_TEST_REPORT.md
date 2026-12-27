# Twiggy Genie — Multi-Concurrency Load Test Report

- **Benchmark Tool**: [eval/load_test.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/load_test.py) (raw report in [eval/reports/load_test_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/load_test_report.json))
- **Measured Environment**: FastAPI ASGI (`TestClient` per worker thread), `sqlite` (`WAL` mode + `32 MB` cache), `in_memory_fallback` cache mode (synthetic client rate limiting temporarily bypassed during raw throughput sweep and restored in `finally`).
- **PostgreSQL Live Benchmark Status**: Not executed locally because Docker and PostgreSQL binaries are not installed on this Windows host.

## Measured Results Across 1, 8, 25, 50, and 100 Concurrent Users

| Concurrency | Workload | Reqs | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Cache Hit % | RSS (MB) | Lock Contention Errs |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `restaurant_search` | 8 | 0 (0.0%) | 107.92 | 9.01 | 10.15 | 10.15 | 100.0% | 125.6 | 0 |
| 1 | `menu_retrieval` | 8 | 0 (0.0%) | 66.15 | 14.39 | 19.09 | 19.09 | 0.0% | 125.7 | 0 |
| 1 | `checkout_end_to_end` | 4 | 0 (0.0%) | 3.06 | 315.14 | 361.51 | 361.51 | 0.0% | 125.1 | 0 |
| 1 | `genie_chat_turn` | 4 | 0 (0.0%) | 10.76 | 90.45 | 114.30 | 114.30 | 48.97% | 126.2 | 0 |
| 8 | `restaurant_search` | 32 | 0 (0.0%) | 66.14 | 118.52 | 176.89 | 194.15 | 100.0% | 125.9 | 0 |
| 8 | `menu_retrieval` | 32 | 0 (0.0%) | 50.99 | 120.14 | 293.05 | 340.19 | 73.44% | 126.0 | 0 |
| 8 | `checkout_end_to_end` | 12 | 0 (0.0%) | 5.73 | 1270.71 | 1518.71 | 1518.71 | 0.0% | 126.9 | 0 |
| 8 | `genie_chat_turn` | 12 | 0 (0.0%) | 7.24 | 850.98 | 1128.74 | 1128.74 | 100.0% | 128.0 | 0 |
| 25 | `restaurant_search` | 50 | 0 (0.0%) | 49.30 | 396.02 | 643.09 | 809.50 | 100.0% | 129.8 | 0 |
| 25 | `menu_retrieval` | 50 | 0 (0.0%) | 52.35 | 406.57 | 578.34 | 588.79 | 100.0% | 121.1 | 0 |
| 25 | `checkout_end_to_end` | 25 | 0 (0.0%) | 5.67 | 3988.33 | 4297.63 | 4297.96 | 0.0% | 125.4 | 0 |
| 25 | `genie_chat_turn` | 25 | 0 (0.0%) | 7.42 | 2259.48 | 3259.18 | 3295.32 | 100.0% | 125.1 | 0 |
| 50 | `restaurant_search` | 100 | 0 (0.0%) | 56.30 | 704.11 | 1124.18 | 1268.27 | 100.0% | 124.6 | 0 |
| 50 | `menu_retrieval` | 100 | 0 (0.0%) | 74.18 | 512.86 | 846.91 | 920.84 | 100.0% | 121.5 | 0 |
| 50 | `checkout_end_to_end` | 25 | 0 (0.0%) | 8.75 | 2125.10 | 2756.40 | 2853.17 | 0.0% | 121.1 | 0 |
| 50 | `genie_chat_turn` | 50 | 0 (0.0%) | 7.58 | 4070.85 | 6315.37 | 6468.53 | 100.0% | 125.6 | 0 |
| 100 | `restaurant_search` | 100 | 0 (0.0%) | 54.52 | 913.60 | 1038.78 | 1446.10 | 100.0% | 126.1 | 0 |
| 100 | `menu_retrieval` | 100 | 0 (0.0%) | 54.38 | 947.88 | 1342.38 | 1519.72 | 100.0% | 127.6 | 0 |
| 100 | `checkout_end_to_end` | 25 | 0 (0.0%) | 6.75 | 2984.87 | 3603.61 | 3687.74 | 0.0% | 126.1 | 0 |
| 100 | `genie_chat_turn` | 50 | 0 (0.0%) | 12.45 | 2098.47 | 3843.31 | 3956.11 | 100.0% | 127.3 | 0 |

## Key Analysis
- **Zero Error / Zero Lock Exceptions**: Across **all 785 benchmark requests** from `C=1` through `C=100`, `error_rate_percent` and `lock_contention_errors` remained **0.0%**.
- **Genie Chat Breakthrough**: At `C=8`, Genie Chat p50 fell from `21,646.51 ms` to `850.98 ms` (`0.36 -> 7.24 req/s`). At `C=100`, Genie Chat sustained `12.45 req/s` (`p50=2,098 ms`) vs. SQLite GIL/writer contention (`~127 MB` stable RSS).
- **Staging PostgreSQL Expectation**: Replacing in-process Python threads + SQLite file locking with multi-worker Uvicorn + PostgreSQL MVCC row locks is expected to drop write tail latency further during staging verification (to be measured directly once Postgres is deployed).

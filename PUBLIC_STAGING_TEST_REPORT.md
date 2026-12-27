# Twiggy Genie — Phase 6 Public Staging & Verification Test Report

## 1. Test Scope Disclosure
- **Public External HTTPS Staging Executed?**: **No** (cloud billing authorization and external Postgres/Redis provisioning remain pending; no public URL is fabricated).
- **Complete Post-Edit Multi-Process Loopback HTTP, Pilot, Load & Regression Verification Executed?**: **Yes — 100% passed across all 9 suites.**

## 2. Post-Edit Verification Results

| Suite | Command | Outcome | Key Observed Evidence |
|---|---|---|---|
| **Backend Pytest Suite** | `pytest -p no:cacheprovider -v --tb=short` | **37 / 37 passed** (`98.09s`) | Auth/RBAC, HMAC checkout, 10 innovations, Phase 1–5 security & pooling, **Phase 6 Real Restaurant Pilot (`2/2`)**, SQLi/XSS, BOLA, Postgres DDL + mirror, Redis `SHUT_RDWR` failover, provider checks |
| **Remote MCP Server** | `cd mcp-server ; npm run build ; npm test` | **5 / 5 passed** (`tests 13.65s`, `tsc` clean) | 8 mandatory Streamable HTTP tools (`v1.0.0`), Bearer token isolation, `Idempotency-Key`, distributed Redis rate limiting (`429`) |
| **Frontend Build & Vitest** | `cd frontend ; npm test ; npm run build` | **3 / 3 Vitest passed** (`76ms`); **`next build` clean** | Compiled **26** App Router entries including new `/pilot` route (`4.7 kB`) |
| **Multi-Process Live HTTP E2E** | `python eval/live_http_e2e.py` (`uvicorn` + Node `mcp-server` + `next start` + TCP RESP2) | **10 / 10 passed** | Auth refresh `jti` revocation, search/menu RESP2 cache (`cache_hits: 3`), Allergy Shield, Genie chat (`6` recs), `local_sandbox` payment/webhook/refund, `PAYMENT_FAILURE` recovery (`auto_placed: false`), group privacy, MCP/REST cart sync + `403` hijack guard, Redis `SHUT_RDWR` failover, **9 Next.js live HTTP SSR routes `200`** (including `/pilot`) |
| **Multi-Worker C=100 & Backpressure** | `python eval/overload_and_multiworker_check.py` | **2 / 2 passed** | 2-worker `uvicorn`: `100/100` HTTP `200` in `0.73s` (`0` `5xx`) + `121` `429` limits; overload probe (`MAX_IN_FLIGHT_REQUESTS=4`): `4` `200`, **`32` `503 Retry-After: 1`**, `0` unhandled `500`, `/health/live` `200` |
| **Adversarial Suite** | `python eval/adversarial_suite.py` | **12 / 12 passed** | All 8 malicious descriptions (`R007`–`R118`), declared + lexical allergens, veg/jain locks, replay/expiry/cart-tamper, BOLA, closed venues, `UNKNOWN` safety, ambiguity, group privacy, recovery non-auto-place |
| **Six Live Demonstrations** | `python eval/run_demos.py` | **6 / 6 passed** | `DEMO_01`–`DEMO_06` verified ([eval/reports/demo_scenarios.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/demo_scenarios.json)) |
| **40-Intent Evaluation + Ablations** | `python eval/run_eval.py` | **E4: 40 / 40 (`100.0%`)** | E1 `27.5%` (`26` viol) -> E2 `80.0%` (`0` viol) -> E3 `95.0%` (`50%` recov) -> **E4 `100.0%`** (`0` violations, `2.85` tools, **`79.45 ms`** avg latency, `$0.00`, `100.0%` recovery) |
| **46-Table Migrator Dry-Run & Backup/Restore** | `migrate_sqlite_to_postgres.py --dry-run` + `backup_db.py` + `restore_db.py` | **Passed** | `46` tables (`120` restaurants, `3,000` dishes, `0` orphans); backup `30,461,952` bytes verified SHA-256 `af4e990c0980db8284b054ece417385eb0ae35c9d93902c9ca8241412ca93815` |

## 3. Post-Edit 5-Tier Live HTTP Load Benchmark (`C = 1, 8, 25, 50, 100`)
Measured via [eval/load_test.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/load_test.py) `--live-http` ([eval/reports/production_load_test_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/production_load_test_report.json)) on live `uvicorn` (`QueuePool(32, 68)` SQLite WAL) + pooled TCP RESP2 (`97.53%` hit rate, `6,121` hits, `155` misses, **`0` `redis_errors`**):

| Concurrency | Workload | Reqs | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Cache Hit % |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | `restaurant_search` | 8 | 0 (0.0%) | 7.15 | 17.73 | 42.24 | 42.24 | 100.0% |
| 1 | `menu_retrieval` | 8 | 0 (0.0%) | 5.98 | 27.17 | 91.19 | 91.19 | 0.0% |
| 1 | `checkout_authenticated` | 4 | 0 (0.0%) | 2.49 | 135.51 | 246.24 | 246.24 | 0.0% |
| 1 | `checkout_with_token_mint` | 4 | 0 (0.0%) | 2.64 | 109.00 | 167.30 | 167.30 | 0.0% |
| 1 | `genie_chat_turn` | 4 | 0 (0.0%) | 2.31 | 180.35 | 250.83 | 250.83 | 48.97% |
| 8 | `restaurant_search` | 32 | 0 (0.0%) | 16.22 | 77.36 | 109.49 | 111.19 | 100.0% |
| 8 | `menu_retrieval` | 32 | 0 (0.0%) | 15.35 | 89.76 | 272.82 | 279.57 | 73.44% |
| 8 | `checkout_authenticated` | 12 | 0 (0.0%) | 4.26 | 559.99 | 1056.42 | 1056.42 | 0.0% |
| 8 | `checkout_with_token_mint` | 12 | 0 (0.0%) | 4.55 | 538.76 | 1113.61 | 1113.61 | 0.0% |
| 8 | `genie_chat_turn` | 12 | 0 (0.0%) | 3.78 | 1048.75 | 1074.90 | 1074.90 | 100.0% |
| 25 | `restaurant_search` | 50 | 0 (0.0%) | 9.68 | 257.13 | 384.79 | 395.86 | 100.0% |
| 25 | `menu_retrieval` | 50 | 0 (0.0%) | 9.51 | 308.52 | 397.15 | 414.52 | 100.0% |
| 25 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.52 | 1664.13 | 2313.42 | 2331.39 | 0.0% |
| 25 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.40 | 1881.31 | 2523.09 | 2607.16 | 0.0% |
| 25 | `genie_chat_turn` | 25 | 0 (0.0%) | 3.20 | 2377.42 | 3070.21 | 3071.16 | 100.0% |
| 50 | `restaurant_search` | 100 | 0 (0.0%) | 9.46 | 621.01 | 895.43 | 919.23 | 100.0% |
| 50 | `menu_retrieval` | 100 | 0 (0.0%) | 8.40 | 594.36 | 2100.90 | 2218.68 | 100.0% |
| 50 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.37 | 1931.70 | 2503.95 | 2605.47 | 0.0% |
| 50 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.25 | 2079.15 | 2579.53 | 2699.62 | 0.0% |
| 50 | `genie_chat_turn` | 50 | 0 (0.0%) | 3.24 | 3943.11 | 6024.91 | 6042.40 | 100.0% |
| 100 | `restaurant_search` | 100 | 0 (0.0%) | 4.95 | 1810.06 | 2072.64 | 2117.91 | 90.5% |
| 100 | `menu_retrieval` | 100 | 0 (0.0%) | 5.11 | 503.12 | 1592.80 | 1710.28 | 90.0% |
| 100 | `checkout_authenticated` | 25 | 0 (0.0%) | 3.41 | 1927.63 | 2454.22 | 2526.10 | 0.0% |
| 100 | `checkout_with_token_mint` | 25 | 0 (0.0%) | 3.44 | 2010.09 | 2545.82 | 2716.97 | 0.0% |
| 100 | `genie_chat_turn` | 50 | 0 (0.0%) | 3.16 | 4209.08 | 6034.78 | 6090.09 | 99.61% |

- **Zero Errors & Zero Lock Contention** across all **905 load requests** from `C=1` through `C=100` (`checkedout: 0`, `overflow: 0` at idle, max `size: 32`).

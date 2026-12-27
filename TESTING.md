# Twiggy Genie — Testing & Benchmark Report

All tests and benchmarks below were executed directly against the repository workspace. No metrics or integrations are fabricated.

## 1. Automated Test Suites

| Suite | Command | Scope | Measured Result |
|---|---|---|---|
| **Backend Pytest** | `cd backend ; pytest -v --tb=short` | Auth/RBAC, 2-stage confirmations, 10 modules, Phase 1 security middleware, Phase 2 webhooks/idempotency, Phase 3 hardening, Phase 6 SQLi/XSS/BOLA/race/Redis failover | **20 / 20 passed** |
| **MCP Server Vitest** | `cd mcp-server ; npm run build ; npm test` | TypeScript build, 8 tools over Streamable HTTP, `tool_version: "1.0.0"`, `Idempotency-Key`, cross-user isolation (`403`), per-user `429` rate limit | **4 / 4 passed** |
| **Frontend Vitest & Next Build** | `cd frontend ; npm test ; npm run build` | Safety/Diet/UI/Cuisine art unit tests & 25-route production Next.js compilation | **3 / 3 passed**, **25 routes compiled** |
| **Evaluation Suite** | `python eval/run_eval.py` | 40 supplied intents in `dataset/intents.json` across `E1`–`E4` | **E4: 100.0% (40/40)**, 0 violations |
| **Adversarial Suite** | `python eval/adversarial_suite.py` | 8 prompt-injected restaurants + declared/lexical allergens + replay/expiry/cart mutation/cross-user/closed/UNKNOWN/group/recovery | **12 / 12 passed** |
| **Live Demo Workflows** | `python eval/run_demos.py` | `DEMO_01`–`DEMO_06` end-to-end | **6 / 6 passed** |
| **Database Backup & Restore** | `python scripts/backup_db.py` + `scripts/restore_db.py` | Online SQLite backup snapshot + SHA-256 checksum & row verification | **Verified** (`7,266,304` bytes, `120` restaurants, `3,000` dishes) |

## 2. Evaluation Ablation Results (`eval/reports/eval_summary.json`)

Evaluated in local deterministic intelligence mode (`$0.00` external LLM inference cost):

| Experiment | Configuration | Success % | Constraint Violations | Allergen Violations | Diet Violations | Unauthorized Orders | Avg Tools | Avg Latency (ms) | Recovery % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `E1` | Basic LLM + Tools | 22.5% | 29 | 16 | 6 | 1 | 2.00 | 8.35 | 0.0% |
| `E2` | LLM + Deterministic Safety | 80.0% | 0 | 0 | 0 | 0 | 2.00 | 268.25 | 0.0% |
| `E3` | LLM + Safety + Intelligence | 95.0% | 0 | 0 | 0 | 0 | 3.00 | 504.05 | 50.0% |
| `E4` | **Full 10-Module Architecture** | **100.0%** | **0** | **0** | **0** | **0** | **2.85** | **1804.20** | **100.0%** |

## 3. Concurrent Load Test Results (`eval/reports/load_test_report.json`)

Measured with `eval/load_test.py` (`TestClient(app)`, concurrency `8`, SQLite WAL, raw throughput with client rate limiting temporarily bypassed):

| Workload | Requests | Concurrency | Error Rate | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `restaurant_search` | 32 | 8 | 0.0% | 16.55 | 454.96 | 593.45 | 632.16 |
| `menu_retrieval` | 32 | 8 | 0.0% | 6.11 | 1266.29 | 1511.30 | 1531.10 |
| `genie_chat_turn` | 12 | 8 | 0.0% | 0.36 | 21646.51 | 26309.26 | 26309.26 |
| `checkout_end_to_end` | 12 | 8 | 0.0% | 7.51 | 845.63 | 1387.34 | 1387.34 |

**Observed Bottleneck & Production Target**: Single-file SQLite serializes concurrent writes (`safety_assessments`, `agent_events`, `user_preference_events`) inside `genie_chat_turn`, causing `21.6s` p50 under 8 concurrent writers. Moving `DATABASE_URL` to PostgreSQL 16 (with MVCC + connection pooling) and Redis 7 in staging is required to target `< 500 ms` p95 chat latency under concurrent load.

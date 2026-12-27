# Twiggy Genie — Phase 5 Public Staging & Multi-Process Loopback E2E Report

## 1. Execution Scope Clarification
- **Public Cloud Staging Verified?**: **No** (blocked by missing local Docker/Postgres/Redis binaries, unset external secrets, and expired cloud trial billing — zero public staging URL exists yet).
- **Loopback Multi-Process HTTP E2E & Regression Suites Executed Post-Final Edits?**: **Yes — 100% passed across all 8 suites below.**

## 2. Post-Edit Verification Results

| Suite | Scope & Execution Mode | Result | Key Metrics & Verified Evidence |
|---|---|---|---|
| **Backend Pytest Suite** | `pytest -p no:cacheprovider -v --tb=short` (ASGI + SQLAlchemy + TCP RESP harnesses) | **35 / 35 passed** (`44.03s`) | Auth/RBAC, HMAC checkout, 10 innovations, Phase 1–6 security, Phase 4 eval password lock + URI normalizer, Phase 5 DB pool (`>=32`), socket pooling, `503` backpressure, SQL `LIMIT`, Postgres DDL, Redis failover |
| **Remote MCP Server** | `cd mcp-server ; npm run build ; npm test` against live spawned `uvicorn` `:8123` | **5 / 5 passed** (`tests 8.20s`, `tsc` clean) | 8 mandatory Streamable HTTP tools (`v1.0.0`), Bearer token isolation, `Idempotency-Key`, distributed Redis rate limiting (`429`) |
| **Frontend Web App** | `cd frontend ; npm test ; npm run build` | **3 / 3 passed** (`45ms`); **`next build` clean** | Compiled `25` App Router route entries (`23` static + dynamic routes + `/_not-found`) |
| **Live Multi-Process HTTP E2E** | `python eval/live_http_e2e.py` (`uvicorn` + Node `mcp-server` + Next `next start` + TCP RESP2 over real sockets) | **10 / 10 passed** | Auth refresh `jti` revocation, search/menu RESP2 cache (`cache_hits: 3`), Allergy Shield, Genie chat (`6` recs), payment/webhook/refund, `PAYMENT_FAILURE` recovery, group privacy, MCP/REST cart sync + `403` hijack block, Redis `SHUT_RDWR` failover, `8` Next.js SSR routes HTTP `200` ([eval/reports/live_http_e2e_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/live_http_e2e_report.json)) |
| **Multi-Worker C=100 & Overload Probe** | `python eval/overload_and_multiworker_check.py` (2-worker `uvicorn` + `1`-worker `MAX_IN_FLIGHT=4` backpressure) | **2 / 2 probes passed** | `100/100` HTTP `200` in `0.524s` across 2 workers + `121` `429` limits; `32` clean `503 Retry-After: 1` responses on forced overload ([eval/reports/overload_and_multiworker_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/overload_and_multiworker_report.json)) |
| **Adversarial Security Suite** | `python eval/adversarial_suite.py` | **12 / 12 passed** | All 8 malicious restaurants (`R007`..`R118`), declared + lexical allergens, veg/jain locks, replay/expiry/cart-tamper, BOLA, closed restaurants, `UNKNOWN` safety, ambiguity, group privacy, non-auto recovery |
| **Six Live Demonstrations** | `python eval/run_demos.py` | **6 / 6 passed** | Natural-language discovery (`Pani Puri (Regular)`), injection defense (`R007`), constrained substitution (`Pani Puri (Large)`), 5-member group order (`₹260`), recovery preview, MCP + Genie shared cart |
| **40-Intent Evaluation + Ablations** | `python eval/run_eval.py` | **E4: 40 / 40 (`100.0%`)** | E1 `27.5%` (`26` violations) -> E2 `80.0%` (`0` viol) -> E3 `95.0%` (`50%` recov) -> **E4 `100.0%`** (`0` violations, `2.85` avg tools, **`89.67 ms`** avg latency, `$0.00`, `100.0%` recovery) |
| **Migrator Dry-Run & DB Backup/Restore** | `migrate_sqlite_to_postgres.py --dry-run`, `backup_db.py`, `restore_db.py` | **Passed** | `43` tables audited (`120` restaurants, `3,000` dishes, `0` orphans); backup `24,862,720` bytes restored identically |

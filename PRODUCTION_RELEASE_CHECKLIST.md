# Twiggy Genie — Phase 4 Production Release Checklist

## Status Legend
- `[PASS]` Verified locally / over multi-process loopback HTTP after final Phase 4 edits.
- `[BLOCKED]` Requires user action / external infrastructure or credentials outside this sandbox.

## Checklist

| Area | Status | Verification Evidence / Remaining Action |
|---|---|---|
| **Dataset Integrity (`R001`–`R120`, `D0001`–`D3000`)** | `[PASS]` | `120` restaurants, `3,000` dishes, `0` missing fields, `0` duplicates, `0` invalid FKs, `0` JSON/CSV diffs ([eval/reports/dataset_import_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/dataset_import_report.json)) |
| **All 10 Innovation Modules & 8 MCP Tools** | `[PASS]` | Verified across `30/30` Pytest, `5/5` MCP Vitest, `40/40` E4 eval (`36.75 ms` avg, `0` violations), `6/6` demos |
| **Frontend Production Build (25 Routes) & UI Tests** | `[PASS]` | `3/3` Vitest (`94ms`), `next build` compiled cleanly (`23` App Router entries + `/_not-found`), `8` live SSR routes verified HTTP `200` |
| **Multi-Process Loopback HTTP Integration (`uvicorn` + Node MCP + Next.js + TCP RESP2)** | `[PASS]` | `10/10` checks passed ([EXTERNAL_HTTP_TEST_REPORT.md](file:///c:/Users/sarveshwaran/Downloads/twiggy/EXTERNAL_HTTP_TEST_REPORT.md)) |
| **Security & Adversarial Defenses** | `[PASS]` | `12/12` adversarial scenarios passed; fail-closed staging secret check, eval password-login lock, HMAC checkout, webhook replay, and log redaction passed |
| **Database Backup & Verified Restore** | `[PASS]` | `twiggy_backup_20261226T153354Z.sqlite3` (`18,923,520` bytes, SHA-256 `bbd88fec9e83271000d0e71eed0d78010286bf98c863c7dbdfaf0f60ece628c9`) restored `120`/`3,000` cleanly |
| **Offline PostgreSQL DDL & Topological Migrator** | `[PASS]` | `alembic upgrade head --sql` Postgres DDL compiled; `43`-table topological migrator idempotent on clean target mirror |
| **Live PostgreSQL Execution & Staging Bench** | `[BLOCKED]` | Blocked by absent local Docker/Postgres + expired Railway trial (`"Your trial has expired..."`). Upgrade Railway billing or boot [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) host, run `alembic upgrade head` & `migrate_sqlite_to_postgres.py`. |
| **Live External Redis 7 Daemon & C=100 Re-Test** | `[BLOCKED]` | Local `redis-server`/`memurai` absent; `85/100` HTTP errors on `C=100` burst (`restaurant_search`) under single-worker Windows SQLite + test TCP backlog. Re-run `eval/load_test.py --live-http` against Postgres + Redis 7 + multi-worker `uvicorn`. |
| **External Payment & LLM Credentials (`Stripe`, `Razorpay`, `OpenAI`, `Gemini`)** | `[BLOCKED]` | Only `local_sandbox` payment webhook & `deterministic_local` planner active; set provider env vars and re-run test-mode end-to-end checks before live enablement. |
| **Public Cloud HTTPS Staging Domain & CI/CD Deploy** | `[BLOCKED]` | Awaiting billing upgrade / cloud host + `.env.staging.example` secrets (`validate_runtime_secrets()` enforces >=32 char non-default secrets). |

# Twiggy Genie — Phase 5 Final Production Readiness Assessment

## 1. Environment Distinction Matrix

| Capability / Control | Local Dev / SQLite WAL | Multi-Process Loopback HTTP + TCP RESP2 | Cloud Staging / Production |
|---|---|---|---|
| **Dataset (`120` Restaurants, `3,000` Dishes, `40` Intents)** | **Verified** (`0` missing fields, `0` orphans, SHA-256 matched) | **Verified** | Ready (`seed/importer.py` & `migrate_sqlite_to_postgres.py`) |
| **All 10 Innovation Modules & 8 MCP Tools (`v1.0.0`)** | **Verified** (`E4 40/40`, `6/6` demos) | **Verified** (`10/10` E2E, `5/5` MCP Vitest) | Containerized (`Dockerfiles` + `docker-compose.yml`) |
| **Deterministic Allergy Shield & Safety Invariants** | **Verified** (`12/12` adversarial, `0` violations) | **Verified** (un-cached DB checkout checks, `403` BOLA/MCP isolation) | Fail-closed config (`validate_runtime_secrets()`) |
| **C=100 Concurrency, Pooling & Graceful `503` Backpressure** | **Verified** (`5/5` Phase 5 tests) | **Verified** (`0/100` errors on C=100 search; `100/100` in `0.524s` on 2-worker run; `503 Retry-After`) | Requires live PostgreSQL MVCC validation for write saturation |
| **PostgreSQL 16 + `pgvector` Database** | Fallback (`SQLite WAL`) + Offline DDL compiled | Topological mirror & `--dry-run` verified (`43` tables) | **Blocked** (no local Docker/Postgres; Railway trial expired) |
| **Redis 7 Caching, Locks & Distributed `429`** | In-memory TTL fallback tested | **Verified** (`97.83%` hit rate, `0` errors, `SHUT_RDWR` failover) | **Blocked** (external `redis-server` daemon / cloud host not provisioned) |
| **Payments, LLMs, POS & Courier Providers** | `local_sandbox` + `deterministic_local` active | `local_sandbox` webhooks + refunds verified live | **`stripe_test` / `razorpay_test` / `OpenAI` / `Gemini` blocked on unset keys**; external POS/Delivery have no partner credentials |
| **Public HTTPS Domain & TLS Reverse Proxy** | N/A | Next `next start` (`8` SSR routes HTTP `200`) | **Blocked** ([deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf) ready; cloud host & TLS certs pending) |

## 2. Exact Next Actions to Reach Verified Live Cloud Staging
1. **Provision Infrastructure Host / Upgrade Billing**: Enable a paid plan on Railway or launch an Ubuntu Docker host using [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) (`postgres` + `redis` + `backend` + `worker` + `mcp-server` + `frontend` + `nginx`).
2. **Configure Production Secrets**: Set >=32-character random secrets for `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, `LOCAL_WEBHOOK_SECRET`, plus `POSTGRES_PASSWORD`, `REDIS_URL`, and `APP_ENV=staging` (based on [.env.staging.example](file:///c:/Users/sarveshwaran/Downloads/twiggy/.env.staging.example)).
3. **Supply External Sandbox Credentials (Optional as Needed)**: Add test keys for `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET`, `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` / `RAZORPAY_WEBHOOK_SECRET`, `OPENAI_API_KEY`, and `GEMINI_API_KEY`.
4. **Initialize & Validate Live Cloud Stack**:
   ```bash
   cd backend && alembic upgrade head && python -m app.seed.importer
   cd .. && python scripts/migrate_sqlite_to_postgres.py --source-url sqlite:///./backend/twiggy_genie.db --target-url "$DATABASE_URL"
   python eval/load_test.py --live-http --workers 4
   ```
   Confirm `GET https://<staging-api>/api/v1/health/ready`, inspect live `pg_dump` backup/restore, and run sandbox webhook tests against the deployed public HTTPS endpoints.

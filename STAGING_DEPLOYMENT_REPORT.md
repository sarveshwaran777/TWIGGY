# Twiggy Genie — Phase 4 Staging Deployment Report

## 1. Executive Summary
Staging cloud deployment via a live hosted platform was **attempted and honestly blocked** by missing local container/database binaries and an expired Railway billing trial, while **local multi-process HTTP staging simulation** (`uvicorn` API + Node.js `mcp-server` + Next.js `next start` + TCP RESP2 store over real loopback sockets) was **executed and verified 10/10** ([EXTERNAL_HTTP_TEST_REPORT.md](file:///c:/Users/sarveshwaran/Downloads/twiggy/EXTERNAL_HTTP_TEST_REPORT.md)).

No fabricated staging URL is claimed anywhere in this repository.

## 2. Infrastructure & Credential Audit

### Local Host Tooling (`Get-Command`)
- **Present**: `python` (`3.14.3`), `node` (`22.x`), `npm`, `winget`
- **Missing locally**: `docker`, `podman`, `psql`, `redis-server`, `memurai`, `nginx`, `railway`, `netlify`, `vercel`, `stripe`, `gh`, `cloudflared`

### Cloud Provider Check
| Platform | Account / Identity Status | Attempted Action & Exact Outcome |
|---|---|---|
| **Railway (`railway_mcp`)** | Signed in as `sarveshwaran777` (`sarvesh729.07@gmail.com`), workspace `d82b5c3e-a4b5-45ab-94db-b81e297bc117`, `0` projects | `create-project(name="twiggy-genie-staging")` failed with: `"Your trial has expired. Please select a plan to continue using Railway."` |
| **Netlify (`netlify_netlify`)** | Signed in as `Sarveshwaran M` (`sarvesh729.07@gmail.com`, team `nf_team_dev`) | Available for static/Next.js frontend, but does not run a bundled FastAPI + PostgreSQL + Redis + Python worker stack natively without external cloud hosting for backend & databases. |

### Unset Environment Secrets / Credentials
- Workspace `.env`: absent (`has_dot_env=False`; only template [.env.staging.example](file:///c:/Users/sarveshwaran/Downloads/twiggy/.env.staging.example) exists).
- Unset env variables: `DATABASE_URL`, `REDIS_URL`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `RAZORPAY_KEY_ID`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `RAILWAY_TOKEN`, `NETLIFY_AUTH_TOKEN`.

## 3. Cloud Readiness Improvements Implemented in Phase 4
1. **Managed Postgres URL Auto-Normalization** ([backend/app/config.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/config.py)):
   - Added `_normalize_database_url` (`@model_validator(mode="after")`) automatically converting `postgres://...` and `postgresql://...` URIs (injected by Railway/Neon/Supabase/Render) into `postgresql+psycopg://...` so SQLAlchemy uses `psycopg` v3 cleanly.
   - Tested and verified in [test_phase4_cloud_and_checkout.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase4_cloud_and_checkout.py).
2. **Dynamic Platform `PORT` Binding Across Containers**:
   - [backend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/Dockerfile): runs `alembic upgrade head && python -m app.seed.importer && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`.
   - [mcp-server/src/index.ts](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/src/index.ts): listens on `process.env.PORT || process.env.MCP_PORT || 8080`.
   - [frontend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/Dockerfile): starts `npx next start -H 0.0.0.0 -p ${PORT:-3000}`.
3. **Upload Exclusion Contexts**:
   - Added [.railwayignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.railwayignore) and [.dockerignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.dockerignore) excluding `node_modules/`, `frontend/.next/`, `mcp-server/dist/`, `backups/`, `backend/*.db*`, `__pycache__/`, and `.git/`.
4. **Full Compose & Reverse Proxy Configuration** (verified in repo):
   - [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml): 6 services (`postgres` `pgvector/pgvector:pg16`, `redis:7-alpine`, `backend`, `worker` running `python -m app.worker`, `mcp-server`, `frontend`).
   - [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf): TLS 1.2/1.3 HTTPS termination, `auth_edge` (`10r/s`) & `api_edge` (`30r/s`) rate-limit zones, unbuffered SSE/Streamable HTTP routing for `/api/` and `/mcp`.
   - [.github/workflows/ci.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/.github/workflows/ci.yml): automated CI verification across Alembic Postgres DDL, Pytest, eval/adversarial/demo suites, MCP, and Next.js build.

## 4. Exact Steps Required for Live Cloud Staging Bring-Up
1. Upgrade billing on Railway workspace `d82b5c3e-a4b5-45ab-94db-b81e297bc117` (or provision a Docker-capable Linux VM / cloud host).
2. Provision `PostgreSQL` (with `pgvector`) + `Redis 7`, populate strong >=32-char `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, and `LOCAL_WEBHOOK_SECRET` with `APP_ENV=staging`, and deploy `backend`, `worker`, `mcp-server`, and `frontend`.
3. Run `alembic upgrade head`, `python -m app.seed.importer` (or `python scripts/migrate_sqlite_to_postgres.py`), and re-run `python eval/load_test.py --live-http` against the live staging HTTPS endpoint.

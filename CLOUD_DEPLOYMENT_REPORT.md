# Twiggy Genie — Phase 5 Cloud Deployment Report

## 1. Honest Deployment Status
- **Externally Accessible Cloud Staging URLs**: **None deployed**. No live public URLs are claimed or fabricated.
- **Root Blockers Encountered During Audit**:
  1. **Railway Billing Blocker**: Project provisioning through Railway MCP returned `"Your trial has expired. Please select a plan to continue using Railway."`
  2. **Missing Local Container / Cloud Tooling**: `docker`, `podman`, `psql`, `redis-server`, `memurai`, `nginx`, `railway`, `netlify`, `vercel`, `flyctl`, `render`, `aws`, `gcloud`, and `az` are not installed on this workstation.
  3. **Unset Environment Secrets**: Workspace `.env` is absent, and `DATABASE_URL`, `REDIS_URL`, `STRIPE_SECRET_KEY`, `RAZORPAY_KEY_ID`, `OPENAI_API_KEY`, and `GEMINI_API_KEY` are unset.

## 2. Services Prepared & Verified Ready for Container Deployment

| Service | Artifacts Prepared | Runtime Hardening Applied in Phase 4–5 | Local / Loopback Verification |
|---|---|---|---|
| **FastAPI Backend (`backend`)** | [backend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/Dockerfile) | Auto-runs `alembic upgrade head && python -m app.seed.importer`, binds `0.0.0.0:${PORT:-8000}`, `--workers ${WEB_CONCURRENCY:-1}`, `--backlog 2048`, auto-normalizes `postgres://` & `postgresql://` -> `postgresql+psycopg://`, `QueuePool(32, 68)`, `503 Retry-After` backpressure | Live HTTP (`uvicorn` 1-worker & 2-worker), `35/35` Pytest |
| **Background Worker (`worker`)** | [backend/app/worker.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/worker.py), [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) | Runs `python -m app.worker` separately from multi-worker API processes, Redis distributed lock `lock:simulator_tick`, expired unconsumed confirmation pruning | Simulator & lock acquisition verified |
| **Remote MCP Server (`mcp-server`)** | [mcp-server/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/Dockerfile), [mcp-server/src/index.ts](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/src/index.ts) | Streamable HTTP at `/mcp`, honors `PORT \|\| MCP_PORT \|\| 8080`, 8 typed tools (`v1.0.0`), Bearer token isolation, `403` session hijack guard, distributed Redis rate limiting | `5/5` Vitest + live Node subprocess E2E (`tools_count: 8`) |
| **Next.js 15 Frontend (`frontend`)** | [frontend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/Dockerfile) | Multi-stage Node 22 build, honors `PORT` (`npx next start -H 0.0.0.0 -p ${PORT:-3000}`), 25 App Router route entries | `3/3` Vitest, `next build` clean, `8` SSR routes HTTP `200` |
| **PostgreSQL 16 + pgvector (`postgres`)** | [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml), [docker/postgres/init.sql](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker/postgres/init.sql) | Persistent `pgdata` volume, `pg_isready` health check, `max_connections=200`, `vector` & `pg_trgm` extensions | Offline Postgres DDL compiled cleanly; live Postgres awaiting cloud/Docker host |
| **Redis 7 (`redis`)** | [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) | `--appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru`, `redisdata` volume, health check | Verified against live TCP RESP2 store; external `redis-server` daemon awaiting host |
| **Nginx Reverse Proxy & CI/CD** | [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf), [.github/workflows/ci.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/.github/workflows/ci.yml) | TLS 1.2/1.3, `auth_edge` (`10r/s`) & `api_edge` (`30r/s`) zones, unbuffered `/api/` & `/mcp` proxying, `HSTS`, `nosniff`, `DENY`, [.railwayignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.railwayignore), [.dockerignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.dockerignore) | Config templates & CI syntax reviewed |

## 3. Production Secret Guard Verification
- [backend/app/config.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/config.py) enforces `validate_runtime_secrets()` at ASGI & worker startup: if `APP_ENV` is `staging` or `production`, default `"dev-only"` strings or `< 32`-char values for `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, or `LOCAL_WEBHOOK_SECRET` immediately fail closed (`RuntimeError`).
- Confirmed via `test_runtime_secret_validation_fail_closed` in [test_phase4_cloud_and_checkout.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase4_cloud_and_checkout.py).

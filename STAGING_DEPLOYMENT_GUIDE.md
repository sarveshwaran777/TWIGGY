# Twiggy Genie — Staging Deployment Guide

## 1. Local Deployment Preparation Completed
- [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml): Configured 6 services (`postgres` pgvector:pg16 with `init.sql` & tuning, `redis` 7-alpine AOF LRU, `backend` API, dedicated `worker` service running `python -m app.worker`, `mcp-server`, and `frontend`), persistent volumes, and health checks.
- [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf): TLS 1.2/1.3 HTTPS reverse proxy routing `/` (`:3000`), `/api/` (`:8000`, unbuffered SSE), and `/mcp` (`:8080`, Streamable HTTP) with Nginx edge rate-limit zones (`auth_edge` & `api_edge`) and security headers.
- Environment templates: [.env.staging.example](file:///c:/Users/sarveshwaran/Downloads/twiggy/.env.staging.example) & [.env.production.example](file:///c:/Users/sarveshwaran/Downloads/twiggy/.env.production.example) aligned with `backend/app/config.py` (`validate_runtime_secrets()` enforces non-default 32+ char secrets in `staging` and `production`).
- CI/CD: [.github/workflows/ci.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/.github/workflows/ci.yml) runs offline Postgres DDL compilation, Alembic + seeder, migration dry-run, 27 Pytest tests, eval/adversarial/demo suites, DB backup, MCP build+test, and Frontend test+build.

## 2. Exact Staging Bring-Up Commands (On Docker / Cloud Host)
1. Provision TLS certificates (`fullchain.pem`, `privkey.pem`) for Nginx and copy `.env.staging.example` -> `.env` with strong random secrets (`JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, `LOCAL_WEBHOOK_SECRET`, `POSTGRES_PASSWORD`).
2. Start database, Redis, API, background worker, MCP server, and frontend:
   ```bash
   docker compose up --build -d postgres redis
   docker compose run --rm backend alembic upgrade head
   docker compose run --rm backend python -m app.seed.importer
   ```
3. Migrate pre-seeded local state (optional if transferring dev orders/history; otherwise seeder populates all 120 restaurants & 3,000 dishes):
   ```bash
   python scripts/migrate_sqlite_to_postgres.py --source-url sqlite:///./backend/twiggy_genie.db --target-url "$DATABASE_URL"
   ```
4. Launch remaining services and verify health probes:
   ```bash
   docker compose up -d backend worker mcp-server frontend
   curl -f http://localhost:8000/api/v1/health/ready
   curl -f http://localhost:8080/health
   ```
5. Re-run concurrent load benchmarks directly against the staging PostgreSQL + Redis topology via `eval/load_test.py` and verify backup/restore with `pg_dump` / `scripts/backup_db.py`.

## 3. Honest Disclosure
Live staging deployment has **not** executed yet because neither Docker/PostgreSQL/Redis nor a remote staging host/cloud credentials exist in this local Windows environment.

# Twiggy Genie — Production Deployment & DevOps Guide

## Environments
- **Development**: `.env.example` — SQLite WAL + in-memory rate limiting + deterministic local AI + sandbox payments.
- **Staging**: `.env.staging.example` — PostgreSQL 16 (`pgvector`), Redis 7, `APP_ENV=staging` (enforces non-default signing secrets).
- **Production**: `.env.production.example` — PostgreSQL + TLS Redis, `APP_ENV=production` fail-closed secret verification, Nginx TLS 1.2/1.3 reverse proxy.

## Docker Compose Deployment
1. Configure secrets (never commit `.env`):
   - Set strong `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, `LOCAL_WEBHOOK_SECRET`, and Postgres credentials.
2. Launch all 5 services (`postgres`, `redis`, `backend`, `mcp-server`, `frontend`):
   ```bash
   docker compose up --build -d
   ```
3. Run database migrations & idempotent seed inside `backend`:
   ```bash
   docker compose exec backend alembic upgrade head
   docker compose exec backend python -m app.seed.importer
   ```
4. Place [deploy/nginx/nginx.conf](deploy/nginx/nginx.conf) in front of `:3000`, `:8000`, and `:8080` to terminate TLS cleanly for `/`, `/api/`, and `/mcp` (with proxy buffering disabled for SSE streams).

## Health & Readiness Probes
- **Liveness**: `GET /api/health/live` -> process responsiveness (`200 OK`)
- **Readiness**: `GET /api/health/ready` -> executes `SELECT 1` DB connectivity verification (`200 OK` when ready)
- **MCP Health**: `GET :8080/health` -> active sessions & registered tool list

## Backup & Restore Runbook
```powershell
# Create SHA-256 verified backup snapshot (SQLite online backup API or PostgreSQL pg_dump custom format)
python scripts/backup_db.py

# Restore & verify catalog row counts and SHA-256 checksum
python scripts/restore_db.py backups/<backup-filename>
```

See also [docs/deployment.md](docs/deployment.md) and [.github/workflows/ci.yml](.github/workflows/ci.yml).

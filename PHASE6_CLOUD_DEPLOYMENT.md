# Twiggy Genie — Phase 6 Cloud Deployment Report

## 1. Honest Hosting, Billing & Credentials Audit
Per Phase 6 execution rules ("do not make paid purchases or enable paid services without authorization; do not assume free tier or trial availability"), no paid cloud infrastructure was created, and **no public staging URL exists yet**.

### Observed Blockers Preventing Live Cloud Deployment
1. **Cloud Billing Authorization Required**:
   - **Railway**: Connected personal workspace holds `0` projects; attempting project creation returned: `"Your trial has expired. Please select a plan to continue using Railway."` Creating paid resources requires user billing authorization.
   - **Other Managed PaaS / Hyperscalers (`Render`, `AWS`, `Google Cloud`, `Azure`, `VPS`)**: No `RENDER_API_KEY`, `FLY_API_TOKEN`, `AWS_*`, `GCP`, `Azure`, `HETZNER_TOKEN`, or `DIGITALOCEAN_ACCESS_TOKEN` credentials are configured, and CLI tools (`docker`, `podman`, `railway`, `netlify`, `vercel`, `flyctl`, `render`, `aws`, `gcloud`, `az`, `psql`, `redis-server`, `memurai`, `nginx`) are absent on this workstation.
   - **Netlify**: Active web account (`site_count: 12`) fits frontend Next.js hosting, but cannot natively co-locate FastAPI + asyncio `worker` + stateful Streamable HTTP MCP server + Redis 7 + Managed PostgreSQL in a single private VPC/project.
2. **Environment Secrets & Gateway Keys Unset**:
   - No `.env` file is present; `DATABASE_URL`, `REDIS_URL`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `OPENAI_API_KEY`, and `GEMINI_API_KEY` are unset.

## 2. Deployment Architecture Ready for Immediate Bring-Up
All 7 services are defined, containerized, port-dynamic, and CI-verified in [docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml) and [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf):

| Component | Artifact | Phase 6 Readiness & Health Endpoint |
|---|---|---|
| **FastAPI Backend** | [backend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/Dockerfile) | Runs `alembic upgrade head` (`a1b2c3d4e5f6`) + idempotent `seed/importer.py`, binds `${PORT:-8000}`, `--workers ${WEB_CONCURRENCY:-1} --backlog 2048`, `QueuePool(32, 68)`, `503 Retry-After` backpressure; `/api/v1/health/ready` |
| **Background Worker** | [backend/app/worker.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/worker.py) | `python -m app.worker`, Redis distributed lock (`lock:simulator_tick`), expired confirmation pruning |
| **Remote MCP Server** | [mcp-server/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/Dockerfile) | Node 22 Streamable HTTP (`/mcp`, 8 typed tools `v1.0.0`), honors `PORT \|\| MCP_PORT \|\| 8080`, shared Redis rate limit; `/health` |
| **Next.js 15 Frontend** | [frontend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/Dockerfile) | Multi-stage Node 22 build (`26` App Router routes including `/pilot`), binds `${PORT:-3000}` |
| **PostgreSQL 16 + pgvector** | [docker/postgres/init.sql](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker/postgres/init.sql) | Persistent `pgdata` volume, `vector` + `pg_trgm` extensions, `pg_isready` probe |
| **Redis 7** | `redis:7-alpine` in Compose | `--appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru`, `redisdata` volume |
| **Reverse Proxy & Upload Context** | [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf), [.dockerignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.dockerignore), [.railwayignore](file:///c:/Users/sarveshwaran/Downloads/twiggy/.railwayignore) | TLS 1.2/1.3, HSTS, `auth_edge` (`10r/s`) & `api_edge` (`30r/s`), unbuffered `/api/` & `/mcp` SSE |

## 3. Authorization & Provisioning Gate
Please confirm **which hosting option and budget tier** from [MONTHLY_INFRASTRUCTURE_COST.md](file:///c:/Users/sarveshwaran/Downloads/twiggy/MONTHLY_INFRASTRUCTURE_COST.md) you authorize before any paid provisioning or DNS setup begins.

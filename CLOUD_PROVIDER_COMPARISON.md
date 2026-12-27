# Twiggy Genie — Phase 5 Cloud Provider Comparison

## 1. Platform Requirements Profile
Twiggy Genie consists of six tightly coupled runtime components ([docker-compose.yml](file:///c:/Users/sarveshwaran/Downloads/twiggy/docker-compose.yml)):
1. **Next.js 15 Web Application** (25 App Router routes, SSR + static)
2. **FastAPI Backend** (`/api/v1/*` + SSE streams, Python 3.12+)
3. **Background Order Worker** (`python -m app.worker`, lock-coordinated async loop)
4. **TypeScript Remote MCP Server** (`@modelcontextprotocol/sdk` Streamable HTTP at `/mcp`, stateful session isolation + shared Redis throttling)
5. **Managed PostgreSQL 16** (`pgvector` extension, transactional row locks, `JSONB`, 43 tables)
6. **Managed Redis 7** (shared catalog cache, sliding-window rate limits, distributed lock `lock:simulator_tick`)

## 2. Cloud Hosting & Infrastructure Comparison

*(Pricing figures reflect standard published baseline structures; free-tier allowances, trial credits, and commercial quotas depend on account billing verification and were not assumed available.)*

| Criteria | Railway | Render | Fly.io | AWS (ECS Fargate + RDS + ElastiCache) | Google Cloud (Cloud Run + Cloud SQL + Memorystore) | Azure (Container Apps + Azure DB + Azure Cache) | Netlify / Vercel (Frontend Specialists) |
|---|---|---|---|---|---|---|---|
| **Managed PostgreSQL** | Native plugin (metered RAM/CPU + `$0.15/GB-mo` storage) | Managed Postgres (starts `~$6/mo` `256 MB` + `$0.30/GB-mo`; free DBs expire after `30d`) | Managed Postgres (Developer tier starts `~$4/mo`, volume `$0.15/GB-mo`) | Amazon RDS for PostgreSQL (Multi-AZ optional) | Cloud SQL for PostgreSQL (auto-grow storage, HA optional) | Azure Database for PostgreSQL | Netlify DB / Neon / external Postgres (no built-in multi-container Python+Redis plane) |
| **Managed Redis** | Native Redis plugin (metered usage) | Managed Key-Value (starts `~$10/mo` `256 MB`) | Self-hosted Docker/Machine + Volume or Upstash integration | Amazon ElastiCache | Cloud Memorystore (requires VPC connector for Cloud Run) | Azure Cache for Redis | Requires external managed Redis |
| **Persistent Storage** | Yes (Volumes `$0.15/GB-mo`) | Persistent Disks | NVMe Volumes (`$0.15/GB-mo`) | EBS / EFS / S3 | Persistent Disk / GCS | Azure Files / Managed Disks | Object/Blob only (stateless functions) |
| **Background Workers** | Native continuous container service | Native Background Worker type | Separate Always-On Machine | ECS Service / Worker Task | Cloud Run Worker / Always-on CPU instance | Container App background replica | Limited to serverless/scheduled functions |
| **Docker Support** | Native per-service `Dockerfile` | Native `Dockerfile` & Blueprint YAML | Native `Dockerfile` on Firecracker Micro-VMs | First-class OCI images (ECR) | First-class OCI images (Artifact Registry) | First-class OCI images (ACR) | Static / serverless adapters |
| **Next.js & FastAPI Co-Hosting** | Both in one private project network | Both in one private Render network | Global anycast Machines in one org private mesh | Full VPC internal routing via ALB | HTTPS Load Balancer + Serverless NEGs + VPC | Internal VNet + Ingress | Optimal for Next.js; FastAPI + long-lived MCP SSE are limited |
| **Baseline Pricing Model** | Usage credit (`$5/mo` Hobby, `$20/mo` Pro) + egress `$0.05/GB` | Workspace plan (`$25/mo` Pro) + fixed per-service instances (`~$7/mo` web+) + `$0.15/GB` egress | Pay-per-second micro-VMs (`~$2.19+/mo` per small VM) + `$0.02+/GB` egress | Lowest raw compute at scale (Graviton/Spot), extra ALB/NAT/cross-AZ fees | Millisecond request-based compute billing + always-on minimums if needed | Higher pay-as-you-go base rates unless using Azure Reservations | Usage/credit plans for web & edge functions |
| **Deployment Complexity** | **Low** (single CLI / Compose-aligned) | **Low–Medium** (Blueprint YAML / Docker) | **Medium** (`fly.toml` per app, manual Redis HA) | **High** (IAM, VPC, Subnets, NAT, ALB, Target Groups) | **Medium–High** (VPC Access Connector, IAM, Cloud SQL proxy) | **High** (VNet, Container Env, RBAC, Private Endpoints) | **Low** for frontend alone; awkward for 6-service backend |

## 3. Observed Local Account / Platform Readiness Audit (Redacted)
- **Local Machine CLIs**: `docker`, `podman`, `psql`, `redis-server`, `memurai`, `nginx`, `railway`, `netlify`, `vercel`, `flyctl`, `render`, `aws`, `gcloud`, `az`, `stripe`, `gh`, and `cloudflared` are **not installed**.
- **Railway MCP Check**: Connected personal workspace contains `0` projects; invoking project creation failed with `"Your trial has expired. Please select a plan to continue using Railway."`
- **Netlify MCP Check**: Connected web-hosting account is active for web/serverless sites, but lacks a built-in native orchestration plane for persistent FastAPI + Python asyncio background worker + long-lived Streamable HTTP MCP server + Redis 7 together.
- **Unconfigured Provider Credentials**: No `.env` file exists; `DATABASE_URL`, `REDIS_URL`, `RENDER_API_KEY`, `FLY_API_TOKEN`, `STRIPE_SECRET_KEY`, `RAZORPAY_KEY_ID`, `OPENAI_API_KEY`, and `GEMINI_API_KEY` are unset.

## 4. Recommended Architecture for Twiggy Genie

### Recommendation 1 — Fastest Path to Verified Cloud Staging: **Railway (Paid Plan) or Render**
For staging with all six services (`postgres`, `redis`, `backend`, `worker`, `mcp-server`, `frontend`) running continuously with internal private networking:
- Run **Railway** (once an active Hobby/Pro plan is enabled) or **Render** using the existing [backend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/Dockerfile), [mcp-server/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/mcp-server/Dockerfile), and [frontend/Dockerfile](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/Dockerfile) (already updated to bind dynamic `$PORT`), with managed PostgreSQL + managed Redis on the same private network.
- Optionally host Next.js on **Netlify** or **Vercel** while keeping **FastAPI + Worker + MCP Server + PostgreSQL + Redis** co-located on a container host so DB, Redis, and SSE streams remain low-latency inside one private network.

### Recommendation 2 — Commercial SaaS Production Target: **Google Cloud Run + Cloud SQL + Memorystore** (or **AWS ECS Fargate + RDS + ElastiCache**)
- Place TLS termination, WAF, and path-based routing (`/api/*`, `/mcp`, `/`) behind a managed Application Load Balancer / CDN matching [deploy/nginx/nginx.conf](file:///c:/Users/sarveshwaran/Downloads/twiggy/deploy/nginx/nginx.conf) (with response buffering disabled for SSE & `/mcp`).
- Run `min-instances >= 1` for `mcp-server`, `backend`, and the dedicated single-leader background `worker` (`lock:simulator_tick` coordinated in Redis) inside a single VPC region.

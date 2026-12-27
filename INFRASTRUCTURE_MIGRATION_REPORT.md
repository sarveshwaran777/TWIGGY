# Twiggy Genie — Infrastructure Migration Report (Phase 3)

## Executive Summary
Twiggy Genie's runtime architecture has been upgraded to support production PostgreSQL 16 + pgvector connection pooling, Redis 7 caching/rate-limiting/distributed locks with safe automatic fallback, dedicated background workers, Nginx TLS reverse proxy rate limiting, and high-efficiency batched SQLAlchemy query execution.

### Environment & Infrastructure Limitations (Honest Disclosure)
- **Local Host Constraints**: On this Windows workstation, `docker`, `psql`, `pg_isready`, `initdb`, `redis-server`, and `memurai` are not installed, and WSL distro access is unavailable in the execution environment.
- **What Executed Live vs. Verified Offline**:
  - Live FastAPI ASGI backend, Alembic migrations (`5226d86df5fa`), idempotent seeder, SQLite WAL with memory-mapped temp/cache PRAGMAs, TCP RESP2 Redis protocol client + embedded RESP test server, Next.js 15 production build (25 routes), and TypeScript MCP server (`@modelcontextprotocol/sdk` Streamable HTTP) over live `uvicorn` were all executed and verified directly.
  - PostgreSQL schema DDL (`pgvector`, `JSONB`, foreign keys, unique constraints, and 9 composite indexes) was verified via offline PostgreSQL SQL dialect compilation (`alembic upgrade head --sql`), and topological data migration (`scripts/migrate_sqlite_to_postgres.py`) was verified with `--dry-run` and a clean target engine mirror test (`3/3` tests passed).
  - Live external cloud PostgreSQL/Redis clusters and external paid APIs (`OpenAI`, `Gemini`, `Stripe`, `Razorpay`, POS/Fleet) were not contacted due to absent credentials/daemons.

## Target Production Topology
```
Next.js Frontend (25 App Router routes, :3000)
  -> Nginx TLS 1.2/1.3 Reverse Proxy (edge rate-limit zones + unbuffered SSE)
  -> FastAPI Commerce & Intelligence Backend (:8000, /api/v1 & /api)
       ├─ PostgreSQL 16 (+ pgvector, QueuePool pool_size=20, max_overflow=30)
       ├─ Redis 7 (rate limiting, catalog/provenance cache, distributed locks, pub/sub)
       └─ External Provider Adapters (OpenAI/Gemini, Stripe/Razorpay Test, POS/Delivery)
  -> Dedicated Background Worker (python -m app.worker, lock-coordinated ticks)
  -> TypeScript Remote MCP Server (:8080/mcp, Streamable HTTP, 8 tools v1.0.0)
```

## Phase Completion Matrix
- **Phase A (PostgreSQL Migration Architecture)**: Pool config, 9 composite indexes (`5226d86df5fa`), `docker/postgres/init.sql`, updated `docker-compose.yml` with `worker` service, topological migrator (`scripts/migrate_sqlite_to_postgres.py`).
- **Phase B (Redis Implementation)**: Unified Redis/RESP2/in-memory cache (`backend/app/cache.py`) with hit/miss tracking, `SlidingWindowRateLimiter`, simulator lock coordination, and prefix invalidation.
- **Phase C (Genie Chat & Catalog Optimization)**: Eliminated ~4,000 N+1 provenance queries via batched `preload_dish_provenance`, reduced Genie Chat turn commits from 3 to 1 tight `locked_transaction`, and sped up `genie_chat` p50 by **25.44x** (`21,646.51 ms -> 850.98 ms` at concurrency 8).
- **Phase D (Multi-Concurrency Load Tests)**: Benchmarked Concurrency `1, 8, 25, 50, 100` across Search, Menu, Checkout, and Genie Chat with 0.0% error rates.
- **Phase E (MCP Hardening)**: Added TCP RESP Redis distributed throttling (`mcp-server/src/rateLimiter.ts`) with in-memory fallback (`5/5` MCP tests passed).
- **Phase F (Provider Safety)**: Fixed `RazorpayTestPaymentAdapter` to fail closed (`503`) without keys and exposed `/api/v1/providers/health`.
- **Phase G–H (Staging Configs & Full Regression)**: Hardened Nginx rate zones, `.env.{staging,production}.example`, `.github/workflows/ci.yml`, verified backup/restore, and reran all test suites cleanly.

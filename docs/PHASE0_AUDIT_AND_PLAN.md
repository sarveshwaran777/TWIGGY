# Twiggy Genie — Phase 0 Repository Audit, Dependency Report & Prioritized Plan

## 1. Repository Inventory & Current Architecture

### Directory & Component Map
- **Dataset (`dataset/`)**: Read-only source of truth (`120` restaurants `R001`–`R120`, `3,000` dishes `D0001`–`D3000`, `40` intents, `6` cities). Zero missing fields, zero duplicates, zero FK violations, zero JSON/CSV diffs. `9` closed venues (`is_open=false`), `8` prompt-injection restaurant descriptions, `875` dishes with `allergens=[]`.
- **Backend (`backend/`)**: FastAPI (`app/main.py`), SQLAlchemy 2 + Alembic (`760e19bb3330_initial_schema.py` — 32 application tables), SQLite WAL local DB (`twiggy_genie.db`) with PostgreSQL JSONB+`FOR UPDATE` compatibility, in-memory cache/pub-sub fallback (`cache.py`), background order lifecycle simulator (`services/simulator.py`), deterministic core (`core/security.py`, `core/injection.py`, `core/geo.py`), 10 innovation services (`innovations/`), and multi-agent orchestrator (`agents/`).
- **Remote MCP Server (`mcp-server/`)**: TypeScript `@modelcontextprotocol/sdk` `StreamableHTTPServerTransport` at `/mcp` (`src/index.ts`, `src/tools.ts`, `src/schemas.ts`, `src/backendClient.ts`) exposing all 8 mandatory tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) with Bearer verification and audit proxy (`/api/mcp/audit`).
- **Frontend (`frontend/`)**: Next.js 15 + React 19 + TypeScript + Tailwind CSS + Framer Motion + Recharts across 20 routes (`/`, `/auth`, `/genie`, `/genie/[sessionId]`, `/restaurants`, `/restaurants/[id]`, `/menu`, `/cart`, `/orders`, `/orders/preview`, `/orders/[id]`, `/groups`, `/substitutions`, `/optimizer`, `/preferences`, `/safety`, `/developer`, `/mcp-connect`, `/admin`, `/evaluation`).
- **Evaluations (`eval/`)**: `run_eval.py` (40 intents + E1–E4 ablations), `adversarial_suite.py` (12 security scenarios), `run_demos.py` (6 end-to-end demonstrations).

### Target Production Flow
```mermaid
flowchart LR
    U["User / External MCP Client"] --> WA["Next.js Web App / Streamable HTTP /mcp"]
    WA --> GW["FastAPI Gateway (/api/v1/* + /api/* aliases, Correlation ID, Rate Limiter)"]
    GW --> AUTH["JWT + Token Revocation + RBAC + CSRF/Session Controls"]
    AUTH --> ORCH["Genie Orchestrator (9 Agents + LLM Adapters)"]
    ORCH --> INN["10 Innovation Modules"]
    INN --> SAFE["Deterministic Allergy & Diet Shield (Fail-Closed UNKNOWN/BLOCKED)"]
    SAFE --> COM["Commerce Services (Cart, 2-Stage HMAC Confirmation, Idempotency)"]
    COM --> INT["Provider Integration Layer (Restaurant / Delivery / Payment + Signed Webhooks)"]
    INT --> DB["PostgreSQL (+ Redis Cache/Rate Limiter)"]
```

- **Synchronous path**: HTTP API requests, authentication, Allergy Shield evaluations, cart mutations, preview/place atomic confirmation checks, MCP tool execution.
- **Asynchronous path**: Order lifecycle simulator ticks, SSE streaming (`/api/genie/stream/{session_id}`), payment webhook reconciliation, background audit flushing.
- **External service dependencies**: OpenAI / Gemini APIs (optional; deterministic local mode when keys unset), Stripe / Razorpay test sandboxes (optional; signed local sandbox test mode when keys unset), Managed PostgreSQL + Redis in staging/production.

---

## 2. Dependency Inventory

| Package / Component | Current Role | Status |
|---|---|---|
| `fastapi 0.115.6`, `uvicorn 0.32.1` | Backend API & SSE server | Active & Verified |
| `sqlalchemy >=2.0.36`, `alembic 1.14.0` | ORM & database migrations | Active; needs Phase 2 additive migration |
| `pydantic >=2.10`, `pydantic-settings 2.7.1` | Schema & env validation | Active; needs production secret checks |
| `bcrypt`, `PyJWT` | Password hashing & Bearer JWT | Active; needs session fixation / refresh hardening |
| `openai`, `google-genai` | Configurable LLM adapters | Present; local deterministic mode active when keys unset |
| `psycopg[binary]`, `pgvector`, `redis` | Production PG + Redis drivers | Listed in `requirements.txt` (runtime PG/Redis not installed on host) |
| `@modelcontextprotocol/sdk ^1.12.0`, `express`, `zod` | TypeScript Streamable HTTP MCP server | Active & Verified (`3/3` tests) |
| `next ^15.2.4`, `react ^19`, `recharts`, `framer-motion`, `lucide-react`, `tailwindcss` | Frontend SPA/SSR + charts | Active & Verified (`20/20` routes build) |

---

## 3. Technical Gap Analysis

| Priority | Area | Observed Gap in Current Codebase | Phase Addressed |
|---|---|---|---|
| **P0 (Critical)** | Security & Auth | Production secret startup validation missing (`JWT_SECRET` / `CONFIRMATION_HMAC_SECRET`); no API rate limiting; no `X-Correlation-ID` tracing; `/api/admin/analytics` allows non-admin eval users without operational separation; no `Idempotency-Key` support on checkout; no security headers (`X-Content-Type-Options`, `X-Frame-Options`, `CSP`). | Phase 1 |
| **P0 (Critical)** | Payment & Webhook Security | No `PaymentProvider` interface, no `payments`/`refunds` persistence, no HMAC webhook signature verification or replay protection, no tax (GST) & transparent fee breakdown in checkout totals. | Phase 2 |
| **P1 (High)** | Restaurant & Delivery Adapters | Catalog/ETA logic coupled inline in services rather than behind `RestaurantProvider` & `DeliveryProvider` interfaces; no `restaurant_integrations` or `delivery_tracking` tables. | Phase 2 |
| **P1 (High)** | API Versioning | Endpoints exist at `/api/*` only; missing `/api/v1/*` domain-organized routes with backward-compatible `/api/*` aliases. | Phase 1 / Phase 2 |
| **P1 (High)** | Safety Provenance & Trust | Missing `dish_ingredients`, `dish_allergen_evidence`, `cross_contamination_evidence`, `trust_review_cases` tables; Module 08 lacks price discrepancy detector, customer feedback, and human review workflow; Module 06 lacks sensitive-attribute guard; Module 03 lacks prep-time comparison; Module 09 lacks failure classification taxonomy. | Phase 3 |
| **P1 (High)** | Observability | No real p50/p95/p99 latency percentile tracking, API volume/error counters, or payment/safety/UNKNOWN operational alert dashboard. | Phase 1 & 4 |
| **P2 (Medium)** | Frontend UX (22 Experiences) | Missing dedicated `/onboarding`, `/dishes/[id]`, `/orders/payment`, and `/recovery` pages; missing local food category visual assets; `/admin` lacks latency percentile & alert filters. | Phase 4 |
| **P2 (Medium)** | MCP Hardening | Missing tool version metadata (`1.0.0`), per-user MCP rate limiting, retry/backoff policy on backend HTTP client, and `idempotency_key` parameter support on `place_order`. | Phase 5 |
| **P1 (High)** | Testing & Reliability | Missing extended security suite (SQLi, XSS, BOLA, rate limit, webhook forgery, payment replay, duplicate concurrency, secret leak, session fixation), integration tests, load test benchmarks (`p50/p95/p99`), and reliability/chaos tests. | Phase 6 |
| **P2 (Medium)** | Production DevOps & Docs | Missing reverse proxy (`nginx.conf`), CI/CD workflow (`.github/workflows/ci.yml`), DB backup/restore scripts & test, env separation files, readiness/liveness probes (`/api/health/live`, `/api/health/ready`), and full Section 13 documentation suite. | Phase 7 |

---

## 4. Prioritized Execution Roadmap

1. **Phase 1 — Architecture & Security Foundation**: Correlation IDs, rate limiting (Redis + in-memory token bucket), security headers, production secret guard, RBAC + `/api/v1` router dual-mounting, `/api/health/live` & `/api/health/ready`, observability metrics collector (`p50/p95/p99`, error/safety counters), idempotency key store.
2. **Phase 2 — Commerce Integration Layer & Migration**: Alembic migration `0002_production_tables` adding `restaurant_integrations`, `dish_ingredients`, `dish_allergen_evidence`, `cross_contamination_evidence`, `payments`, `refunds`, `payment_webhook_events`, `delivery_tracking`, `trust_review_cases`, `idempotency_keys`, `restaurant_feedback`; `RestaurantProvider`, `DeliveryProvider`, `PaymentProvider` (local sandbox + Stripe/Razorpay test adapter + signed webhooks + auto-refunds); tax & fee breakdown in checkout.
3. **Phase 3 — Intelligence & Safety Hardening**: Upgrade all 10 innovation modules cleanly with provenance tables, fail-closed safety, prep-time substitution comparisons, sensitive-attribute guard, trust feedback + human review + discrepancy check, failure classification taxonomy.
4. **Phase 4 — Frontend Production UX**: Add `/onboarding`, `/dishes/[id]`, `/orders/payment`, `/recovery`; add local SVG/food category visual assets; enhance `/admin` with real p50/p95/p99 & alert state panels; preserve clean light warm-neutral UI across all 22+ views.
5. **Phase 5 — MCP Interoperability Hardening**: Tool versioning, MCP per-user rate limiter, timeout + bounded retry with backoff, `idempotency_key` in `place_order`, expanded MCP Vitest assertions.
6. **Phase 6 — Testing, Load & Reliability Validation**: Re-run all 40 intents, all 12 + 12 extended adversarial security tests, integration tests, concurrent load test (`p50/p95/p99`, throughput), and chaos reliability tests.
7. **Phase 7 — Production DevOps & Complete Docs**: Backup/restore scripts + verification test, Nginx reverse proxy, `.github/workflows/ci.yml`, environment templates, and all 11 documentation files in Section 13.

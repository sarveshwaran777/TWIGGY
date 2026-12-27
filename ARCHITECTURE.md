# Twiggy Genie — Production Architecture

## End-to-End Request & Commerce Flow

```
User
  -> Web Application (Next.js 15 / React 19 App Router, 25 routes)
  -> API Gateway / Reverse Proxy (Nginx TLS 1.2/1.3, security headers)
  -> Security & Observability Middleware (Correlation-ID, Rate Limiter, MetricsRegistry)
  -> Authentication & RBAC (bcrypt + JWT with jti revocation + /api/v1/auth/refresh)
  -> Genie Orchestration (Intent -> Specialized Agents -> Safety Gateway -> Commerce Executor)
  -> 10 Intelligence Modules (Discovery, Allergy Shield, Substitution, Optimizer, Multi-Merchant, Preferences, Group, Trust, Recovery, MCP Fabric)
  -> Deterministic Safety Engine (PASS / BLOCKED / UNKNOWN; fail-closed on missing evidence)
  -> Commerce & Integration Adapters (RestaurantProvider, DeliveryProvider, PaymentProvider, Idempotency-Key + HMAC Stage-1/Stage-2 Confirmations)
  -> PostgreSQL (+ pgvector) / SQLite WAL + Redis (+ In-Memory Fallback)
```

## Synchronous vs. Asynchronous Boundaries

| Category | Mechanism | Guarantees |
|---|---|---|
| **Synchronous API** | FastAPI REST endpoints (`/api/v1/*` and backward-compatible `/api/*`) | Pydantic v2 validation, per-user BOLA ownership checks, SQLAlchemy transactional commits, row locks on confirmation consumption |
| **Streaming SSE** | `GET /api/v1/genie/stream/{session_id}` & `/mcp` `GET` SSE | Real-time agent trace delivery and MCP Streamable HTTP notifications without buffering |
| **Asynchronous Simulator / Workers** | Background order lifecycle worker (`SIMULATOR_ENABLED`) | Advances `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` safely when enabled |
| **Signed Webhooks** | `POST /api/v1/webhooks/payments/{provider}` | HMAC signature verification, `300s` replay window, `(provider, event_id)` deduplication, automatic reconciliation & refunds |

## External Service Capabilities & Honest Mode Disclosure

- **LLMs (`OpenAI` / `Gemini`)**: Adapter interface ready via `OPENAI_API_KEY` / `GEMINI_API_KEY`. When keys are unset, runs deterministic local intent decomposition & response synthesis (`$0.00` inference cost).
- **Payments (`local_sandbox`, `stripe_test`, `razorpay_test`)**: `local_sandbox` executes complete payment intents, captures, refunds, and HMAC-verified webhooks without storing raw card numbers or CVVs. `stripe_test` and `razorpay_test` require provider test credentials to activate live calls.
- **Restaurant POS & External Delivery Fleet**: Abstracted behind `RestaurantProvider` and `DeliveryProvider`; external vendor APIs report `available: false` unless commercial partner credentials are wired.
- **Database & Cache**: Production schema targets PostgreSQL 16 + pgvector and Redis 7 (defined in `docker-compose.yml`); standalone local verification runs via SQLite WAL + thread-safe in-memory rate limiting/cache fallback.

See also [docs/architecture.md](docs/architecture.md) and [docs/implementation-plan.md](docs/implementation-plan.md).

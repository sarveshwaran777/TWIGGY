# Twiggy Genie — Implementation Plan & Dependency Graph

## 1. Phase Dependency Graph

```mermaid
flowchart LR
    P1["Phase 1: Dataset & Workspace Audit"] --> P2["Phase 2: Architecture & Schema Docs"]
    P2 --> P3["Phase 3: DB, Alembic Migrations, Seeder & Auth"]
    P3 --> P4["Phase 4: Commerce APIs, ETA & Order Simulator"]
    P4 --> P5["Phase 5: Remote TypeScript MCP Server (8 Tools)"]
    P5 --> P6["Phase 6: MCP Connectivity & Isolation Tests"]
    P3 --> P7["Phase 7: 10 Innovation Modules"]
    P4 --> P7
    P7 --> P8["Phase 8: Multi-Agent Orchestrator & Genie SSE"]
    P4 --> P9["Phase 9: Next.js Frontend (20 Pages) & Admin/Dev Console"]
    P7 --> P9
    P8 --> P9
    P5 --> P10["Phase 10: Automated Eval (40 Intents) & Ablations E1-E4"]
    P8 --> P10
    P9 --> P11["Phase 11: E2E Integration, Adversarial Security & 6 Live Demos"]
    P10 --> P11
    P11 --> P12["Phase 12: Docker Compose, Deployment Configs & Final README"]
```

## 2. Target Repository Structure

```text
twiggy/
├── dataset/                        # Read-only source dataset (120 restaurants, 3000 dishes, 40 intents)
├── docs/
│   ├── architecture.md
│   ├── implementation-plan.md
│   ├── database-schema.md
│   ├── dataset-import-report.md
│   ├── api-reference.md
│   ├── demo-scenarios.md
│   └── deployment.md
├── backend/
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       └── 760e19bb3330_initial_schema.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI app + lifespan (order simulator + startup checks)
│   │   ├── config.py               # Pydantic settings (.env driven)
│   │   ├── database.py             # SQLAlchemy async/sync session + locking helpers
│   │   ├── cache.py                # Redis async client with in-process fallback
│   │   ├── logging_config.py       # Structured JSON logging with secret redaction
│   │   ├── core/
│   │   │   ├── security.py         # bcrypt hashing, JWT Bearer auth, HMAC confirmation signing
│   │   │   ├── injection.py        # Malicious catalog detector & sanitizer
│   │   │   └── geo.py              # Haversine distance, city centroid fallbacks, ETA engine
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── base_types.py
│   │   │   ├── catalog.py          # restaurants, dishes, restaurant_data_versions, dish_safety_metadata
│   │   │   ├── auth.py             # users, user_profiles, user_allergens, auth_tokens
│   │   │   ├── commerce.py         # carts, cart_items, order_confirmations, orders, order_items, order_events
│   │   │   ├── intelligence.py     # safety_assessments, safety_evidence, user_preferences*, substitution_candidates, trust_assessments, multi_restaurant_sessions
│   │   │   ├── collaboration.py    # group_sessions, group_members, group_baskets, group_basket_items
│   │   │   ├── recovery.py         # recovery_cases, recovery_candidates
│   │   │   └── agents_mcp.py       # agent_sessions, agent_events, mcp_client_sessions, mcp_tool_audit, audit_logs
│   │   ├── schemas/                # Pydantic v2 request/response schemas
│   │   ├── seed/
│   │   │   ├── __init__.py
│   │   │   └── importer.py         # Idempotent JSON importer + CSV cross-validator + report generator
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── catalog_service.py
│   │   │   ├── cart_service.py
│   │   │   ├── order_service.py    # Strict 2-stage preview -> place with row lock & cart hash
│   │   │   └── simulator.py        # Background order lifecycle worker
│   │   ├── innovations/            # Innovations 01-09
│   │   │   ├── food_intelligence.py
│   │   │   ├── allergy_shield.py
│   │   │   ├── substitution.py
│   │   │   ├── price_optimizer.py
│   │   │   ├── multi_restaurant.py
│   │   │   ├── preferences.py
│   │   │   ├── group_ordering.py
│   │   │   ├── trust.py
│   │   │   └── recovery.py
│   │   ├── agents/                 # 9 specialized agents + LangGraph-style state-machine orchestrator
│   │   │   ├── llm_client.py       # OpenAI / Gemini adapter with deterministic local fallback
│   │   │   ├── state.py
│   │   │   ├── specialized.py
│   │   │   └── orchestrator.py
│   │   └── routers/                # FastAPI routers (auth, commerce, intelligence, genie, admin, mcp_bridge)
│   ├── tests/                      # Pytest unit, integration, adversarial security, and demo tests
│   ├── requirements.txt
│   └── Dockerfile
├── mcp-server/                     # Innovation 10: Remote TypeScript MCP Server
│   ├── package.json
│   ├── tsconfig.json
│   ├── src/
│   │   ├── index.ts                # HTTP + StreamableHTTPServerTransport at /mcp + Bearer auth
│   │   ├── backendClient.ts        # Authenticated FastAPI client
│   │   ├── schemas.ts              # Zod typed input/output schemas for 8 tools
│   │   └── tools.ts                # 8 mandatory tools registration
│   ├── tests/
│   │   └── mcp.test.ts             # Vitest client + isolation + schema tests
│   └── Dockerfile
├── frontend/                       # Next.js + TypeScript + Tailwind + Recharts + Framer Motion
│   ├── package.json
│   ├── next.config.ts
│   ├── vercel.json
│   ├── src/
│   │   ├── app/                    # All 20 required pages
│   │   ├── components/             # Layout shell, Genie chat, live cart, cards, charts
│   │   ├── lib/                    # Typed API client, auth store, formatters
│   │   └── tests/                  # Vitest + Playwright tests
│   └── Dockerfile
├── eval/
│   ├── run_eval.py                 # 40 intents runner + E1..E4 ablation benchmark
│   ├── adversarial_suite.py        # 12 adversarial security scenarios
│   ├── run_demos.py                # 6 end-to-end live demonstration scenarios
│   └── reports/                    # Generated JSON, CSV, and Markdown reports
├── docker-compose.yml
├── .env.example
└── README.md
```

## 3. Key Architectural Decisions

1. **Deterministic Safety Gateway**: Safety checks (`PASS` / `BLOCKED` / `UNKNOWN`) are computed purely in Python (`allergy_shield.py`), backed by declared allergens plus lexical risk inference (e.g., flagging `Fish Fry` as `fish` risk even when `allergens=[]`). LLM prompts cannot override safety blocks.
2. **Dual-Database & Dual-Cache Compatibility**: Models and migrations support PostgreSQL (`JSONB`, `FOR UPDATE`, pgvector) in production/Docker while running seamlessly on SQLite + in-process cache when local Postgres/Redis binaries are unavailable.
3. **LLM Integration with Explicit Local Mode**: `llm_client.py` supports `OPENAI_API_KEY` and `GEMINI_API_KEY` with structured outputs and bounded retries; when no external key is set, it runs an explicit, deterministic local NLP/tool-orchestration mode without pretending an external LLM responded.
4. **Single-Mutation Commerce Executor**: Only `CommerceExecutor` calls cart/order mutation services, ensuring strict two-stage preview/confirmation validation, cart hash binding, and ₹2,000+ extra confirmation rules.
5. **Real MCP TypeScript Server**: Implemented using `@modelcontextprotocol/sdk` (`StreamableHTTPServerTransport`) on `/mcp` with per-request Bearer token propagation to the FastAPI backend so every external client (ChatGPT, Claude, Cursor, MCP Inspector) shares exact user-scoped carts, orders, and audit trails.

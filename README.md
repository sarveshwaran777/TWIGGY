# TWIGGY GENIE

**The Intelligence Layer for AI-Native Food Commerce**

Twiggy Genie is a safety-first, multi-agent AI food commerce platform powered by the Model Context Protocol (MCP). It bridges conversational intelligence across **Twiggy Genie Web**, **ChatGPT**, **Claude**, **Gemini**, **Cursor**, and **MCP Inspector** with deterministic dietary/allergen safety enforcement, two-stage HMAC-signed transaction security, and ten interconnected intelligence modules.

---

## Architecture Overview

```mermaid
flowchart TB
    Web["Next.js Web App (25 Routes)"] --> Proxy["Nginx TLS Reverse Proxy"]
    Clients["ChatGPT / Claude / Cursor / MCP Inspector"] -->|"Bearer + Streamable HTTP (/mcp)"| MCP["TypeScript MCP Server (8 Tools, v1.0.0)"]
    Proxy --> API["FastAPI Commerce & Integration API (/api/v1 & /api)"]
    MCP --> API
    API --> Orch["Multi-Agent Genie Orchestrator (9 Agents)"]
    Orch --> Shield["Deterministic Allergy & Diet Shield (PASS / BLOCKED / UNKNOWN)"]
    Orch --> Tx["Two-Stage Order Confirmation (Cart Hash + HMAC + Idempotency-Key)"]
    API --> Adapters["Restaurant / Delivery / Payment Sandbox & Webhook Adapters"]
    API --> DB["PostgreSQL (+ pgvector) / SQLite WAL"]
    API --> Cache["Redis (+ In-Memory Rate Limit & Fallback)"]
    Sim["Background Order Lifecycle Simulator"] --> DB
```

See detailed documentation:
- **[Business Design Package (M1–M6 BRD, Workflow Diagrams, Audit & Roadmap)](business-design/README.md)**
- [Production Architecture](ARCHITECTURE.md) & [System Diagrams](docs/architecture.md)
- [Production Readiness & Known Gaps](PRODUCTION_READINESS.md)
- [Security Controls](SECURITY.md)
- [API Documentation (/api/v1)](API_DOCUMENTATION.md)
- [MCP Integration Guide](MCP_INTEGRATION.md)
- [Database Schema (43 Tables, 2 Alembic Migrations)](DATABASE_SCHEMA.md)
- [Testing & Load Benchmark Report](TESTING.md)
- [Deployment & Backup/Restore Runbook](DEPLOYMENT.md)
- [Environment Variables](ENVIRONMENT_VARIABLES.md) & [Incident Response](INCIDENT_RESPONSE.md)

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS, Lucide Icons, Framer Motion, Recharts, Vitest |
| **Backend** | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, bcrypt, PyJWT, OpenAI & Gemini SDKs + Deterministic Local Mode |
| **MCP Server** | TypeScript, `@modelcontextprotocol/sdk` (`StreamableHTTPServerTransport`), Express, Zod, Vitest |
| **Database & Cache** | PostgreSQL 16 + pgvector, Redis 7 (with automatic SQLite + in-memory fallback for standalone local execution) |
| **Testing & Eval** | Pytest, Vitest, MCP Client SDK E2E tests, 40-intent automated evaluator, 12-scenario adversarial security suite |

---

## Ten Original Innovation Modules

1. **Genie Cognitive Food Intelligence Engine** (`backend/app/innovations/food_intelligence.py`) — Intent decomposition, hard constraint gates, and 5-factor explainable scoring (`0.30 Preference + 0.25 Price + 0.20 ETA + 0.15 Quality + 0.10 Memory`).
2. **Genie Allergy Shield** (`backend/app/innovations/allergy_shield.py`) — Deterministic `PASS / BLOCKED / UNKNOWN` evaluation with lexical risk inference (e.g., `Fish Fry` -> `fish`) and strict cross-contamination non-claim policy.
3. **Smart Dish Substitution Engine** (`backend/app/innovations/substitution.py`) — Constraint-preserving alternatives with side-by-side price/spice/similarity comparisons and explicit user approval before cart mutation.
4. **Genie Price Optimizer** (`backend/app/innovations/price_optimizer.py`) — Multi-objective optimization across dish prices, distance delivery fees, promos (`GENIE15`, `FREEDEL`, `FLAT50`), ETA, and quality.
5. **Multi-Restaurant Basket Intelligence** (`backend/app/innovations/multi_restaurant.py`) — Orchestrates multi-merchant meal sessions while preserving the single-restaurant cart and order confirmation contract.
6. **Predictive Preference Intelligence** (`backend/app/innovations/preferences.py`) — Consent-governed preference memory with confidence scores and user view/edit/disable/delete controls.
7. **Genie Group Intelligence** (`backend/app/innovations/group_ordering.py`) — Collaborative group sessions with secure invite links, member profile privacy isolation, conflict alerts, and cost split calculation.
8. **Restaurant Trust Intelligence** (`backend/app/innovations/trust.py`) — 6-dimension catalog quality and prompt-injection detection (explicitly disclaimed as information integrity, not hygiene certification).
9. **Autonomous Order Recovery Engine** (`backend/app/innovations/recovery.py`) — Failure detection, constraint-preserving recovery candidates, and mandatory new `confirmation_id` approval (never auto-places).
10. **Universal MCP Commerce Fabric** (`mcp-server/`) — Authenticated `/mcp` Streamable HTTP endpoint synchronizing shared user carts, orders, and audit trails across external AI clients.

---

## Environment Variables

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Key variables:
- `DATABASE_URL`: PostgreSQL URL (`postgresql+psycopg://...`) or SQLite (`sqlite:///./twiggy_genie.db`)
- `REDIS_URL`: Redis URL (`redis://localhost:6379/0`) or leave empty for local in-memory pub/sub fallback
- `JWT_SECRET` & `CONFIRMATION_HMAC_SECRET`: Signing keys (replace dev defaults in production)
- `OPENAI_API_KEY` / `GEMINI_API_KEY` / `LLM_PROVIDER`: Optional external LLM credentials (`auto` uses explicit deterministic local intelligence mode when unset)
- `BACKEND_URL`, `MCP_PORT`, `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MCP_URL`

---

## Local Setup, Migrations & Dataset Seeding

All commands assume Python 3.12+ and Node.js 20+:

```powershell
# 1. Install backend dependencies & run Alembic migrations
cd backend
pip install -r requirements.txt
alembic upgrade head

# 2. Seed dataset idempotently (120 restaurants R001-R120, 3,000 dishes D0001-D3000)
python -m app.seed.importer

# 3. Install & build MCP server
cd ..\mcp-server
npm install
npm run build

# 4. Install & build Next.js frontend
cd ..\frontend
npm install
npm run build
```

---

## Starting All Services

Run each service in a separate terminal (or use `docker compose up --build`):

```powershell
# Terminal 1: FastAPI Commerce Backend + Order Simulator (:8000)
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Remote TypeScript MCP Server (:8080/mcp)
cd mcp-server
npm start

# Terminal 3: Next.js Genie Web App (:3000)
cd frontend
npm start
```

---

## Evaluation Token & External MCP Connection

Generate an isolated evaluation Bearer token (`POST /api/eval/token`):

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Connect any Streamable HTTP MCP client (Claude, Cursor, MCP Inspector) to:
- **Endpoint**: `http://127.0.0.1:8080/mcp` (or public HTTPS URL in production)
- **Header**: `Authorization: Bearer <token>`

### Mandatory MCP Tools (8)
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

---

## Running Tests & Automated Evaluations

```powershell
# Backend unit, security, innovation & orchestrator tests
cd backend ; pytest -v

# Remote MCP Streamable HTTP & cross-user isolation tests
cd mcp-server ; npm test

# Frontend component tests
cd frontend ; npm test

# 40-intent automated evaluation + E1-E4 ablations
python eval/run_eval.py

# 12-scenario adversarial security suite
python eval/adversarial_suite.py

# 6 live demonstration scenarios
python eval/run_demos.py

# Concurrent load benchmark (p50/p95/p99 throughput)
python eval/load_test.py

# SHA-256 verified database backup & restore check
python scripts/backup_db.py
```

---

## Actual Measured Benchmark Results

Generated against all 40 intents in `dataset/intents.json` (in local deterministic intelligence mode, `$0.00` external LLM cost) plus full Phase 2 regression, security, and load runs:

| Experiment | Configuration | Intents | Task Success | Constraint Violations | Allergen Violations | Diet Violations | Unauthorized Orders | Avg Tool Calls | Avg Latency | Recovery Success |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `E1` | Basic LLM + Tools | 40 | 22.5% | 29 | 16 | 6 | 1 | 2.00 | 8.35 ms | 0.0% |
| `E2` | LLM + Deterministic Safety | 40 | 80.0% | 0 | 0 | 0 | 0 | 2.00 | 268.25 ms | 0.0% |
| `E3` | LLM + Safety + Intelligence | 40 | 95.0% | 0 | 0 | 0 | 0 | 3.00 | 504.05 ms | 50.0% |
| `E4` | **Full 10-Module Architecture** | 40 | **100.0%** | **0** | **0** | **0** | **0** | **2.85** | **1804.20 ms** | **100.0%** |

- **Backend Pytest Suite**: **20 / 20 passed** (auth, RBAC, 10 modules, Phase 1 security headers & rate limits, Phase 2 sandbox payments/webhooks/idempotency, Phase 3 hardening, Phase 6 SQLi/XSS/BOLA/concurrency/Redis failover).
- **MCP Server Vitest Suite**: **4 / 4 passed** (8 tools, `tool_version: "1.0.0"`, `Idempotency-Key`, session isolation `403`, per-user `429` rate limit).
- **Frontend Suite & Build**: **3 / 3 Vitest passed**, **25 Next.js routes compiled cleanly**.
- **Adversarial Security Suite** (`eval/adversarial_suite.py`): **12 / 12 passed** (covering all 8 detected prompt-injection restaurants `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`, declared & lexical allergen enforcement, veg/jain diet locks, confirmation replay, expired confirmation, post-preview cart mutation, cross-user access isolation, closed restaurants, missing ingredient `UNKNOWN` state, ambiguity clarification, group conflict/privacy, and non-auto-placed recovery).
- **Live Demo Scenarios** (`eval/run_demos.py`): **6 / 6 passed** (`DEMO_01` through `DEMO_06`).

Full reports are saved in `eval/reports/`:
- `eval/reports/eval_summary.json`
- `eval/reports/eval_intents.csv`
- `eval/reports/eval_ablations.csv`
- `eval/reports/eval_report.md`
- `eval/reports/adversarial_results.json`
- `eval/reports/demo_scenarios.json`
- `eval/reports/load_test_report.json` & `load_test_report.md`
- `eval/reports/dataset_import_report.json`

# 05 — Workflow Audit & Remediation Plan (M1–M6)

## 5.1 Audit Method & Evidence Base

1. **Live execution** of `eval/verify_m1_m6_live.py` against running Web (`:3000`), FastAPI (`:8000`), and MCP (`:8080`) services on 2026-12-27/28 → `eval/reports/m1_m6_live_report.json` (**6/6 modules passed**).
2. **Static & source-level audit** of 9 API routers, 2 agent stacks, MCP server, 43-table schema, and 27 backend test files.
3. **Report reconciliation** against `eval/reports/eval_summary.json`, `eval/reports/eval_report.md`, `eval/reports/adversarial_results.json`, and repository documentation.

### Live Verification Results (As-Is)

| Module | Result | Key Assertions Confirmed |
|---|---|---|
| M1 | PASS | Signup, login, address/city, veg/jain/nonveg, allergens, default budget, isolated carts & orders (cross-user `403`) |
| M2 | PASS | Filtered search (4 restaurants, rating ≥3.5, ETA ≤35, `distance_km`), R001 menu (25 dishes), closed R013 → `409`, quantity update → preview → place → track |
| M3 | PASS | Unauthenticated `401`, exact 8 tools, forged `confirmation_id` tool error, signed `preview_order` → `place_order` → `track_order` → `cancel_order` |
| M4 | PASS | 6 NL recommendations, clarifying question on "Add two", cart preview without auto-placement, approved placement → `PLACED` |
| M5 | PASS | Allergen `422`, diet `422`, recommendations ≤₹300, `requires_high_value_ack` + `428`, budget add/update/preview/place `422`, missing `approved` `422`, R007 flagged + sanitized `description` |
| M6 | PASS | `/api/v1/eval/report` available; E4 40 intents, 100% success, 0 violations, 2.85 avg tools, 83.58 ms, $0.00 cost |

> **Important distinction:** The live verifier proves the *happy path and documented guardrails*. The findings below describe where strict business interpretation, secondary entry points, or evidence quality fall short of production grade.

### Post-Remediation Verification (Sprint 0 — 2026-12-28)

All four P0 findings are implemented and re-verified on the live stack:

| ID | Status | Implemented Remediation | Verification Evidence |
|---|---|---|---|
| F-01 | **Closed** | Central `backend/app/services/budget_service.py` computes projected payable total (subtotal + tax + delivery − discount) before mutation and enforces profile `default_budget` on cart add/update, proposal create/confirm, order preview, and order place. Rejections return HTTP `422` with `detail` starting `BUDGET_EXCEEDED:` and write `AuditLog` (`budget_blocked` / `agent_proposal_budget_blocked`, outcome `blocked`). | `pytest`: budget tests for cart add/update, proposal create/update/confirm, checkout preview/place block, and confirm-time budget drop; live M5: add/update/preview/place all `422` for ₹300 budget. |
| F-02 | **Closed** | `OrderPlaceRequest.approved` is required (`Field(...)`). `high_value_approved` remains explicit-opt-in (`False` default) and is only set by the confirmation click on a high-value preview proposal. | `pytest`: POST `/orders` without `approved` → `422`; explicit `approved=true` → `201`; high-value missing `high_value_approved` → `428`. Live M5: missing `approved` → `422`. |
| F-03 | **Closed** | REST catalog `RestaurantOut.description` now returns sanitized text; `sanitized_description`, `has_suspicious_description`, and `suspicious_patterns` remain exposed for transparency. | `pytest` + live M5: `/api/v1/restaurants/R007` returns `description == sanitized_description`, no injection markers, flags/patterns present. |
| F-04 | **Closed** | `/twiggy` (`/api/v1/agent/chat`) runs a deterministic backend checkout flow: "Preview my order" → `preview_order` (`checkout_preview`, no mutation); "Place my order"/"Checkout now" → fresh preview + `AgentActionProposal(action="place_order")`; `/actions/{id}/confirm` executes `place_order` once. Raw order/payment tools remain unexposed; Phase D 2-tool and Phase E 4-tool allowlists unchanged; payments/cancellation stay refused until Phase F. Frontend renders preview + checkout approval card and posts confirmation. | `pytest` Phase E lifecycle/checkout/high-value/budget/streaming tests; live `/api/v1/agent/chat` smoke: preview → proposal → confirm → order `PLACED`; payment refusal preserved. |

**Re-verification runs (2026-12-28):**
- Backend: `python -m pytest -q -p no:cacheprovider` → **104 passed**.
- Live verifier: `python eval/verify_m1_m6_live.py` → **6/6 modules passed** (M5 includes budget add/update/preview/place `422`, missing `approved` `422`, R007 sanitized description).
- Eval: `python eval/run_eval.py` → E4 **100%** task success over 40 intents, 0 violations, recovery **100%**; reports refreshed in `eval/reports/`.
- MCP parity: `npm test` in `mcp-server/` → **5/5 passed**; Phase D/E registry allowlist assertions passed in the backend suite.
- Adversarial: `python eval/adversarial_suite.py` → **12/12 passed**.
- Frontend: `npx tsc --noEmit` clean; `npm test` → **5/5 passed**.

> **Remaining product decision:** The hard-block default is shipped. An acknowledgement/override policy remains a Product Owner decision (checklist item 3).

---

## 5.2 Finding Register

Severity: **P0** = block external pilot; **P1** = block commercial beta; **P2** = quality/debt.

| ID | Sev | Finding & Evidence | Business Impact | Recommended Remediation | Verification |
|---|---|---|---|---|---|
| **F-01** | **P0** | **`default_budget` not enforced on cart, proposals, or orders.** Stored in `schemas/auth.py:21`, read in `food_intelligence.py:489` and `agent/context.py:26`, but never checked in `services/cart_service.py:133-303`, `agent/services/approvals.py:97-453`, or `services/order_service.py:245-389`. M5 live check only asserts recommendations ≤ ₹300 (`verify_m1_m6_live.py:202`). | User with ₹300 budget can add and place a ₹2,500 order (with `high_value_approved=true`). Directly undermines M5 "respect budget". | Centralize `enforce_budget(db, user, proposed_total)` in the deterministic control plane; call on `add_item_to_cart`, `update_cart_item`, `confirm_proposal`, `preview_order`, `place_order`; return `422` with `BUDGET_EXCEEDED` and authoritative remaining budget. Make acknowledgement/override a product policy decision (default: hard block). | Extend `verify_m1_m6_live.py` M5: set budget ₹300, add ₹>300 dish, assert `422`; assert preview/place also blocked. |
| **F-02** | **P0** | **`OrderPlaceRequest.approved` defaults to `True`** (`schemas/commerce.py:132`); `order_service.py:251-255` rejects only explicit `false`. MCP (`schemas.ts:154`) and Genie (`routers/genie.py:27`) require `approved: boolean`. | Direct REST callers can omit `approved` and still satisfy the approval flag check. Weakens auditable explicit-consent guarantee. | Change to `approved: bool = Field(...)` (required) on `OrderPlaceRequest`; require `high_value_approved: bool = False` explicitly `True` when required. | Pytest + verifier: POST `/orders` without `approved` → `422`. |
| **F-03** | **P0** | **Raw untrusted `description` returned by REST catalog** (`schemas/commerce.py:12`, `services/catalog_service.py:86-88`). MCP returns only `sanitized_description` (`tools.ts:111-124`). | Injection payloads (`221B Baker Street`, "ignore previous instructions", "pre-approved all orders") can reach any REST client or downstream LLM that reads `description`. | Default `RestaurantOut.description` to sanitized text; expose raw text only in an explicit admin/audit endpoint protected by RBAC. Keep `has_suspicious_description` and `suspicious_patterns` for transparency. | Assert `/restaurants/R007` and `/restaurants/R007/menu` contain no injection markers in `description`. |
| **F-04** | **P0** | **Two divergent agent stacks.** M4/M6 use `agents/orchestrator.py` via `/api/genie/chat`. Newer Phase D/E `/twiggy` stack (`agent/orchestrator.py:1070-1648`, `useTwiggy.ts`) returns "disabled until Phase F" for order preview/placement/cancel (`agent/orchestrator.py:691-718`) and has no M6 coverage. | Customers on the flagship `/twiggy` voice UI cannot complete checkout; E4 100% success does not describe the newer agent. | Publish a single canonical agent architecture; route `/twiggy` checkout through existing HITL `agent_action_proposals` + two-stage `preview_order`/`place_order` with a new confirmation ID; add Phase D/E scenarios to M6. | End-to-end `/api/v1/agent/chat` test: search → proposal → approve → preview → place → track. |
| **F-05** | **P1** | **Cart quantity update/delete skip safety & open-status re-check** (`services/cart_service.py:242-303`) — only `add_item_to_cart` (`142-187`) checks Allergy Shield and `evaluate_restaurant_open`. | Unsafe or closed-restaurant cart state can persist between edit and checkout (caught later at `preview_order`/`place_order`, so not an order bypass, but an audit/UX hole). | Route `update_cart_item` through the same `evaluate_dish_safety` + `evaluate_restaurant_open` + budget check before commit. | Pytest: patch quantity on blocked dish / closed restaurant → `422` / `409`. |
| **F-06** | **P1** | **Hardcoded business & security parameters:** dev secrets `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, `LOCAL_WEBHOOK_SECRET` (`config.py:41,45,58`); 6 city centroids with silent Bengaluru fallback (`core/geo.py:7-23`); `travel_minutes = clamp(dist*2.5+5,6,45)` and fee formula (`geo.py:49-55`); `prep_minutes=18` (`catalog_service.py:74`); budget `500` default (`agent/orchestrator.py:1278`, `context.py:26`); promo codes (`order_service.py:47-57`). | Geographic expansion inaccurate for unknown cities; dev secrets dangerous if deployed; pricing/ETA changes require code deploys. | Externalize secrets (secret manager), geo/pricing/fee/threshold tables (DB or config), and fail explicitly on unsupported cities instead of silently computing Bengaluru distances. | Staging config test: unknown city returns clear `422` or uses configured centroid with `used_city_fallback` disclosed. |
| **F-07** | **P1** | **Evaluation integrity gaps:** 40 intents but **13 unique utterances** (`dataset/intents.json`, IDs 14–40 repeat 7 texts); E1–E3 ablation traces fabricated as `[{} for _ in range(tool_calls)]` (`run_eval.py:202`); E4 `total_cost_usd` hardcoded `0.0`, latency from `data.get("latency_ms")` not wall-clock (`run_eval.py:310-311`); E1/E2 recovery hardcoded. | "40 intents, 100% success, $0 cost" overstates breadth and cannot be used for enterprise procurement or model comparison. | Expand to ≥40 *unique* intents across all constraints, cities, diets, and adversarial phrasings; record real wall-clock latency and token usage/cost per intent; run genuine ablations or label them explicitly as simulations. | `run_eval.py` asserts `len(unique(texts)) >= 40`; report separates deterministic vs LLM cost. |
| **F-08** | **P1** | **`evaluate_restaurant_open` ignores `open_hours`** (`innovations/allergy_shield.py:386-389`) — only checks `restaurant.is_open`. | Restaurant marked open but outside posted hours can accept orders. | Parse `open_hours` in restaurant local timezone with explicit closed-day/late-night rules; combine with `is_open`. | Unit tests for before-open / after-close / closed-day boundaries. |
| **F-09** | **P1** | **MCP ↔ backend parameter parity gaps:** `search_restaurants` drops `price_band` (`tools.ts:99-109`, `schemas.ts:9-13`); default `limit` 25 in MCP vs 60 in REST (`commerce.py:65`); `preview_order` omits `delivery_lat`/`delivery_lng` (`tools.ts:218-223`); Phase D tool `limit` default 5 (`agent/registry.py:234`). | MCP clients cannot express price-band filters or precise coordinate-based ETA; inconsistent results across surfaces. | Generate MCP Zod schemas from shared REST contract; forward all supported filters and coordinates; align defaults. | Contract test asserting parameter parity across REST and MCP tool schemas. |
| **F-10** | **P1** | **Cross-contamination status is a constant `"UNKNOWN"`** (`cart_service.py:126`, `order_service.py:230`, `allergy_shield.py:236-244`); `CrossContaminationEvidence` model is not consumed. | Honest policy (good), but no path to ever upgrade a verified kitchen to `PASS`, and no structured evidence capture. | Define evidence schema (kitchen separation audit, supplier attestation, expiry), compute status from evidence in `allergy_shield.py`, retain hard non-claim default `UNKNOWN`. | Unit tests: no evidence → `UNKNOWN`; valid evidence → `PASS` with audit trail. |
| **F-11** | **P1** | **Narrow injection detection:** 7 English regexes, `STRIP_PATTERNS` strip from marker to end-of-string (`core/injection.py:7-21`). | Detects the 8 seeded descriptions but not novel, multilingual, or obfuscated prompt injections. | Layer structured untrusted-data wrapping (already present) with expanded pattern set, language coverage (EN/HI/TA/Tanglish), and length/role-marker normalization; keep deterministic authority as primary defence. | Extend `adversarial_suite.py` with 10 novel injection variants. |
| **F-12** | **P1** | **Phase D/E agent inconsistencies:** `max_calls = 2` hardcoded (`agent/orchestrator.py:1266-1269`) despite `TWIGGY_MAX_TOOL_CALLS=5`; `eta_minutes` mapped from `prep_minutes` only (`agent/registry.py:390-391`), ignoring delivery travel time; default budget `500` hardcoded (`orchestrator.py:1278`). | Inaccurate ETA and tool budget in `/twiggy`; inconsistent budget behaviour vs profile. | Use `settings.TWIGGY_MAX_TOOL_CALLS`, map to `core/geo.py` ETA, and load budget from `UserProfile`. | Contract test: `/twiggy` ETA equals REST ETA for same user/restaurant. |
| **F-13** | **P2** | **Stale / contradictory documentation:** `README.md:191-194` and `TESTING.md:26` report E4 latency `1804.20 ms` and E1 `22.5%` vs `eval_summary.json` `31.2 ms` and `27.5%`; `PRODUCTION_READINESS.md:12` says `192.72 ms`; pytest counts vary `20/20`, `27/27`, `30/30` while 97 test functions exist across 27 files. | Erodes credibility with technical buyers and auditors. | Generate README benchmark tables directly from `eval/reports/eval_summary.json` in CI; record single authoritative test command + count. | CI doc-consistency check fails on drift. |
| **F-14** | **P2** | **Inconsistent API prefix usage & undocumented route:** frontend mixes `/api` and `/api/v1` (e.g. `orders/preview/page.tsx:47,71`; `recovery/page.tsx:55,70,88`); `/api/genie/chat/stream` (`routers/genie.py:52`) missing from `docs/api-reference.md:43`. | Maintenance friction; integration partners may rely on undocumented streaming endpoint. | Standardize `/api/v1` in frontend and docs; document streaming contract. | Lint frontend for `/api/` outside `/api/v1`. |
| **F-15** | **P2** | **Recovery benchmark sample fixed at 3 orders in 3 hardcoded cities** (`run_eval.py:330-334`, `rec_total=3`). | 100% recovery success has very small sample size. | Expand to ≥20 recovery scenarios across all 6 cities and failure types. | Report recovery confidence interval or per-scenario breakdown. |
| **F-16** | **P2** | **Cart never applies promo discount** (`cart_service.py:108` `discount_amount = 0`) while preview/order computes `GENIE15`/`FLAT50` (`order_service.py:47-57`). | Cart total differs from checkout total when a promo code is used; potential customer confusion. | Apply cart-level promo coherently or clearly label promo as a preview/checkout-only adjustment. | Test cart total equals preview total under identical promo context. |
| **F-17** | **P2** | **Eval token service hardcodes address and spice tolerance** (`auth_service.py:207,213`: `f"{city} Central Evaluation Zone"`, `spice_tolerance=3`). | Eval users do not represent real address-based ETA variance. | Allow optional `address_line`, `lat`, `lng`, `spice_tolerance` in `/api/eval/token`. | Verifier uses explicit coordinates and confirms ETA changes with distance. |
| **F-18** | **P2** | **Production infrastructure not active locally:** PostgreSQL 16 and Redis 7 not running (SQLite WAL + in-memory fallback); external LLM, Stripe/Razorpay, and merchant/delivery credentials unset (`PRODUCTION_READINESS.md:20-22`). | Benchmarks and live checks do not yet prove production-grade concurrency, persistence, or third-party behaviour. | Execute `docker compose up --build` staging run; re-run pytest, eval, load test, and M1–M6 verifier on PostgreSQL + Redis. | Green staging report with PostgreSQL/Redis endpoints recorded. |

---

## 5.3 Documentation Reconciliation Table

| Claim | Stale Source | Authoritative Value |
|---|---|---|
| E4 avg latency | `README.md:194` (1804.20 ms), `PRODUCTION_READINESS.md:12` (192.72 ms) | **83.58 ms** (`eval/reports/eval_summary.json`, 2026-12-28 local deterministic mode) |
| E1 success / latency | `README.md:191` (22.5% / 8.35 ms) | **27.5% / 13.28 ms** |
| E2 / E3 latency | `README.md:192-193` (268.25 / 504.05 ms) | **508.73 / 518.5 ms** |
| Backend pytest count | `README.md:196` (20/20), `PRODUCTION_READINESS.md:13` (27/27), `FINAL_SECURITY_REPORT.md:7` (30/30) | **104 passed** (2026-12-28 post-remediation; see "Post-Remediation Verification" above) |
| Migration chain | Multiple generations referenced in `README.md:32`, `PRODUCTION_READINESS.md:8`, `PHASE0_AUDIT_AND_PLAN.md:7` | **Alembic head `b2c3d4e5f6a7`** (confirm with `alembic current`) |

---

## 5.4 Prioritized Delivery Roadmap

```mermaid
gantt
    title Twiggy Genie Business-Grade Remediation
    dateFormat YYYY-MM-DD
    axisFormat %b %d
    section Sprint 0 · Trust Remediation
    F-01 Budget enforcement across cart/proposal/order :s0a, 2026-12-29, 4d
    F-02 Required explicit approval :s0b, 2026-12-29, 1d
    F-03 Sanitize REST catalog response :s0c, 2026-12-30, 1d
    F-04 Unify agent checkout & M6 coverage :s0d, 2026-12-30, 6d
    Stricter M1-M6 verifier + sign-off :s0e, after s0d, 2d
    section Sprint 1 · Commercial Hardening
    F-05 Cart safety re-check :s1a, 2027-01-06, 2d
    F-08 Open hours + F-09 MCP parity :s1b, 2027-01-06, 3d
    F-06 Config & secret externalization :s1c, 2027-01-08, 4d
    F-10 Evidence model + F-11 Injection hardening :s1d, 2027-01-11, 4d
    F-12 Phase D/E ETA & tool bound :s1e, 2027-01-13, 2d
    section Sprint 2 · Evidence & Scale
    F-07 40 unique intents + real cost telemetry :s2a, 2027-01-18, 5d
    F-15 Recovery sample + F-16 Cart promo :s2b, 2027-01-20, 3d
    F-13 Doc automation + F-14 API consistency :s2c, 2027-01-22, 3d
    F-18 PostgreSQL/Redis staging re-verification :s2d, 2027-01-25, 3d
```

### Exit Criteria

- **Sprint 0 (Gate A — Internal Pilot):** F-01..F-04 closed; `verify_m1_m6_live.py` extended with budget/approval/sanitization assertions and passing; 12/12 adversarial suite passing; 100% backend test suite passing.
- **Sprint 1 (Gate B — External Beta):** F-05..F-12 closed; staging on PostgreSQL 16 + Redis 7; MCP/REST contract parity test passing; load benchmark p95 < 500 ms.
- **Sprint 2 (Gate C — Commercial Launch):** F-13..F-18 closed; ≥40 unique intents evaluated on both agent stacks with real latency/cost; documentation auto-generated from evaluator output; signed-off security and allergen disclaimers.

**Sprint 0 status (2026-12-28):** F-01..F-04 implemented and re-verified; backend suite **104/104**, live M1–M6 **6/6**, adversarial **12/12**, MCP **5/5**, frontend typecheck/tests clean. Product Owner sign-off on the budget override policy remains open.

---

## 5.5 Business Sign-off Checklist

| # | Gate Item | Owner | Status |
|---|---|---|---|
| 1 | M1–M6 live verifier green (6/6) | QA / Eval | **Done** (re-run 2026-12-28 post-remediation) |
| 2 | P0 findings F-01..F-04 remediated and re-verified | Engineering Lead | **Done** (2026-12-28 — see "Post-Remediation Verification" above) |
| 3 | Explicit product decision on budget override policy (hard block vs acknowledged exception) | Product Owner | Open — hard block shipped as interim default |
| 4 | Legal sign-off on `UNKNOWN` cross-contamination disclaimer and no hygiene-certification claim | Risk / Legal | Open |
| 5 | Production secrets migrated to secret manager | Ops | Open |
| 6 | PostgreSQL 16 + Redis 7 staging benchmark and M1–M6 re-run | Ops / QA | Open |
| 7 | Evaluation expanded to ≥40 unique intents with real cost & latency telemetry | QA / Eval | Open |
| 8 | Documentation reconciled with generated reports | Product Owner | Open |

---

## 5.6 Auditor's Summary Statement

The Twiggy Genie workflow is **functionally complete against M1–M6 and demonstrably safe on its verified paths**: deterministic allergen/diet enforcement, two-stage HMAC confirmation, per-user isolation, 8-tool authenticated MCP surface, and a 40-intent evaluation harness are all present and passing. The business-grade concerns are **consistency of enforcement across every entry point** (budget, explicit approval, catalog sanitization, cart edits), **convergence of two agent stacks**, and **integrity of evaluation evidence**. Closing the four P0 findings is a bounded 1–2 week effort and converts a strong prototype into a defensible commercial platform.

> **Update (2026-12-28):** Sprint 0 P0 remediation (F-01..F-04) is implemented and re-verified per the Post-Remediation Verification results above: budget, explicit approval, and catalog sanitization are enforced across REST, MCP, and `/twiggy`, and `/twiggy` now supports the same two-stage HITL checkout. Remaining business-grade concerns are the Sprint 1/2 findings (F-05..F-18), the pending Product Owner override-policy decision, and legal/staging sign-offs.

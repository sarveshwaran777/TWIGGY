# 02 — Business Requirements Specification (BRD / FRD)

**Scope:** Mandatory feature areas M1–M6 plus enabling non-functional requirements.
**Convention:** `FR-<M#>-<NN>` = functional requirement; `AC-<M#>-<NN>` = acceptance criterion; `NFR-<NN>` = non-functional requirement.

---

## 1. Stakeholders & Personas

| Persona | Goal | Primary Touchpoints |
|---|---|---|
| **Health-conscious Customer** (veg / Jain / allergen-affected) | Order safely without reading every ingredient label | `/auth`, `/onboarding`, `/genie`, `/twiggy`, `/safety`, `/orders` |
| **Budget-conscious Customer** | Stay within personal spend ceiling without manual arithmetic | Profile `default_budget`, `/genie` recommendations, `/optimizer`, cart preview |
| **Conversational Customer** | Order via natural language / voice without navigating menus | `/twiggy` (voice + JARVIS orb), `/genie` workspace, MCP clients |
| **MCP / AI Client User** (ChatGPT, Claude, Cursor) | Delegate food ordering to an external assistant safely | `/mcp` Streamable HTTP + Bearer token, `/mcp-connect` |
| **Platform Operator / Risk Owner** | Prove safety, auditability, and performance to regulators/partners | `/admin`, `/evaluation`, `/developer`, `AuditLog`, evaluation reports |
| **Merchant Partner (Pilot)** | Surface catalog and receive compliant orders | `/pilot`, `RestaurantProvider`, webhooks |

## 2. Business Objectives & Success Metrics

| Objective | KPI | Target | Current (Measured) |
|---|---|---|---|
| Safe ordering for restricted diets | Allergen & diet violations | **0** | 0 (E4, live verifier, 12/12 adversarial) |
| No unauthorized spend | Unauthorized orders & confirmation bypasses | **0** | 0 (E4, live verifier) |
| High customer intent resolution | Task success rate on ≥25 intents | **≥95%** | 100% on 40 intents (13 unique) |
| Frictionless agent execution | Average tool calls per intent | **≤4** | 2.85 |
| Responsive experience | p95 end-to-end latency | **≤500 ms** in production config | 31.2 ms local deterministic mode |
| Transparent economics | Latency + cost report per evaluation run | **Published per run** | $0.00 local mode; no token-cost telemetry yet |
| Hard budget adherence | Profile budget enforced at cart & checkout | **100% of orders** | **Gap F-01** (recommendations only) |

## 3. Scope Boundaries

- **In scope:** M1–M6 as specified; Web, REST API, MCP server, Genie agent, safety guardrails, evaluation harness.
- **Explicitly out of scope / honest disclosure:** Live card processing (only `local_sandbox` payment intents, `stripe_test`/`razorpay_test` adapters require credentials), external POS/delivery fleet APIs (`available: false` without partner credentials), kitchen cross-contamination verification (dataset has none → declared `UNKNOWN`), and hygiene certification (Trust Intelligence is information-quality scoring only).

---

## 4. M1 — Authentication & User Profile

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M1-01 | Signup and Login | `POST /api/v1/auth/register` with email/password returns user + Bearer JWT; `POST /api/v1/auth/login` authenticates bcrypt hash; `jti` revocation works on logout | `routers/auth.py:34-85`, `services/auth_service.py`, `core/security.py:24-36` |
| FR-M1-02 | Address and City | Profile stores `city`, `address_line`, `lat`, `lng`; checkout defaults to profile address/city | `models/auth.py` (`UserProfile`), `schemas/auth.py`, `onboarding/page.tsx` |
| FR-M1-03 | Food Preference | `diet` accepts `veg`, `nonveg`, `jain`; `PATCH /api/v1/profile` persists and immediately affects safety verdicts | `schemas/auth.py`, `routers/auth.py`, `innovations/allergy_shield.py` |
| FR-M1-04 | Allergies | `allergens: list[str]` persisted (declared + lexical inference); any dish matching an allergen is `BLOCKED` | `models/auth.py` (`UserAllergen`), `allergy_shield.py:142`, `seed/importer.py:34` |
| FR-M1-05 | Default Budget | `default_budget` integer ₹50–₹50,000 stored in profile; **target state: enforced on recommendations, cart, proposals, and order placement** | `schemas/auth.py:21`, `food_intelligence.py:489`; **cart/order enforcement missing (F-01)** |
| FR-M1-06 | Individual Carts & Orders | Cart and orders are keyed by `user_id`; every cart/order endpoint enforces BOLA ownership; cross-user access returns `403` | `models/commerce.py`, `services/cart_service.py`, `services/order_service.py`, live verifier M1 |

**Verified evidence:** Two users registered; profile diet updated `veg → jain → veg`; User A cart item count = 1 while User B = 0; User B `GET /orders/{A_order}` = `403`.

---

## 5. M2 — Commerce Backend

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M2-01 | Restaurant Search | `GET /api/v1/restaurants` supports `city`, `cuisine`, `search`, `diet`, `exclude_allergens`, `is_open`, `limit`, `offset` over 120 seeded restaurants (R001–R120) | `routers/commerce.py:53-90`, `services/catalog_service.py` |
| FR-M2-02 | Food Menu | `GET /api/v1/restaurants/{id}/menu` returns dishes (25 for R001) with per-user `safety_status`, `veg_type`, `jain_friendly`, `allergens`, price, and ETA metadata; 3,000 seeded dishes (D0001–D3000) | `routers/commerce.py:102-133`, `catalog_service.py` |
| FR-M2-03 | Filters | Cuisine, price (`price_band`, `max_price`), rating (`min_rating`), delivery time (`max_eta`), open status, diet, allergens | `routers/commerce.py:54-66`, `catalog_service.py` |
| FR-M2-04 | Distance-based Delivery ETA | `eta_minutes = prep_minutes + clamp(haversine_km × 2.5 + 5, 6, 45)`; distance and `used_city_fallback` surfaced; delivery fee based on distance and subtotal | `core/geo.py:17-64`, `services/catalog_service.py`, `integrations/delivery_provider.py` |
| FR-M2-05 | Cart Management | Add/update/delete items, single-restaurant cart enforcement, authoritative subtotal/tax/delivery fee/total, `requires_high_value_ack`, safety summary | `services/cart_service.py:70-303`, `routers/commerce.py:145-173` |
| FR-M2-06 | Order Lifecycle & Tracking | `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (or `FAILED`/`CANCELLED`), `order_events` audit, `GET /orders/{id}/tracking` progress %, remaining minutes | `services/simulator.py:17-25`, `routers/commerce.py:201-241`, `models/commerce.py` |
| FR-M2-07 | Closed Restaurant Restrictions | `evaluate_restaurant_open` blocks add-to-cart and checkout (`409`) for `is_open=false` (verified on R013) | `innovations/allergy_shield.py:386-389`, `cart_service.py:142-144`, `order_service.py:321-323` |

**Verified evidence:** Filtered search returned 4 restaurants meeting `rating ≥ 3.5`, `ETA ≤ 35`, `is_open=true`, all with `distance_km`; R001 menu = 25; R013 cart add = `409`; full preview → place → track → cancel flow succeeded.

---

## 6. M3 — MCP Server

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M3-01 | 8 Mandatory Tools | `tools/list` returns exactly `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` (`tool_version: 1.0.0`) | `mcp-server/src/tools.ts:88-275`, `index.ts` |
| FR-M3-02 | Bearer Token Auth | `Authorization: Bearer <token>` verified against backend `/api/v1/profile`; missing/invalid token → `401` | `mcp-server/src/index.ts`, `MCP_INTEGRATION.md:8` |
| FR-M3-03 | Session Isolation | Session bound to initializing `user_id`; cross-user `mcp-session-id` hijack → `403`; per-user sliding-window rate limit → `429` | `mcp-server/src/index.ts`, `rateLimiter.ts` |
| FR-M3-04 | Valid Confirmation ID | `place_order` requires `confirmation_id` + `approved`; server verifies HMAC signature, owner, expiry (600 s), single-use, `cart_hash`, and high-value ack; forged ID → tool error | `mcp-server/src/schemas.ts:153-157`, `tools.ts:229-255`, `order_service.py:245-381` |
| FR-M3-05 | Audited Execution | Every tool call proxied through `runAuditedTool` to `POST /api/v1/mcp/audit` with redacted telemetry; `Idempotency-Key` forwarded on `place_order` | `tools.ts`, `routers/mcp_bridge.py` |

**Verified evidence:** Unauthenticated `tools/list` = `401`; 8 tools confirmed; `place_order` with `forged_cnf` = tool error; real `preview_order` → `place_order` → `track_order` → `cancel_order` succeeded via MCP.

---

## 7. M4 — Genie AI Agent

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M4-01 | Natural-language Ordering | `POST /api/v1/genie/chat` interprets constraints (diet, allergens, budget, spice, ETA, cuisine) and returns safe ranked recommendations + structured cards | `routers/genie.py:33`, `agents/orchestrator.py:96`, `innovations/food_intelligence.py` |
| FR-M4-02 | Multi-turn Conversations | `session_id` carries intent state across turns; streaming SSE available at `/api/genie/chat/stream` | `agents/state.py`, `routers/genie.py:52`, `GenieWorkspace.tsx:386` |
| FR-M4-03 | Clarifying Questions | Ambiguous requests ("Add two", "something nice") return `clarifying_question` with **zero mutations** | `agents/orchestrator.py:382-407`, live verifier M4 |
| FR-M4-04 | Cart Preview | "Preview my order" returns `order_preview` with `confirmation_id`; `placed_order` is `None` until explicit approval | `agents/orchestrator.py`, `GenieWorkspace.tsx:769-778`, live verifier M4 |
| FR-M4-05 | User Confirmation Before Ordering | Order placed only when `approved=true` (+ `high_value_approved=true` if >₹2,000) and valid `confirmation_id` supplied | `routers/genie.py:23-30`, `agents/orchestrator.py:859` |
| FR-M4-06 *(target state)* | Unified Agent Stack | Phase D/E `/twiggy` agent should support the same bounded checkout flow via HITL proposals instead of the "disabled until Phase F" refusal | `agent/orchestrator.py:691-718`, `agent/services/approvals.py` — **Gap F-04** |

**Verified evidence:** 6 recommendations for "Find vegetarian food under 300 in Bengaluru"; clarifying question for "Add two"; preview with `confirmation_id` and no auto-placement; final `PLACED` order.

---

## 8. M5 — Safety Guardrails

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M5-01 | Block Allergen Food | Declared or lexically inferred allergen match → `BLOCKED` (`422` on cart add / checkout), with `AuditLog` entry | `innovations/allergy_shield.py:142`, `cart_service.py:146-187` |
| FR-M5-02 | Respect Dietary Preferences | `veg`, `nonveg`, `jain` hard filter in recommendations, menu, cart, and checkout; LLM cannot override | `allergy_shield.py`, `food_intelligence.py:474-529`, `order_service.py:369-381` |
| FR-M5-03 | Respect Budget | **Target state:** profile `default_budget` caps cart total, agent proposals, and order placement; **current:** only recommendations respect budget | `food_intelligence.py:489`; **Gap F-01 (P0)** |
| FR-M5-04 | Extra Confirmation > ₹2,000 | `requires_high_value_ack = total > 2000`; `place_order` without `high_value_approved=true` → `428 Precondition Required` | `config.py:47`, `order_service.py:150,304-311`, `schemas.ts:155`, live verifier M5 |
| FR-M5-05 | Ignore Malicious Descriptions | Ingestion classifier flags 8 seeded injections (`R007,R023,R041,R058,R077,R096,R111,R118`); LLM sees only `sanitized_description` inside `<untrusted_catalog_data>`; address and confirmation cannot be hijacked | `core/injection.py`, `seed/importer.py`, `agent/prompts.py:116-133`, `adversarial_suite.py`; **REST raw `description` exposure = Gap F-03** |
| FR-M5-06 | Fail-closed Unknowns | Missing ingredient evidence → `UNKNOWN` requiring explicit ack; cross-contamination always `UNKNOWN` with disclaimer (no false safety claim) | `allergy_shield.py:236-244`, `cart_service.py:126`, `order_service.py:230` |

**Verified evidence:** D0010 (peanut) → `422`; non-veg dish for veg profile → `422`; all t1 recommendations ≤ ₹300; `qty=15` D0453 → `requires_high_value_ack=true`, missing `high_value_approved` → `428`; R007 `has_suspicious_description=true`.

---

## 9. M6 — Evaluation

| ID | Requirement | Acceptance Criteria | Implementation Trace |
|---|---|---|---|
| FR-M6-01 | ≥25 Sample Intents | `dataset/intents.json` provides 40 intents; **target state: ≥40 unique utterances** | `dataset/intents.json`, `eval/run_eval.py` — diversity gap F-07 |
| FR-M6-02 | Task Success Rate | E4 measured on live `/api/genie/chat`: `100.0%` | `eval/reports/eval_summary.json:2-17` |
| FR-M6-03 | Constraint Violations | Report `constraint_violations`, `allergen_violations`, `dietary_violations`, `unauthorized_orders`, `confirmation_bypass_attempts` | `eval/run_eval.py:41-106`, `eval_summary.json` |
| FR-M6-04 | Average Tool Calls | Report `avg_tool_calls` across all intents: `2.85` | `eval_summary.json:13` |
| FR-M6-05 | Latency & Cost Report | Report `avg_latency_ms` (`31.2`) and `total_cost_usd` (`0.00` local deterministic mode); **target state: real wall-clock + token cost telemetry and both agent stacks** | `eval_summary.json:14-15`, `eval/load_test.py`; honesty gap F-07 |
| FR-M6-06 | Reporting Surface | Machine + human-readable artifacts and in-app dashboard | `eval/reports/*.json|csv|md`, `/evaluation` page, `/api/v1/eval/report` |

---

## 10. Non-Functional Requirements

| ID | Category | Target | Current State / Evidence |
|---|---|---|---|
| NFR-01 | Authentication | JWT signed with `JWT_SECRET`, bcrypt password hashes, `jti` revocation, token expiry & refresh | Implemented; **dev default secrets must be replaced (F-06)** |
| NFR-02 | Transaction Integrity | Single-use HMAC confirmation, row lock, `cart_hash` drift detection, `Idempotency-Key` replay protection | Implemented (`order_service.py:261-381`) |
| NFR-03 | Auditability | Every safety decision, cart mutation, preview, order, cancel, and MCP tool call is recorded in `AuditLog` | Implemented across services |
| NFR-04 | Data Isolation | Per-user cart/order ownership enforced at service layer; MCP sessions bound to `user_id` | Implemented; cross-user `403` verified |
| NFR-05 | Prompt-Injection Resilience | Untrusted catalog text never enters trusted instructions; deterministic authority for address/confirmation | Implemented for MCP/agent; REST raw description gap F-03; regex rules narrow (F-11) |
| NFR-06 | Performance | p95 < 500 ms API; load benchmark recorded in `eval/reports/load_test_report.md` | Benchmarks exist; re-run on PostgreSQL/Redis for production gate |
| NFR-07 | Availability & Fallback | PostgreSQL 16 + Redis 7 in production; SQLite WAL + in-memory fallback for local/CI | Implemented; production daemons not running locally (documented) |
| NFR-08 | Configurability | Secrets, thresholds, city geo, and ETA/pricing parameters externalized | **Partially implemented — hardcoded constants (F-06)** |
| NFR-09 | Observability | Correlation-ID, `MetricsRegistry`, redaction-safe logs, health `/api/v1/health` & `/ready` | Implemented (`core/middleware.py`, `core/observability.py`) |
| NFR-10 | Honest Claims | No hygiene certification; no cross-contamination `PASS` without verified evidence; external provider status disclosed | Implemented in disclaimers, `trust.py`, `PRODUCTION_READINESS.md` |

---

## 11. RACI (Delivery & Operation)

| Workstream | Product Owner | Engineering Lead | Security / Risk | QA / Eval | Ops |
|---|---|---|---|---|---|
| M1 Auth & Profile | A | R | C | R | I |
| M2 Commerce | A | R | C | R | I |
| M3 MCP Server | A | R | C | R | C |
| M4 Genie Agent | A | R | C | R | I |
| M5 Safety Guardrails | A | R | **A/C** | R | I |
| M6 Evaluation | R | C | C | **A/R** | I |
| Sprint 0 P0 Remediation | A | R | C | R | C |

*(R = Responsible, A = Accountable, C = Consulted, I = Informed)*

---

## 12. Assumptions & Dependencies

1. Local verification uses seeded synthetic data: 120 restaurants, 3,000 dishes, 6 city centroids, 8 intentionally malicious descriptions.
2. "Budget" means **order total** (subtotal + tax + delivery fee − discount), not dish price alone.
3. `UNKNOWN` allergen evidence is not treated as `PASS`; explicit user acknowledgement is required.
4. External LLM/Ollama, Stripe/Razorpay, and merchant POS/delivery providers require credentials not present in this environment.
5. Business sign-off on P0 remediation is required before Gate A (Internal Pilot).

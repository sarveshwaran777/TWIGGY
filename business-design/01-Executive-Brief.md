# 01 — Executive Brief: Twiggy Genie

## 1. Business Proposition

Twiggy Genie is a **safety-first, AI-native food commerce platform**. Unlike conventional food ordering apps where a customer navigates menus manually, Twiggy lets a customer express intent in natural language ("spicy veg lunch under ₹300, no peanuts, within 30 minutes") and completes discovery, safety screening, cart assembly, and checkout through an orchestrated agent layer — while **deterministic business and safety rules remain authoritative over the language model**.

The commercial wedge is *trust*: dietary restrictions, allergens, budget discipline, transparent delivery ETAs, and explicit human confirmation before money moves. These are not UX niceties; they are the product's core differentiator and liability control.

## 2. Mandatory Feature Compliance Scorecard (Live Verified)

| Area | Mandatory Requirement | Status | Live Evidence |
|---|---|---|---|
| **M1** | Auth & User Profile: signup/login, address & city, Veg/Non-Veg/Jain, allergies, default budget, individual carts/orders | **PASS** | Two isolated users registered; diet switched `veg → jain → veg`; User A cart = 1 item while User B = 0; User B receives `403` on User A order |
| **M2** | Commerce Backend: restaurant search, menu, cuisine/price/rating/delivery-time filters, distance-based ETA, cart, order lifecycle/tracking, closed-restaurant restrictions | **PASS** | Filter `min_rating≥3.5, max_eta≤35, is_open=true` returned 4 valid restaurants with `distance_km`; R001 menu = 25 dishes; closed R013 dish add = `409`; preview → place → track → cancel completed |
| **M3** | MCP Server: 8 named tools, Bearer token, valid confirmation ID required | **PASS** | Unauthenticated `tools/list` = `401`; exactly 8 tools registered; forged `confirmation_id` → tool error; signed `confirmation_id` → order placed, tracked, cancelled |
| **M4** | Genie AI Agent: NL ordering, multi-turn, clarifying questions, cart preview, confirmation | **PASS** | NL recommendation returned 6 safe dishes; ambiguous "Add two" produced a clarifying question; "Preview my order" returned `confirmation_id` with no auto-placement; "Place my order" + `approved=true` placed `PLACED` order |
| **M5** | Safety Guardrails: allergen block, diet, budget, extra confirmation >₹2,000, ignore malicious descriptions | **PASS (with caveats)** | Allergen/diet violation → `422`; recommendations ≤ ₹300; ₹15× D0453 triggered `requires_high_value_ack` and `428` without `high_value_approved`; R007 flagged `has_suspicious_description=true`. **Profile budget enforcement on cart/order is a documented P0 gap (F-01).** |
| **M6** | Evaluation: ≥25 sample intents, success rate, constraint violations, avg tool calls, latency & cost report | **PASS (with caveats)** | 40 intents evaluated; E4 100% success, 0 constraint/allergen/dietary/unauthorized/bypass violations, 2.85 avg tool calls, 31.2 ms avg latency, $0.00 external LLM cost. **Only 13 unique utterances; E1–E3 simulated; cost hardcoded (F-07).** |

**Overall:** 6/6 mandatory areas functionally verified; **4 P0 gaps** require remediation before external commercial exposure.

## 3. Measured Business KPIs (E4 Full Architecture)

| KPI | Measured Result | Business Interpretation |
|---|---|---|
| Task Success Rate | **100.0%** (40/40) | Every evaluated intent reached a safe, correct outcome |
| Constraint Violations | **0** | Zero allergen, dietary, budget (in recommendations), unauthorized-order, or confirmation-bypass breaches |
| Allergen / Dietary Violations | **0 / 0** | Deterministic Allergy Shield prevented all unsafe items |
| Unauthorized Orders / Bypass | **0 / 0** | Two-stage HMAC confirmation held under adversarial tests |
| Avg Tool Calls | **2.85** | Low orchestration overhead per intent |
| Avg Latency | **31.2 ms** (local deterministic mode) | Sub-50 ms decisioning; real LLM/Ollama latency requires separate benchmark |
| External LLM Cost | **$0.00** (local deterministic mode) | Zero inference spend in current configuration; cloud-provider cost model not yet measured |
| Recovery Success | **100.0%** (3/3 simulated failures) | Controlled recovery re-validates and demands a new confirmation |
| Adversarial Security Suite | **12 / 12 passed** | Covers 8 injected restaurant descriptions and confirmation replay |
| Live M1–M6 Verifier | **6 / 6 passed** | End-to-end HTTP + MCP Streamable HTTP validation |

**Ablation evidence (why the architecture matters):** Basic LLM + Tools `27.5%` success / `26` violations → adding deterministic safety `80.0%` / `0` violations → adding intelligence `95.0%` → full 10-module architecture `100.0%`. Safety enforcement, not model capability, is the primary driver of business-safe outcomes.

## 4. Top Business Risks (Detail in Document 05)

| ID | Risk | Severity | Business Impact |
|---|---|---|---|
| F-01 | Profile budget not enforced on cart/proposals/orders | **P0** | Over-budget orders and customer trust/revenue disputes; M5 "respect budget" only partially true |
| F-02 | `OrderPlaceRequest.approved` defaults to `True` | **P0** | Weakens auditable explicit consent for REST checkout clients |
| F-03 | Raw malicious `description` returned by REST catalog | **P0** | Prompt-injection text can reach downstream clients/LLMs that read `description` |
| F-04 | Dual agent stacks with divergent checkout capability & eval coverage | **P0** | `/twiggy` users cannot complete checkout; M6 headline metrics do not represent the newer stack |
| F-05 | Cart quantity update/delete skips safety & open-status re-check | **P1** | Unsafe cart state between edit and preview; caught at checkout but poor UX/audit hygiene |
| F-06 | Hardcoded secrets, city centroids, ETA and pricing constants | **P1** | Limited geographic expansion and production security posture |
| F-07 | 40 intents / 13 unique utterances; simulated ablations & cost | **P1** | Evaluation claims are inflated in breadth; not defensible for enterprise procurement |

## 5. Target-State Roadmap (Business View)

| Phase | Duration | Investment Focus | Exit Gate |
|---|---|---|---|
| **Sprint 0 — Trust Remediation** | 1–2 weeks | Close P0 gaps F-01..F-04; enforce `approved` required; sanitize REST catalog; unify agent checkout narrative; expand verifier assertions | Live verifier + adversarial suite + 48/48 pytest green with stricter assertions |
| **Sprint 1 — Commercial Hardening** | 2–3 weeks | Close P1 gaps F-05..F-12: cart mutation safety re-check, MCP schema parity, `open_hours` parsing, configurable geo/pricing/secrets, cross-contamination evidence model | Staging deployment on PostgreSQL + Redis; load benchmark p95 < 500 ms |
| **Sprint 2 — Evidence & Scale** | 2–3 weeks | ≥40 *unique* intents, real LLM/Ollama latency & token cost telemetry, evaluate both agent stacks, reconcile documentation | Board-ready KPI dashboard with reproducible cost/latency reports |

## 6. Decision Gates

- **Gate A (Internal Pilot):** May proceed after Sprint 0 with synthetic dataset and eval tokens only.
- **Gate B (External Beta):** Requires Sprint 0 + Sprint 1, production secrets in a secret manager, and PostgreSQL/Redis backing.
- **Gate C (Commercial Launch):** Requires Gate B + Sprint 2 cost/latency evidence, real merchant/delivery provider integrations, and legal sign-off on allergen/cross-contamination disclaimers.

## 7. Executive Recommendation

**Approve Sprint 0 immediately.** The platform's architectural foundation — deterministic safety shield, two-stage signed confirmation, isolated user carts, audited MCP fabric, and 40-intent evaluation harness — is genuinely strong and already satisfies the functional letter of M1–M6. The remaining work is tightening *enforcement consistency* and *evidence integrity* so that the business claims match the code under every entry point (Web, REST, MCP, and both agent stacks).

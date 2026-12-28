# 03 — Workflow & Architecture Design (Target State)

This document specifies the **business workflow and control architecture** for Twiggy Genie. Each diagram is followed by the business rules and control objectives that govern the flow. "As-is" deviations are cross-referenced to [05-Workflow-Audit-and-Remediation-Plan.md](05-Workflow-Audit-and-Remediation-Plan.md).

---

## 3.1 System Context & Layered Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Surfaces"]
        Web["Next.js Web App · 25 Routes<br/>/auth /onboarding /genie /twiggy /restaurants /orders /evaluation"]
        ExtMCP["External MCP Clients<br/>ChatGPT · Claude · Cursor · MCP Inspector"]
    end

    subgraph Edge["Edge & Transport"]
        Proxy["Nginx TLS Reverse Proxy<br/>Correlation-ID · Security Headers · Rate Limits"]
        MCP["MCP Server :8080/mcp<br/>Streamable HTTP · Bearer Auth · Session Binding · Audit"]
    end

    subgraph API["Commerce & Agent API · FastAPI :8000"]
        Auth["M1 · Auth & Profile<br/>bcrypt · JWT jti · Dietary Profile"]
        Commerce["M2 · Commerce Services<br/>Catalog · Cart · Geo ETA · Orders · Simulator"]
        Genie["M4 · Genie Stack<br/>Legacy /api/genie · Phase D/E /api/v1/agent"]
        Eval["M6 · Evaluation & Reports<br/>40 Intents · Ablations · Adversarial"]
    end

    subgraph Controls["Deterministic Control Plane · M5"]
        Shield["Allergy & Diet Shield<br/>PASS / BLOCKED / UNKNOWN"]
        Inject["Prompt-Injection Sanitizer<br/>Untrusted Catalog Boundary"]
        Tx["Two-Stage HMAC Confirmation<br/>cart_hash · TTL · Row Lock · Idempotency"]
    end

    subgraph Data["Persistence & Async"]
        DB["PostgreSQL 16 / SQLite WAL<br/>43 Tables · AuditLog"]
        Cache["Redis 7 / In-Memory Fallback"]
        Worker["Order Lifecycle Simulator"]
    end

    Web --> Proxy --> Auth & Commerce & Genie & Eval
    ExtMCP -->|"Bearer + Streamable HTTP"| MCP
    MCP -->|"Per-User Authenticated Proxy"| Auth & Commerce
    Genie --> Shield & Inject & Tx
    Commerce --> Shield & Tx
    Auth & Commerce & Genie & Eval --> DB & Cache
    Worker --> DB & Cache
```

**Control objectives:** No LLM or external MCP client can bypass the deterministic control plane. Every mutation (cart add/update, preview, place, cancel) passes ownership, open-status, safety, and (target state) budget checks.

---

## 3.2 End-to-End Value Stream (M1 → M6)

```mermaid
flowchart LR
    M1["M1 · Identity & Profile<br/>Signup · Address · Diet · Allergens · Budget"] --> M2["M2 · Discovery & Cart<br/>Search · Filters · Distance ETA · Closed Checks"]
    M2 --> M4["M4 · Conversational Genie<br/>NL Intent · Clarify · Recommend · Preview"]
    M4 --> M5["M5 · Safety Gateway<br/>Allergen · Diet · Budget · High-Value · Injection"]
    M5 --> M3["M3 · MCP & Checkout<br/>8 Tools · Bearer · HMAC Confirmation ID"]
    M3 --> F["Fulfilment<br/>PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED"]
    F --> M6["M6 · Evaluation<br/>≥25 Intents · KPIs · Latency & Cost Report"]
    M6 -.->|"Continuous Improvement"| M4
```

**Business rule:** The safety gateway is a *hard gate*, not a scoring signal. A `BLOCKED` verdict cannot be overridden by model confidence, prompt instructions, or restaurant descriptions.

---

## 3.3 M1 — Authentication & Profile Setup Workflow

```mermaid
sequenceDiagram
    actor C as Customer
    participant W as Web /auth · /onboarding
    participant A as Auth API
    participant D as DB · users + user_profiles + user_allergens
    C->>W: Register email, password, city, address
    W->>A: POST /api/v1/auth/register
    A->>D: Create User + UserProfile + UserAllergen rows
    A-->>W: JWT Bearer token (jti recorded in auth_tokens)
    C->>W: Set diet (veg / nonveg / jain), allergens, default_budget
    W->>A: PATCH /api/v1/profile
    A->>D: Update profile constraints
    A-->>W: Updated profile
    Note over A,D: Profile constraints are read by Allergy Shield,<br/>Food Intelligence, Cart and Order services
    C->>W: Browse / place order
    W->>A: Any authenticated request with Bearer token
    A->>D: Resolve user + check auth_tokens.is_revoked
    alt Valid token
        A-->>W: Scoped to user_id only
    else Revoked or invalid
        A-->>W: 401 Unauthorized
    end
```

**Control objective:** Every cart, order, and confirmation is strictly keyed by `user_id` (BOLA defence). Cross-user access returns `403`; verified in live M1 and M2 checks.

---

## 3.4 M2 — Discovery, Filtering & Distance-Based ETA

```mermaid
flowchart TB
    Q["Customer / Agent Query<br/>city · cuisine · price · rating · ETA · diet"] --> F["Catalog Service<br/>search_restaurants · get_restaurant_menu"]
    F --> G["Deterministic Filters<br/>is_open · cuisine · price_band / max_price<br/>min_rating · max_eta · diet · allergens"]
    G --> O["Restaurant Open Gate<br/>evaluate_restaurant_open"]
    O -->|"Closed · is_open=false"| X["Reject · 409<br/>No cart addition permitted"]
    O -->|"Open"| E["Geo ETA Engine<br/>haversine_km(user, restaurant)"]
    E --> T["travel_minutes = clamp(dist × 2.5 + 5, 6, 45)<br/>eta_minutes = prep_minutes + travel_minutes"]
    T --> S["Shield Verdict per Dish<br/>PASS / BLOCKED / UNKNOWN"]
    S --> R["Ranked Safe Results<br/>Preference 0.30 · Price 0.25 · ETA 0.20<br/>Quality 0.15 · Memory 0.10"]
```

**Business rules:**
- ETA is **distance-derived**, never a static restaurant field: `core/geo.py:37-64`. City centroid fallback is disclosed via `used_city_fallback`.
- Delivery fee is `0` for subtotal ≥ ₹499, else `20 + min(25, round(dist_km × 1.5))`.
- Closed restaurants are rejected at **both** cart-add (`cart_service.py:142`) and checkout (`order_service.py:321`).
- **Target-state gap:** `evaluate_restaurant_open` should also parse `open_hours` against local time (F-08).

---

## 3.5 M2/M3 — Two-Stage Signed Checkout (Core Transaction Design)

```mermaid
sequenceDiagram
    actor U as Customer / MCP Client
    participant API as Commerce API
    participant SH as Allergy Shield
    participant DB as Database · order_confirmations
    U->>API: 1 · POST /api/v1/orders/preview (or MCP preview_order)
    API->>API: Load active cart + verify user ownership
    API->>SH: Re-validate restaurant open + every cart item
    alt BLOCKED or UNKNOWN without ack
        SH-->>API: 422 Unprocessable Entity
        API-->>U: Blocked with reason / requires explicit acknowledgement
    else PASS
        API->>API: Compute subtotal, tax 5%, distance fee, promo discount
        API->>API: cart_hash = SHA256(restaurant, sorted items, total, city, address)
        API->>API: confirmation_id = cnf_<20 hex> · HMAC(user, cart, hash, total)
        API->>DB: Persist single-use confirmation (TTL 600 s) + AuditLog
        API-->>U: confirmation_id · itemised total · ETA · requires_high_value_ack
    end
    U->>API: 2 · POST /api/v1/orders (or MCP place_order)<br/>confirmation_id · approved=true · [high_value_approved]
    API->>DB: Lock confirmation row · verify owner / TTL / HMAC / unconsumed
    API->>API: Recompute cart_hash; reject drift with 409
    API->>SH: Final safety + open-status re-check
    alt Total > ₹2,000 and not high_value_approved
        API-->>U: 428 Precondition Required
    else All checks pass
        API->>DB: Atomic Order + OrderItem snapshots + PLACED event<br/>consume confirmation · clear active cart
        API-->>U: 201 Created · order_id · tracking URL
    end
```

**Control objectives:** (1) No order without a valid, server-signed `confirmation_id`; (2) no order if cart or price changed after preview; (3) explicit approval for every order and **second explicit approval above ₹2,000**; (4) idempotent retries via `Idempotency-Key`.

**Target-state hardening:** require `approved: bool` with no default `True` (F-02) and add `default_budget` check at Stage 1 and Stage 2 (F-01).

---

## 3.6 M3 — MCP Transport & 8-Tool Orchestration

```mermaid
sequenceDiagram
    actor C as External AI Client
    participant M as MCP Server :8080/mcp
    participant A as Auth API
    participant B as Commerce API
    C->>M: POST /mcp · initialize · Authorization: Bearer {token}
    M->>A: GET /api/v1/profile with forwarded Bearer
    A-->>M: Authenticated user_id
    M-->>C: mcp-session-id bound to user_id
    C->>M: tools/list
    M-->>C: 8 tools · tool_version 1.0.0
    C->>M: tools/call · search_restaurants / get_menu
    M->>B: GET /restaurants · GET /restaurants/{id}/menu (sanitized only)
    B-->>M: Safe catalog data
    C->>M: tools/call · add_to_cart / view_cart
    M->>B: POST /cart/items · GET /cart
    C->>M: tools/call · preview_order
    M->>B: POST /orders/preview → confirmation_id
    C->>M: tools/call · place_order(confirmation_id, approved, Idempotency-Key)
    M->>B: POST /orders → order_id
    C->>M: tools/call · track_order / cancel_order
    M->>B: GET /orders/{id}/tracking · POST /orders/{id}/cancel
    Note over M: Every call via runAuditedTool → /api/v1/mcp/audit<br/>Cross-user session = 403 · Rate limit = 429
```

**Tool contract summary:**

| Tool | Read / Mutate | Backend Endpoint | Key Guardrail |
|---|---|---|---|
| `search_restaurants` | Read | `GET /restaurants` | Open, rating, ETA, diet, allergen filters |
| `get_menu` | Read | `GET /restaurants/{id}/menu` | `sanitized_description`, per-dish safety verdict |
| `add_to_cart` | Mutate | `POST /cart/items` | Shield + open + single-restaurant + (target) budget |
| `view_cart` | Read | `GET /cart` | Per-user cart, safety summary |
| `preview_order` | Read/Prepare | `POST /orders/preview` | HMAC `confirmation_id`, `cart_hash`, TTL |
| `place_order` | Mutate | `POST /orders` | Valid confirmation + explicit approval + >₹2k ack |
| `track_order` | Read | `GET /orders/{id}/tracking` | BOLA ownership |
| `cancel_order` | Mutate | `POST /orders/{id}/cancel` | Eligible status + ownership + refund reconciliation |

---

## 3.7 M4 — Genie Multi-Turn Conversation State Machine

```mermaid
stateDiagram-v2
    [*] --> Idle: User opens /genie or /twiggy
    Idle --> IntentParsing: NL / voice message
    IntentParsing --> Clarifying: Ambiguous target or quantity
    Clarifying --> IntentParsing: User disambiguates · zero mutations
    IntentParsing --> Discovery: Actionable intent
    Discovery --> SafeRecommendations: Shield verdicts + 5-factor ranking
    SafeRecommendations --> Clarifying: User asks vague follow-up
    SafeRecommendations --> CartProposal: Explicit add request
    CartProposal --> CartPreview: "Preview my order"
    CartProposal --> Clarifying: Safety block / budget exceeded / unknown allergen
    CartPreview --> AwaitingConfirmation: Return confirmation_id
    AwaitingConfirmation --> AwaitingHighValueAck: total > 2000
    AwaitingHighValueAck --> OrderPlaced: approved + high_value_approved + valid confirmation_id
    AwaitingConfirmation --> OrderPlaced: approved + valid confirmation_id
    AwaitingConfirmation --> CartPreview: Preview expired or cart drifted · re-preview
    OrderPlaced --> Tracking: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED
    OrderPlaced --> Recovery: Failure detected
    Recovery --> AwaitingConfirmation: Constraint-preserving alternative + NEW confirmation_id
    Tracking --> [*]
    Idle --> [*]: Session closed
```

**Business rules:**
- Ambiguity produces a **question, never a mutation** (verified: "Add two" → `clarifying_question`).
- Preview is always non-mutating with respect to orders (`placed_order` is `None`).
- Recovery never auto-replaces or auto-places an order; it requires a fresh `confirmation_id`.
- Phase D/E `/twiggy` currently uses HITL `agent_action_proposals` (`PENDING → CONFIRMED / CANCELLED`) and refuses checkout — **Gap F-04**.

---

## 3.8 M5 — Safety Guardrail Decision Flow

```mermaid
flowchart TB
    IN["Candidate Dish / Cart / Proposal"] --> PROFILE["Load User Restrictions<br/>diet · allergens · default_budget · city"]
    PROFILE --> INJ["Untrusted Text Boundary<br/>sanitize restaurant descriptions"]
    INJ --> OPEN{"Restaurant is_open<br/>and within open hours?"}
    OPEN -->|"No"| BLOCK1["BLOCK · 409 Closed Restaurant"]
    OPEN -->|"Yes"| DIET{"Diet satisfied?<br/>veg / nonveg / jain"}
    DIET -->|"No"| BLOCK2["BLOCK · 422 Diet Violation + AuditLog"]
    DIET -->|"Yes"| ALLER{"Declared or lexically<br/>inferred allergen match?"}
    ALLER -->|"Yes"| BLOCK3["BLOCK · 422 Allergen Violation + AuditLog"]
    ALLER -->|"No / Unknown evidence"| UNK{"Ingredient evidence<br/>complete?"}
    UNK -->|"No"| ACK["UNKNOWN · requires explicit<br/>acknowledge_unknown_allergen"]
    UNK -->|"Yes"| BUDGET{"Total ≤ default_budget?<br/>TARGET STATE ENFORCEMENT"}
    ACK --> BUDGET
    BUDGET -->|"No"| BLOCK4["BLOCK · Budget Exceeded<br/>(Gap F-01 in as-is build)"]
    BUDGET -->|"Yes"| HV{"Total > ₹2,000?"}
    HV -->|"Yes"| HVACK["Require high_value_approved=true<br/>else 428 Precondition Required"]
    HV -->|"No"| PASS["PASS · Proceed to Preview / Place"]
    HVACK --> PASS
```

**Verdict semantics:** `PASS` = deterministic evidence of safety with respect to declared rules; `BLOCKED` = hard stop; `UNKNOWN` = missing ingredient declaration → fail-closed unless explicitly acknowledged. Cross-contamination is always `UNKNOWN` because the dataset has no kitchen-separation evidence; the platform makes no hygiene certification claim.

---

## 3.9 Order Lifecycle State Diagram

```mermaid
stateDiagram-v2
    [*] --> PLACED: Place order · HMAC confirmation consumed
    PLACED --> ACCEPTED: Restaurant accepts · simulator/event
    ACCEPTED --> PREPARING: Kitchen begins preparation
    PREPARING --> OUT_FOR_DELIVERY: Delivery partner pickup
    OUT_FOR_DELIVERY --> DELIVERED: Delivered to profile address
    PLACED --> CANCELLED: User cancel · refund reconciliation
    ACCEPTED --> CANCELLED: User cancel · refund reconciliation
    PLACED --> FAILED: Merchant / payment failure
    ACCEPTED --> FAILED: Merchant rejection
    PREPARING --> FAILED: Preparation failure
    FAILED --> Recovery: Autonomous Order Recovery Engine
    CANCELLED --> [*]
    DELIVERED --> [*]
    FAILED --> [*]: No recovery chosen
```

**Business rule:** Every transition appends an immutable `order_events` row and updates `eta_minutes`/`remaining_minutes`/`progress_percent` in `GET /orders/{id}/tracking`.

---

## 3.10 M6 — Evaluation & Continuous Assurance Pipeline

```mermaid
flowchart TB
    DS["dataset/intents.json<br/>40 intents · ≥25 required<br/>TARGET: ≥40 unique utterances"] --> RUN["eval/run_eval.py"]
    RUN --> TOK["POST /api/eval/token<br/>Isolated eval user profile"]
    TOK --> E4["E4 · Live /api/genie/chat<br/>Full 10-module architecture"]
    RUN --> ABL["E1-E3 Ablation Configurations<br/>TARGET: real baselines, no fabricated traces"]
    E4 --> CHECK["Outcome Validator<br/>success · allergen · diet · budget<br/>unauthorized order · injection breach"]
    ABL --> CHECK
    CHECK --> BENCH["eval/load_test.py · p50/p95/p99"]
    CHECK --> ADV["eval/adversarial_suite.py · 12 scenarios"]
    CHECK --> DEMO["eval/run_demos.py · 6 demos"]
    CHECK --> VER["eval/verify_m1_m6_live.py · M1-M6"]
    BENCH & ADV & DEMO & VER --> REP["eval/reports/*<br/>eval_summary.json · eval_intents.csv<br/>eval_report.md · m1_m6_live_report.json"]
    REP --> UI["GET /api/v1/eval/report<br/>Frontend /evaluation dashboard"]
```

**Measured E4 output (current baseline):** 40 intents, 100.0% task success, 0 constraint/allergen/dietary/unauthorized/bypass violations, 2.85 avg tool calls, 31.2 ms avg latency, $0.00 external LLM cost, 100.0% recovery success.

**Assurance gaps to close (F-07, F-15):** 13 unique utterances instead of 40; E1–E3 simulated baselines with empty tool traces; cost hardcoded `0.0`; recovery sample fixed at 3 orders; Phase D/E agent and MCP path not included in M6.

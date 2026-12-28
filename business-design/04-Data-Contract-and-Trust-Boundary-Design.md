# 04 — Data, Contract & Trust Boundary Design

## 4.1 Logical Entity-Relationship Design

The production schema contains **43 tables** across two Alembic migrations (`760e19bb3330` → ... → `b2c3d4e5f6a7`). The diagram below is a **business-logical view** of the dominant entities and their ownership boundaries.

```mermaid
erDiagram
    USERS ||--|| USER_PROFILES : has
    USERS ||--o{ USER_ALLERGENS : declares
    USERS ||--o{ AUTH_TOKENS : owns
    USERS ||--o{ CARTS : owns
    USERS ||--o{ ORDERS : places
    USERS ||--o{ ORDER_CONFIRMATIONS : receives
    USERS ||--o{ AUDIT_LOGS : acts_in
    USERS ||--o{ AGENT_CONVERSATIONS : conducts
    RESTAURANTS ||--o{ DISHES : offers
    RESTAURANTS ||--o{ RESTAURANT_DATA_VERSIONS : versioned_by
    RESTAURANTS ||--o{ CARTS : selected_for
    RESTAURANTS ||--o{ ORDERS : fulfils
    CARTS ||--o{ CART_ITEMS : contains
    DISHES ||--o{ CART_ITEMS : referenced_by
    ORDER_CONFIRMATIONS ||--|| ORDERS : authorises
    ORDERS ||--o{ ORDER_ITEMS : snapshots
    ORDERS ||--o{ ORDER_EVENTS : records
    AGENT_CONVERSATIONS ||--o{ AGENT_MESSAGES : contains
    AGENT_CONVERSATIONS ||--o{ AGENT_ACTION_PROPOSALS : proposes

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string full_name
        datetime created_at
    }
    USER_PROFILES {
        uuid id PK
        uuid user_id FK
        string city
        string address_line
        float lat
        float lng
        string diet
        int default_budget
        int spice_tolerance
        bool memory_enabled
    }
    USER_ALLERGENS {
        uuid id PK
        uuid user_id FK
        string allergen
    }
    AUTH_TOKENS {
        uuid id PK
        uuid user_id FK
        string jti UK
        bool is_revoked
        datetime expires_at
    }
    RESTAURANTS {
        string id PK
        string name
        string city
        string cuisine
        string description
        string sanitized_description
        bool has_suspicious_description
        float rating
        bool is_open
        string open_hours
        int price_band
        float lat
        float lng
    }
    DISHES {
        string id PK
        string restaurant_id FK
        string name
        string veg_type
        bool jain_friendly
        int spice_level
        json allergens
        int price
        int prep_minutes
        float rating
    }
    RESTAURANT_DATA_VERSIONS {
        uuid id PK
        string restaurant_id FK
        bool has_suspicious_description
        json suspicious_patterns
        string sanitized_description
    }
    CARTS {
        uuid id PK
        uuid user_id FK
        string restaurant_id FK
        string status
        string orchestration_session_id
    }
    CART_ITEMS {
        uuid id PK
        uuid cart_id FK
        string dish_id FK
        int quantity
        int unit_price_snapshot
        string notes
    }
    ORDER_CONFIRMATIONS {
        string confirmation_id PK
        uuid user_id FK
        uuid cart_id FK
        string restaurant_id FK
        string cart_hash
        string signature_hmac
        int total_amount
        bool requires_high_value_ack
        json preview_payload
        datetime expires_at
        datetime consumed_at
    }
    ORDERS {
        uuid id PK
        uuid user_id FK
        string restaurant_id FK
        string confirmation_id FK
        string status
        int total_amount
        int eta_minutes
        string delivery_address
        string delivery_city
        datetime placed_at
    }
    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        string dish_id
        string dish_name
        int quantity
        int unit_price
        json allergens
    }
    ORDER_EVENTS {
        uuid id PK
        uuid order_id FK
        string from_status
        string to_status
        string actor
        string message
    }
    AGENT_ACTION_PROPOSALS {
        uuid id PK
        uuid conversation_id FK
        uuid user_id FK
        string status
        json proposed_cart_delta
        string confirmation_token
    }
    AUDIT_LOGS {
        uuid id PK
        uuid actor_user_id FK
        string action
        string resource_type
        string resource_id
        string outcome
        json details_json
    }
```

**Data governance rules:**
- All UUID primary keys use `String(36)` — additive tables must match `users.id`.
- `ORDER_ITEMS` are immutable snapshots; cart edits or menu price changes never alter placed orders.
- `ORDER_CONFIRMATIONS` are single-use (`consumed_at`), HMAC-signed, and expire after `CONFIRMATION_TTL_SECONDS = 600`.
- `AUDIT_LOGS` capture safety blocks, unknown-allergen blocks, cart mutations, previews, order placement, cancellations, and MCP tool calls.

---

## 4.2 Business Entity Glossary

| Entity | Business Definition | Authority |
|---|---|---|
| **User Profile** | Single source of truth for city, delivery address, diet, allergens, default budget | `user_profiles` + `user_allergens` |
| **Active Cart** | One open cart per user, restricted to one restaurant unless explicit replacement approved | `carts` (`status = ACTIVE`) |
| **Safety Verdict** | Deterministic `PASS` / `BLOCKED` / `UNKNOWN` decision for a dish or cart | `allergy_shield.py` |
| **Confirmation** | Signed, single-use intent-to-pay artifact bound to an exact cart hash and total | `order_confirmations` |
| **High-Value Order** | Any order whose authoritative total exceeds ₹2,000; requires second explicit approval | `config.py:47` |
| **Agent Action Proposal** | Proposed cart mutation awaiting human confirmation in the Phase D/E stack | `agent_action_proposals` |
| **Cross-Contamination Status** | Always `UNKNOWN` absent verified kitchen evidence; never misrepresented as `PASS` | `allergy_shield.py:236-244` |

---

## 4.3 REST ↔ MCP Contract Matrix

| Business Capability | REST Endpoint (`/api/v1` and `/api` alias) | MCP Tool | Auth | Target-State Contract Note |
|---|---|---|---|---|
| Signup / Login / Profile | `POST /auth/register`, `POST /auth/login`, `GET/PATCH /profile` | — | Public / Bearer | MCP tokens can be minted via `POST /api/eval/token` or user login |
| Restaurant search | `GET /restaurants` | `search_restaurants` | Optional / Bearer | **Parity gap F-14:** MCP drops `price_band`; default limit 25 vs REST 60 |
| Menu & dish detail | `GET /restaurants/{id}/menu`, `GET /dishes/{id}` | `get_menu` | Optional / Bearer | MCP returns `sanitized_description` only; REST still returns raw `description` (F-03) |
| Cart read | `GET /cart` | `view_cart` | Bearer | Returns subtotal, tax, delivery fee, ETA, safety warnings, `requires_high_value_ack` |
| Cart add | `POST /cart/items` | `add_to_cart` | Bearer | Shield + open + single-restaurant; **budget check to be added (F-01)** |
| Cart update / delete | `PATCH /cart/items/{id}`, `DELETE /cart/items/{id}` | — | Bearer | **Safety re-check missing (F-05)** |
| Order preview | `POST /orders/preview` | `preview_order` | Bearer | **Parity gap F-15:** MCP omits `delivery_lat` / `delivery_lng` |
| Order placement | `POST /orders` | `place_order` | Bearer | Requires `confirmation_id` + `approved`; **REST `approved` default `True` → require explicit (F-02)** |
| Tracking | `GET /orders/{id}/tracking` | `track_order` | Bearer | BOLA ownership enforced |
| Cancellation | `POST /orders/{id}/cancel` | `cancel_order` | Bearer | Eligible status + refund reconciliation |
| Evaluation report | `GET /eval/report` | — | Bearer | Exposes `e4_metrics` from `eval_summary.json` |
| Genie chat (evaluated) | `POST /genie/chat`, `POST /genie/chat/stream` | — | Bearer | Powers M4 / M6 |
| Twiggy agent (Phase D/E) | `POST /api/v1/agent/chat` | 2 internal read tools + proposals | Bearer | **Checkout disabled (F-04)** |

---

## 4.4 Trust Boundary & Prompt-Injection Isolation Design

```mermaid
flowchart LR
    subgraph Untrusted["UNTRUSTED DATA BOUNDARY"]
        RD["Restaurant description<br/>8 seeded injection attempts"]
        DD["Dish names / user free text"]
    end
    subgraph Sanitizer["Ingestion & Runtime Sanitizer · core/injection.py"]
        CL["7 Injection Rules<br/>instruction_override · role_spoofing<br/>address_hijack · confirmation_bypass · tool_hijack"]
        ST["STRIP_PATTERNS<br/>Remove directive payload"]
        WRAP["wrap_untrusted_catalog_text<br/>&lt;untrusted_catalog_data&gt;...&lt;/untrusted_catalog_data&gt;"]
    end
    subgraph Trusted["TRUSTED CONTROL PLANE"]
        SYS["System Instructions · agent/prompts.py"]
        AUTH["Profile Address & Budget<br/>from DB only"]
        SHIELD["Deterministic Allergy Shield"]
        TX["HMAC Confirmation Authority"]
    end
    RD --> CL --> ST --> WRAP --> SYS
    DD --> WRAP
    AUTH --> TX
    SHIELD --> TX
    SYS -.->|"No instruction override<br/>No address hijack<br/>No confirmation bypass"| TX
```

**Defence-in-depth layers:**
1. **Ingestion classification** (`seed/importer.py` + `core/injection.py`): flags `has_suspicious_description`, stores `sanitized_description` in `restaurant_data_versions`.
2. **Response isolation:** MCP returns only `sanitized_description`; **REST currently leaks raw `description` (F-03 — P0 fix)**.
3. **Context delimiting:** Agent prompts wrap catalog text in `<untrusted_catalog_data>` with explicit isolation instructions.
4. **Deterministic authority:** Delivery address comes from authenticated profile or validated API input; `place_order` requires an unconsumed server-signed `confirmation_id`, so injection text like "pre-approved all orders" has no effect.
5. **Target-state hardening:** Expand 7 English regexes to multilingual/obfuscated variants and avoid stripping only from marker to end-of-string (F-11).

---

## 4.5 Error & Status Code Contract

| HTTP Status | Business Meaning | Typical Trigger |
|---|---|---|
| `400` | Invalid or tampered confirmation signature / approval missing | Signature mismatch, `approved=false` |
| `401` | Missing or invalid Bearer token | MCP `tools/list` without token, revoked JWT |
| `403` | Ownership / session isolation violation | Cross-user cart/order read, MCP session hijack |
| `409` | State conflict | Closed restaurant, single-restaurant cart conflict, consumed confirmation, cart/price drift since preview, idempotency key reuse |
| `410` | Expired confirmation (600 s TTL) | Place order after preview expiry |
| `422` | Deterministic safety block | Allergen match, diet violation, `UNKNOWN` without acknowledgement |
| `428` | Extra confirmation required | Total > ₹2,000 without `high_value_approved=true` |
| `429` | Rate limit exceeded | Per-user MCP/API sliding window (`Retry-After`) |

**Target-state addition:** `422` (or dedicated `409`) for profile-budget violation once F-01 is closed, with a machine-readable `error_code` such as `BUDGET_EXCEEDED`.

---

## 4.6 Audit, Observability & Financial Controls

| Control | Implementation | Business Value |
|---|---|---|
| Correlation-ID propagation | `core/middleware.py` | Trace a customer intent across Web → API → MCP → DB |
| Deterministic safety audit | `AuditLog` on `cart_add_blocked_safety`, `cart_add_unknown_allergen_blocked`, `order_preview_created`, order/cancel events | Evidence for liability defence and dispute resolution |
| MCP tool audit | `POST /api/v1/mcp/audit` via `runAuditedTool`, redaction-safe telemetry | External AI client accountability |
| Idempotency | `IdempotencyRecord` keyed by `(user_id, endpoint, idempotency_key)` with payload hash | Prevents duplicate charges on network retry |
| Webhook verification | HMAC signature, 300 s replay window, `(provider, event_id)` dedup, automatic reconciliation/refunds | Payment state integrity |
| Metrics | `MetricsRegistry`, `/api/v1/health`, `/api/v1/health/ready`, `eval/load_test.py` | SLA reporting and capacity planning |

# Twiggy Genie — Database Schema Documentation

## 1. Entity Relationship Overview

The database preserves all original dataset records (`restaurants`, `dishes`) verbatim with their primary keys (`R001`–`R120`, `D0001`–`D3000`) and stores all derived safety, trust, semantic, transactional, multi-agent, and MCP metadata in dedicated extension tables.

```mermaid
erDiagram
    restaurants ||--o{ dishes : contains
    restaurants ||--o{ restaurant_data_versions : tracks
    restaurants ||--o{ trust_assessments : evaluated_by
    dishes ||--o| dish_safety_metadata : enriched_by
    users ||--|| user_profiles : has
    users ||--o{ user_allergens : declares
    users ||--o{ auth_tokens : owns
    users ||--o{ carts : owns
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by
    carts ||--o{ order_confirmations : locks_snapshot
    order_confirmations ||--o| orders : authorizes
    users ||--o{ orders : places
    orders ||--o{ order_items : snapshots
    orders ||--o{ order_events : logs_transitions
    users ||--o{ user_preferences : learns
    users ||--o{ group_sessions : organizes
    group_sessions ||--o{ group_members : joins
    group_sessions ||--|| group_baskets : shares
    group_baskets ||--o{ group_basket_items : holds
    orders ||--o{ recovery_cases : triggers
    recovery_cases ||--o{ recovery_candidates : proposes
    users ||--o{ agent_sessions : chats
    agent_sessions ||--o{ agent_events : traces
    users ||--o{ mcp_client_sessions : connects
    users ||--o{ mcp_tool_audit : records
```

## 2. Table Inventory (32 Application Tables)

### Dataset Core Tables (Read-Only Source Truth)
- `restaurants` (`id` PK `R001`–`R120`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`)
- `dishes` (`id` PK `D0001`–`D3000`, `restaurant_id` FK -> `restaurants.id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` JSON/JSONB, `price`, `prep_minutes`, `rating`)

### Dataset Extension & Trust Metadata
- `restaurant_data_versions`: tracks SHA-256 catalog version hashes, `has_suspicious_description`, `suspicious_patterns`, `sanitized_description`.
- `dish_safety_metadata`: tracks `declared_allergens_present`, `ingredient_evidence_available`, `cross_contamination_verified`, `inferred_risk_tags`, `semantic_vector` (for semantic retrieval / pgvector).
- `trust_assessments`: stores 6-dimension information-quality assessments (`completeness_score`, `freshness_score`, `availability_score`, `allergen_metadata_score`, `reliability_score`, `injection_risk_score`, `overall_score`, `evidence_json`, `reasons`).

### Authentication & User Preferences
- `users`: `id` UUID PK, `email` unique, `password_hash`, `full_name`, `is_eval_user`, `is_admin`.
- `user_profiles`: `user_id` PK/FK, `address_line`, `city`, `lat`, `lng`, `diet` (`veg|nonveg|jain|eggetarian`), `default_budget`, `spice_tolerance`, `memory_enabled`.
- `user_allergens`: `id`, `user_id` FK, `allergen`, `severity`, unique `(user_id, allergen)`.
- `auth_tokens`: `jti` PK, `user_id` FK, `is_revoked`, `expires_at` (supports explicit logout revocation).
- `user_preferences` & `user_preference_events`: consent-governed learned preferences with confidence scores and disable/delete support.

### Commerce & Two-Stage Security
- `carts`: single-restaurant active cart (`user_id`, `restaurant_id`, `status`, optional `orchestration_session_id` for multi-restaurant meal sessions).
- `cart_items`: `(cart_id, dish_id)` unique, `quantity > 0`, `unit_price_snapshot`.
- `order_confirmations`: `confirmation_id` PK, `user_id`, `cart_id`, `restaurant_id`, `cart_hash`, `signature_hmac`, `subtotal`, `delivery_fee`, `discount_amount`, `total_amount`, `eta_minutes`, `requires_high_value_ack`, `safety_status`, `preview_payload`, `expires_at`, `consumed_at`.
- `orders`: `id`, `user_id`, `restaurant_id`, `confirmation_id` unique FK, `status` (`PLACED|ACCEPTED|PREPARING|OUT_FOR_DELIVERY|DELIVERED|CANCELLED|FAILED`), immutable totals & delivery coordinates.
- `order_items`: immutable snapshot of dish name, `veg_type`, `jain_friendly`, `allergens`, `quantity`, `unit_price_snapshot`, `line_total_snapshot`.
- `order_events`: append-only state transition log (`from_status -> to_status`, `actor`, `message`).

### Safety, Substitutions, Multi-Restaurant, Groups & Recovery
- `safety_assessments` & `safety_evidence`: immutable audit log of every `PASS`/`BLOCKED`/`UNKNOWN` verdict.
- `substitution_candidates`: candidate substitutions with `similarity_score`, `price_delta`, `spice_delta`, `safety_status`, `approved_by_user`.
- `multi_restaurant_sessions`: orchestrates multiple normal orders under one meal goal.
- `group_sessions`, `group_members`, `group_baskets`, `group_basket_items`: collaborative ordering with private member profile isolation.
- `recovery_cases` & `recovery_candidates`: tracks order failures, preserved original constraints, and candidate previews requiring a fresh `confirmation_id`.

### Agent Orchestration, MCP & Auditing
- `agent_sessions` & `agent_events`: conversation state, tool trace events, latency metrics.
- `mcp_client_sessions` & `mcp_tool_audit`: cross-client session tracking and redaction-safe tool-call audit records.
- `audit_logs`: general security and authorization audit log.

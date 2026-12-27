# Twiggy Genie — Production Database Schema & Governance

## Overview (43 Managed Tables across 2 Alembic Revisions)
Original dataset tables (`restaurants` `R001`–`R120`, `dishes` `D0001`–`D3000`) remain read-only source-of-truth records. All Phase 1 and Phase 2 capabilities reside in strictly foreign-keyed extension tables managed through Alembic migrations (`backend/alembic/versions/`).

### Phase 1 Foundation Tables (`760e19bb3330`) — 32 Tables
- **Catalog & Provenance**: `restaurants`, `dishes`, `restaurant_data_versions`, `dish_safety_metadata`, `trust_assessments`
- **Identity & Auth**: `users`, `user_profiles`, `user_allergens`, `auth_tokens`
- **Commerce & Stage-1/Stage-2 Security**: `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_events`
- **Safety & Intelligence Modules**: `safety_assessments`, `safety_evidence`, `user_preferences`, `user_preference_events`, `substitution_candidates`, `multi_restaurant_sessions`, `group_sessions`, `group_members`, `group_baskets`, `group_basket_items`, `recovery_cases`, `recovery_candidates`
- **Orchestration & Audits**: `agent_sessions`, `agent_events`, `mcp_client_sessions`, `mcp_tool_audit`, `audit_logs`

### Phase 2 Integrations & Provenance Tables (`d7f8dc44fb9a`) — +11 Tables
- `restaurant_integrations`: Partner sync capability & verification status per restaurant (`uq` on `restaurant_id`).
- `dish_ingredients`, `dish_allergen_evidence`, `cross_contamination_evidence`: Structured ingredient and kitchen certification provenance (`kitchen_certified`, `verified`, `shared_equipment_risks`).
- `payments`, `refunds`, `payment_webhook_events`: Intent-based payment ledger (no card PAN/CVV columns), unique `(provider, event_id)` replay lock.
- `delivery_tracking`: Address validation status, distance km, ETA minutes, and delivery state per order.
- `restaurant_feedback`, `trust_review_cases`: Customer discrepancy reports and admin-resolved review workflow (`OPEN` -> `VERIFIED` / `RESTRICTED`).
- `idempotency_keys`: Unique `(user_id, endpoint, idempotency_key)` deduplication cache.
- Plus `tax_amount` column added to `order_confirmations` and `orders`.

## Data Governance, Retention & Backups
- **Consent & Deletion**: Users can toggle `memory_enabled` and view/edit/delete learned preferences (`/api/v1/preferences`). Sensitive demographic/health keys are blocked with `422`.
- **Retention Policy**: Audit tables honor `AUDIT_RETENTION_DAYS` (default `90` days in staging, `365` in production).
- **Backup & Restore**: Automated via [scripts/backup_db.py](scripts/backup_db.py) and verified checksum restore via [scripts/restore_db.py](scripts/restore_db.py).

See ER diagram in [docs/database-schema.md](docs/database-schema.md).

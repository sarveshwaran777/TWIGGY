# Twiggy Genie — Production API Documentation (`/api/v1` & `/api`)

Every route is exposed under versioned `/api/v1/...` (and backward-compatible `/api/...`). Protected endpoints require `Authorization: Bearer <token>`.

## Authentication & Profiles
| Method | Endpoint | Auth | Notes |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Public | Creates user, salted bcrypt hash, profile, allergens; returns `{ token, profile }` |
| `POST` | `/api/v1/auth/login` | Public | Verifies credentials; issues tracked JWT |
| `POST` | `/api/v1/auth/refresh` | Bearer | Revokes active `jti` and issues fresh token |
| `POST` | `/api/v1/auth/logout` | Bearer | Revokes current token (`is_revoked=true`) |
| `POST` | `/api/v1/eval/token` | Public | Creates fresh isolated eval user from `{ diet, allergens, city, budget }` |
| `GET` | `/api/v1/profile` | Bearer | Returns authenticated user profile & allergens |
| `PATCH` | `/api/v1/profile` | Bearer | Updates address, coordinates, city, diet, allergens, budget, spice tolerance, `memory_enabled` |

## Commerce, Checkout & Delivery
| Method | Endpoint | Auth | Notes |
|---|---|---|---|
| `GET` | `/api/v1/restaurants` | Optional | Filters by `city`, `cuisine`, `search`, `diet`, `exclude_allergens`, `min_rating`, `max_price`, `is_open` |
| `GET` | `/api/v1/restaurants/{id}` | Optional | Returns sanitized metadata, injection quarantine flag & trust score |
| `GET` | `/api/v1/restaurants/{id}/menu` | Optional | Evaluates every dish against user's dietary/allergen constraints |
| `GET` | `/api/v1/dishes/{id}` | Optional | Detailed dish, declared allergens, lexical risk tags & provenance verdict |
| `GET` | `/api/v1/cart` | Bearer | Returns active single-restaurant cart, `tax_amount`, fees, ETA & safety verdict |
| `POST` | `/api/v1/cart/items` | Bearer | Enforces restaurant `is_open` and deterministic Allergy Shield (`422` on block) |
| `PATCH` / `DELETE` | `/api/v1/cart/items/{id}` | Bearer | Updates quantity (`0` deletes) or removes item (owner-checked) |
| `POST` | `/api/v1/orders/preview` | Bearer | Stage 1: Locks cart state into signed `confirmation_id` with `tax_amount` & expiry |
| `POST` | `/api/v1/orders` | Bearer | Stage 2: Atomic order placement (`Idempotency-Key` supported, single-use confirmation, `approved=true`) |
| `GET` | `/api/v1/orders` & `/{id}` | Bearer | Lists user's orders or fetches immutable snapshot (`403` across users) |
| `POST` | `/api/v1/orders/{id}/cancel` | Bearer | Cancels active order & automatically refunds captured sandbox payments |
| `GET` | `/api/v1/orders/{id}/tracking` | Bearer | Live lifecycle transitions (`PLACED -> DELIVERED`) |
| `POST` | `/api/v1/orders/{id}/simulate-failure` | Bearer | Simulates merchant/delivery failure for recovery workflows |

## Payments, Delivery & Integrations
| Method | Endpoint | Auth | Notes |
|---|---|---|---|
| `GET` | `/api/v1/integrations/capabilities` | Public | Honest live vs. sandbox vs. unconfigured adapter capability matrix |
| `POST` | `/api/v1/delivery/validate-address` | Bearer | Validates serviceability across the 6 supported cities & coordinate bounds |
| `GET` | `/api/v1/delivery/orders/{order_id}` | Bearer | Delivery provider assignment & ETA record (`403` across users) |
| `POST` | `/api/v1/payments/intents` | Bearer | Creates payment intent (`Idempotency-Key` deduplication, zero raw card data) |
| `POST` | `/api/v1/payments/{id}/confirm` | Bearer | Confirms sandbox capture or simulates failure (`{ simulate_fail }`) |
| `POST` | `/api/v1/payments/{id}/refund` | Bearer | Issues & records refund |
| `GET` | `/api/v1/payments/orders/{order_id}` | Bearer | Payment & refund ledger (`403` across users) |
| `POST` | `/api/v1/webhooks/payments/{provider}` | HMAC Sig | Verifies `t=...,v1=...` signature (`300s` replay guard), deduplicates `event_id` |

## 10 Innovation Modules, Genie Orchestrator & Operations
- `POST /api/v1/intelligence/recommend`, `POST /api/v1/safety/evaluate`, `GET /api/v1/safety/history`
- `POST /api/v1/substitutions/search`, `POST /api/v1/substitutions/{candidate_id}/approve`
- `POST /api/v1/optimizer/solve`, `POST /api/v1/multi-restaurant/plan`, `GET /api/v1/multi-restaurant/sessions`
- `GET` / `PATCH /api/v1/preferences` (blocks sensitive attributes with `422`), `POST /api/v1/groups`, `/{id}/join`, `/{id}/items`, `/{id}/preview`
- `POST /api/v1/trust/evaluate`, `POST /api/v1/trust/feedback`, `GET /api/v1/trust/reviews`, `POST /api/v1/trust/reviews/{case_id}/resolve` (`admin` only)
- `POST /api/v1/recovery/{order_id}`, `POST /api/v1/recovery/cases/{case_id}/prepare-confirmation`
- `POST /api/v1/genie/chat`, `GET /api/v1/genie/stream/{session_id}`, `GET /api/v1/genie/sessions`, `/{id}`
- `GET /api/v1/health`, `/api/health/live`, `/api/health/ready`, `/api/v1/admin/analytics`, `/api/v1/developer/status`, `/api/v1/eval/report`, `/api/v1/mcp/audit`

Full schema details also appear in [docs/api-reference.md](docs/api-reference.md).

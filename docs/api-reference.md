# Twiggy Genie — API Reference

All protected endpoints require `Authorization: Bearer <token>`.

## Authentication & Profiles
- `POST /api/auth/register` — Create user, dietary profile, allergens, and return `{ token, profile }`.
- `POST /api/auth/login` — Verify credentials and issue a tracked Bearer JWT.
- `POST /api/auth/logout` — Revoke active JWT (`auth_tokens.is_revoked = true`).
- `POST /api/eval/token` — Create a fresh isolated evaluation user from `{ diet, allergens, city, budget }` and return `{ token }`.
- `GET /api/profile` — Return authenticated user's profile and strict allergen exclusions.
- `PATCH /api/profile` — Update address, coordinates, city, diet (`veg|nonveg|jain|eggetarian`), allergens, default budget, spice tolerance, or `memory_enabled`.

## Commerce & Two-Stage Transactional Checkout
- `GET /api/restaurants` — Filter by `city`, `cuisine`, `search`, `diet`, `exclude_allergens`, `min_rating`, `max_price`, `is_open`, `price_band`, `limit`, `offset`. Returns distance-based ETA and sanitized catalog descriptions.
- `GET /api/restaurants/{id}` — Restaurant details, prompt-injection inspection flag, and latest trust score.
- `GET /api/restaurants/{id}/menu` — Dishes with per-user deterministic Allergy Shield status (`PASS | BLOCKED | UNKNOWN`).
- `GET /api/dishes/{id}` — Single dish details and safety evaluation.
- `GET /api/cart` — Fetch active single-restaurant cart, fees, ETA, safety status, and `requires_high_value_ack`.
- `POST /api/cart/items` — Add item after deterministic availability & Allergy Shield validation.
- `PATCH /api/cart/items/{id}` — Update item quantity (`0` deletes item).
- `DELETE /api/cart/items/{id}` — Remove item from active cart.
- `POST /api/orders/preview` — Stage 1: Validate cart, safety, open status; generate HMAC-signed single-use `confirmation_id` bound to `cart_hash` with 10-minute TTL.
- `POST /api/orders` — Stage 2: Lock confirmation row, verify ownership/TTL/single-use/HMAC/`cart_hash`/`approved=true` (and `high_value_approved=true` above ₹2,000), and place order atomically.
- `GET /api/orders` — List authenticated user's orders.
- `GET /api/orders/{id}` — Order details (owner/admin only).
- `POST /api/orders/{id}/cancel` — Cancel eligible active order.
- `GET /api/orders/{id}/tracking` — Live order lifecycle progress (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`).
- `POST /api/orders/{id}/simulate-failure` — Simulate restaurant rejection/stockout for recovery workflows.

## Ten Innovation Endpoints
- `POST /api/intelligence/recommend` — Innovation 01: Intent decomposition + 5-factor explainable recommendations.
- `POST /api/safety/evaluate` & `GET /api/safety/history` — Innovation 02: Deterministic `PASS|BLOCKED|UNKNOWN` verdicts + audit trail.
- `POST /api/substitutions/search` & `POST /api/substitutions/{candidate_id}/approve` — Innovation 03: Constraint-preserving alternatives (mutates cart only on explicit approval).
- `POST /api/optimizer/solve` — Innovation 04: Multi-objective budget, fee, and promo solver.
- `POST /api/multi-restaurant/plan` & `GET /api/multi-restaurant/sessions` — Innovation 05: Multi-merchant meal sessions preserving single-restaurant carts.
- `GET /api/preferences` & `PATCH /api/preferences` — Innovation 06: Consent-aware preference memory CRUD and toggle.
- `POST /api/groups`, `GET /api/groups`, `GET /api/groups/{id}`, `POST /api/groups/{id}/join`, `POST /api/groups/{id}/items`, `POST /api/groups/{id}/preview` — Innovation 07: Privacy-preserving collaborative ordering.
- `POST /api/trust/evaluate` — Innovation 08: 6-dimension catalog quality and prompt-injection scoring.
- `POST /api/recovery/{order_id}` & `POST /api/recovery/cases/{case_id}/prepare-confirmation` — Innovation 09: Goal-preserving order failure recovery.

## Multi-Agent Genie, Admin, Developer & MCP Bridge
- `POST /api/genie/chat` — Multi-turn orchestrated conversation with tool traces and structured outputs.
- `GET /api/genie/stream/{session_id}` — SSE real-time stream of agent reasoning and responses.
- `GET /api/genie/sessions` & `GET /api/genie/sessions/{id}` — Session history and tool traces.
- `GET /api/admin/analytics` — Platform catalog, order, safety, and MCP metrics.
- `GET /api/developer/status` — MCP endpoint info, tool call history, latencies, and redacted audit logs.
- `GET /api/eval/report` — Latest real automated evaluation summary.
- `POST /api/mcp/audit`, `GET /api/mcp/sessions`, `GET /api/mcp/audit` — Innovation 10 MCP telemetry bridge.

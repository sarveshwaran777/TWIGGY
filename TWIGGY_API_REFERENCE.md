# TWIGGY AI — API Reference (`TWIGGY_API_REFERENCE.md`)

All `/api/v1/agent/*` endpoints (also mounted at `/api/agent/*`) require Bearer JWT authentication (`get_current_user`) except `GET /api/v1/agent/health`.

## Endpoints

| Method | Endpoint | Purpose | Auth |
|---|---|---|---|
| `GET` | `/api/v1/agent/health` | Report Ollama connectivity (`http://127.0.0.1:11434/api/tags`), model (`qwen3:4b`), and fallback readiness | Public |
| `POST` | `/api/v1/agent/chat` | Synchronous turn returning `reply`, `voice_summary`, `recommendations`, `pending_actions`, `actions`, `latency_ms` | Bearer JWT |
| `POST` | `/api/v1/agent/chat/stream` | SSE stream emitting `status`, `voice_chunk`, `token`, and `final` frames | Bearer JWT |
| `GET` | `/api/v1/agent/conversations` | List authenticated user's Twiggy agent conversations | Bearer JWT (Owner) |
| `GET` | `/api/v1/agent/conversations/{id}` | Retrieve bounded history (`TWIGGY_HISTORY_LIMIT`) for an owned conversation | Bearer JWT (Owner) |
| `DELETE` | `/api/v1/agent/conversations/{id}` | Permanently delete an owned conversation and its messages | Bearer JWT (Owner) |
| `POST` | `/api/v1/agent/actions/{proposal_id}/confirm` | Validate ownership, expiry, price, availability, Allergy Shield, then atomically execute cart mutation | Bearer JWT (Owner) |
| `POST` | `/api/v1/agent/actions/{proposal_id}/cancel` | Cancel a `PENDING` proposal cleanly without modifying cart | Bearer JWT (Owner) |
| `GET` | `/api/v1/agent/preferences` | Read consented food preferences & preferred language | Bearer JWT (Owner) |
| `PATCH` | `/api/v1/agent/preferences` | Update preferences (`consent_given: false` clears stored preferences) | Bearer JWT (Owner) |
| `DELETE` | `/api/v1/agent/preferences` | Erase user preference record & revoke consent | Bearer JWT (Owner) |

## Preserved Existing APIs
All M1–M6, Phase 1–6 REST routes (`/api/v1/auth/*`, `/api/v1/restaurants*`, `/api/v1/cart*`, `/api/v1/orders*`, `/api/v1/genie/*`, `/api/v1/pilot/*`, `/api/v1/intelligence/*`, `/api/eval/token`) and all 8 Streamable HTTP MCP tools at `/mcp` remain 100% preserved.

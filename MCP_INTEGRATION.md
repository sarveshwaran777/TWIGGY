# Twiggy Genie — Remote MCP Server Integration (`mcp-server/`)

Twiggy Genie exposes an authenticated Model Context Protocol server over **Streamable HTTP** (`@modelcontextprotocol/sdk`) at `/mcp`.

## Transport & Connection Parameters
- **Endpoint**: `http://127.0.0.1:8080/mcp` (local) or `https://api.twiggy-genie.example.com/mcp` (behind TLS proxy)
- **Health Probe**: `GET /health` -> returns `service`, `tool_version: "1.0.0"`, `active_sessions`, and the 8 registered tools
- **Authentication**: Required `Authorization: Bearer <token>` header verified against `GET /api/v1/profile`; unauthenticated requests fail with `401`.
- **Session Isolation**: Session state is bound to the initializing `user_id`; cross-user `mcp-session-id` hijack attempts return `403`.
- **Production Controls**: Per-user sliding-window rate limiting (`429 Retry-After`), `8000ms` request timeouts (`BACKEND_TIMEOUT_MS`), bounded retry ONLY on safe `GET` and `Idempotency-Key` requests, redaction-safe audit telemetry to `POST /api/v1/mcp/audit`.

## Registered Tools (`tool_version: "1.0.0"`)
1. `search_restaurants` — City/cuisine/rating/diet/open filters (`/api/v1/restaurants`)
2. `get_menu` — Dish menu with deterministic `PASS`/`BLOCKED`/`UNKNOWN` verdicts (`/api/v1/restaurants/{id}/menu`)
3. `add_to_cart` — Adds dish after safety & availability checks (`/api/v1/cart/items`)
4. `view_cart` — Returns active cart, `tax_amount`, delivery fee, ETA, and safety warnings (`/api/v1/cart`)
5. `preview_order` — Stage 1 checkout returning HMAC confirmation ID bound to `cart_hash` (`/api/v1/orders/preview`)
6. `place_order` — Stage 2 checkout supporting optional `idempotency_key` forwarded as `Idempotency-Key` header (`/api/v1/orders`)
7. `track_order` — Live lifecycle status & progress events (`/api/v1/orders/{id}/tracking`)
8. `cancel_order` — Cancels eligible user-owned active orders and reconciles refunds (`/api/v1/orders/{id}/cancel`)

## Claude Desktop / Cursor / MCP Inspector Client Snippet

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8080/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_TWIGGY_BEARER_TOKEN>",
        "x-mcp-client": "claude-desktop"
      }
    }
  }
}
```

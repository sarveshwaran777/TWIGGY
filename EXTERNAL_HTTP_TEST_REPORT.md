# Twiggy Genie — Phase 4 External Multi-Process HTTP End-to-End Test Report

## 1. Test Topology (`eval/live_http_e2e.py`)
Rather than relying only on in-process ASGI `TestClient`, [eval/live_http_e2e.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/live_http_e2e.py) launched **four independent OS processes** communicating over real TCP loopback sockets (`httpx.Client(trust_env=False)`):
1. **FastAPI Backend**: `python -m uvicorn app.main:app --host 127.0.0.1 --port 58831`
2. **Remote Streamable HTTP MCP Server**: `node dist/index.js` (`http://127.0.0.1:58832/mcp`, pointing at live `:58831`)
3. **Next.js Production Web App**: `npm run start` (`http://127.0.0.1:58833`)
4. **Shared TCP RESP2 Cache/Rate-Limit Store**: `redis://127.0.0.1:58834/0`

*(Fresh run executed post-final edits; raw JSON archived at [eval/reports/live_http_e2e_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/live_http_e2e_report.json).)*

## 2. Live HTTP E2E Check Matrix (`10 / 10 Passed`)

| # | Flow Checked Over Live TCP HTTP | Result | Verified Details |
|---|---|---|---|
| 1 | `authentication_register_login_refresh` | **PASS** | User signup -> login -> token rotation (`POST /api/v1/auth/refresh`) -> prior Bearer `jti` immediately returns `401` |
| 2 | `restaurant_search_menu_redis_cache` | **PASS** | Real TCP RESP2 hit verification across search + menu (`cache_hits: 3`, `mode: redis_resp_socket`) |
| 3 | `allergy_shield_and_diet_blocks` | **PASS** | Peanut-allergic & veg profile blocks unsafe dishes (`BLOCKED` / `400`/`403` safety rejection) + closed restaurant block |
| 4 | `genie_multi_turn_chat` | **PASS** | Multi-turn NLP recommendation request returned `6` constraint-safe recommendations with explainable score cards |
| 5 | `checkout_payment_webhook_refund` | **PASS** | Cart add -> HMAC `preview_order` -> atomic `place_order` -> `local_sandbox` payment intent -> HMAC signed webhook `payment.captured` -> refund flow |
| 6 | `failed_payment_and_order_recovery` | **PASS** | Payment failure simulation -> autonomous failure classification (`PAYMENT_FAILURE`) -> safe replacement preview with `auto_placed: false` |
| 7 | `group_ordering_privacy_and_conflicts` | **PASS** | Multi-member group session -> private dietary/allergen profiles isolated per member -> conflict detection without silent constraint relaxation |
| 8 | `mcp_streamable_http_and_cart_sync` | **PASS** | Remote MCP `initialize` + `tools/list` (`8` mandatory `v1.0.0` tools) -> `add_to_cart` via MCP visible in REST `/api/v1/cart` + cross-user `403` `mcp-session-id` hijack block |
| 9 | `redis_unavailable_graceful_fallback` | **PASS** | Shut down TCP RESP2 socket server mid-flight -> API search & health continued `200 OK` via in-memory TTL fallback |
| 10 | `nextjs_live_http_routes` | **PASS** | Live `next start` SSR server returned `HTTP 200` on all 8 sampled App Router routes |

## 3. Additional Post-Edit Integration Suites Executed
- **MCP TypeScript Suite (`mcp-server/tests/mcp.test.ts`)**: **5 / 5 passed** (`tests 8.39s`) against spawned `uvicorn` server on `:8123`.
- **Frontend Component Suite (`frontend/src/tests/components.test.tsx`) + Production Build**: **3 / 3 Vitest checks passed** (`94ms`), **25 App Router routes compiled** (`next build`).
- **Live Demonstrations (`eval/run_demos.py`)**: **6 / 6 passed** (`DEMO_01`–`DEMO_06` verified in [eval/reports/demo_scenarios.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/demo_scenarios.json)).

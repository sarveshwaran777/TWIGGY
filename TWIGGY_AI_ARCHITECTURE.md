# TWIGGY AI — Architecture (`TWIGGY_AI_ARCHITECTURE.md`)

## System Dataflow

```
Customer (Voice / Text: English, Tamil, Tanglish, Hindi)
  -> Next.js 15 Frontend (`/twiggy`, `/genie`, Floating TwiggyOrb in `AppShell`)
       Hooks: `useTwiggy`, `useVoiceInput`, `useVoiceOutput`
       Components: `TwiggyAssistant`, `TwiggyOrb`, `AgentStatus`, `ChatMessages`, `ChatInput`, `VoiceButton`, `FoodCards`, `ApprovalCard`
  -> Twiggy AI Gateway (`POST /api/v1/agent/chat`, `POST /api/v1/agent/chat/stream`)
       Bearer JWT Auth (`get_current_user`), Rate Limiter, Correlation-ID Middleware
  -> Model Provider Abstraction (`backend/app/agent/providers/`)
       Primary: `OllamaProvider` -> `http://127.0.0.1:11434/api/chat` (`qwen3:4b` / `qwen3:8b`)
       Optional Cloud Fallback: `OpenAIResponsesProvider` (Responses API, gated by `TWIGGY_FALLBACK_PROVIDER=openai` + `TWIGGY_OPENAI_MAX_COST_USD`)
       Development Safe Fallback: `LocalToolPlannerProvider` (activates only when configured providers are unreachable)
  -> `TwiggyAgent` Orchestrator (`backend/app/agent/orchestrator.py`)
       Bounded Multi-Step Tool Loop (`TWIGGY_MAX_TOOL_CALLS=5`, duplicate-call suppression)
  -> Strict Allowlisted `AgentToolRegistry` (`backend/app/agent/registry.py`)
       Read-only tools: `search_restaurants`, `search_dishes`, `get_menu`, `check_availability`, `get_cart`, `recommend_food`, `prepare_checkout`, `track_order`, `get_group_order`
       Approval-gated mutation tool: `request_cart_update` (creates `PENDING` `AgentActionProposal`; never directly mutates `carts`/`cart_items` or places orders)
  -> Authoritative Business & Safety Layer
       Allergy Shield (`PASS` / `BLOCKED` / `UNKNOWN`), `catalog_service`, `cart_service`, `order_service` (Two-Stage HMAC Checkout), `group_ordering`, `recovery`, `preferences`
  -> Persistence (`PostgreSQL 16` / `SQLite WAL` + `Redis` / in-memory cache fallback)
```

## Architectural Boundaries
- All live menu items, prices, ETAs, availability, and orders originate strictly from verified SQLAlchemy services over the preserved 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`).
- Direct SQL, filesystem paths, payment card processing, and `place_order` are intentionally excluded from `AgentToolRegistry`.
- Untrusted restaurant descriptions are sanitized and wrapped via `wrap_untrusted_catalog_text` before any model exposure.

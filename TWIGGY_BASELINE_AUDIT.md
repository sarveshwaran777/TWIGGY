# TWIGGY AI — Repository Baseline Audit (`STEP 1`)

**Date:** 2026-12-27  
**Repository Root:** `c:\Users\sarveshwaran\Downloads\twiggy`  
**Audit Objective:** Verify every existing module, database model, Alembic revision, service entrypoint, MCP tool contract, frontend component, and local AI runtime availability before integrating the JARVIS-style `Twiggy AI` (`Qwen3 + Ollama + Approval Engine + Voice UI`) architecture without duplicating or breaking existing functionality.

---

## 1. Local AI & Infrastructure Runtime Audit (Observed)

| Component | Probe / Check Result | Actionable Handling |
|---|---|---|
| **Ollama CLI (`ollama --version`)** | Not installed in system `PATH` | Document installation (`ollama pull qwen3:4b`); wire real HTTP `OllamaProvider` (`POST /api/chat` on `TWIGGY_OLLAMA_URL=http://127.0.0.1:11434`) |
| **Ollama Server (`http://127.0.0.1:11434/api/tags`)** | `ConnectTimeout` (not running on local host) | Use safe fallback (`TWIGGY_FALLBACK_PROVIDER` / deterministic local tool-calling planner) strictly on defined transport/timeout errors; never fabricate Ollama availability |
| **OpenAI API (`OPENAI_API_KEY`)** | Unset in environment | Implement real optional OpenAI fallback adapter guarded by explicit config + timeout/cost policy |
| **Database (`backend/twiggy_genie.db`)** | SQLite WAL seeded (`120` restaurants, `3,000` dishes); Alembic head at `a1b2c3d4e5f6` | Preserve all existing tables & UUID `String(36)` PKs; add new tables via additive Alembic revision |
| **Verified Test Baseline** | Backend `42/42` passed (`eval` E4 `40/40`), MCP `5/5` passed, Frontend `4/4` passed (`26` App Router routes compiled) | Must remain `100%` passing across all phases |

---

## 2. Preserved Backend Modules & Exact Integration Points

### Authentication & Ownership (`backend/app/core/security.py`, `backend/app/models/auth.py`)
- **`User.id`**: `String(36)` UUID primary key (critical: new agent tables must use `ForeignKey("users.id")` with `String(36)` rather than `Integer`).
- **Dependency**: `get_current_user` in `app.core.security` resolves JWT (`sub`, `jti` checked against `auth_tokens.is_revoked`).
- **Profiles & Allergens**: `UserProfile` (`city`, `lat`, `lng`, `diet`, `default_budget`, `spice_tolerance`, `memory_enabled`), `UserAllergen`.

### Commerce & Safety Services (Authoritative Business Logic)
| Domain | File | Reusable Exact Functions | Integration Rule for Twiggy Agent |
|---|---|---|---|
| **Catalog Discovery** | `backend/app/services/catalog_service.py` | `search_restaurants(db, user, city, cuisine, search, min_rating, is_open, price_band, diet, exclude_allergens, max_price, max_eta, limit, offset)`, `get_restaurant_detail`, `get_restaurant_menu` | Read-only tool auto-executes; wraps untrusted restaurant descriptions safely |
| **Recommendations & Multilingual NLU** | `backend/app/innovations/food_intelligence.py` | `decompose_intent(...)`, `recommend_dishes(db, user, query_text, ...)` | Preserve & extend with Tamil (`ta-IN`) + Tanglish alongside English + Hindi |
| **Allergy Shield** | `backend/app/innovations/allergy_shield.py` | `evaluate_dish_safety(...)`, `evaluate_cart_safety(...)`, `evaluate_restaurant_open(restaurant)`, `get_user_restrictions(db, user)` | Authoritative hard safety gate (`PASS` / `BLOCKED` / `UNKNOWN`). Never overridden by LLM |
| **Cart Management** | `backend/app/services/cart_service.py` | `get_or_create_active_cart`, `build_cart_response(db, user, cart)`, `add_item_to_cart(db, user, CartAddItemRequest)`, `update_cart_item`, `delete_cart_item` | Mutations ONLY execute after explicit `AgentActionProposal` confirmation + fresh safety/price/availability recheck |
| **Checkout & Orders** | `backend/app/services/order_service.py` | `preview_order(db, user, OrderPreviewRequest)`, `place_order`, `list_user_orders`, `get_order_for_user`, `get_order_tracking`, `cancel_order_for_user` | `prepare_checkout` invokes `preview_order` read/preview; direct `place_order` / payments are NEVER exposed as unrestricted LLM tools |
| **Innovations & Recovery** | `backend/app/innovations/` | `preferences.py`, `group_ordering.py`, `recovery.py`, `substitution.py`, `price_optimizer.py`, `trust.py`, `multi_restaurant.py` | Reused directly by agent tools & preference memory synchronization |

### Existing MCP Server (`mcp-server/src/tools.ts`, `schemas.ts`)
- Exposes Streamable HTTP `/mcp` with all 8 audited mandatory tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, `tool_version: "1.0.0"`).
- **Preservation rule**: All 8 tools remain untouched and passing.

### Existing Genie Routes & Schema (`backend/app/models/agents_mcp.py`, `backend/app/routers/genie.py`)
- Existing `agent_sessions` and `agent_events` power `/api/v1/genie/*` and remain completely intact.
- New `/api/v1/agent/*` endpoints and dedicated tables (`agent_conversations`, `agent_messages`, `agent_action_proposals`, `user_food_preferences`) will sit additively alongside them.

---

## 3. Preserved Frontend Design & Integration Points

- **Framework**: Next.js 15 (`26` App Router routes including `/genie`, `/restaurants`, `/orders`, `/safety`, `/pilot`, `/admin`, `/evaluation`).
- **Shell**: `frontend/src/components/AppShell.tsx` wraps pages with left navigation, theme switcher, and right `CartPanel` backed by `AuthContext` (`refreshCart()`).
- **Voice UI Baseline**: `GenieWorkspace.tsx` currently includes browser `SpeechRecognition` / `speechSynthesis` for English/Hindi and SSE streaming (`/api/genie/chat/stream`).
- **Additive Integration Plan**: Build `frontend/src/hooks/{useTwiggy,useVoiceInput,useVoiceOutput}.ts` and `frontend/src/components/twiggy/{TwiggyOrb,TwiggyAssistant,ChatMessages,ChatInput,VoiceButton,FoodCards,ApprovalCard,AgentStatus}.tsx`, wire global floating `TwiggyOrb` + drawer inside `AppShell.tsx` (syncing live with `refreshCart()`), and support **Tamil (`ta-IN`), Tanglish, English (`en-IN`), and Hindi (`hi-IN`)**.

---

## 4. Planned Additive Modules & Alembic Migration Chain

- **Alembic Chain**: `760e19bb3330` -> `d7f8dc44fb9a` -> `5226d86df5fa` -> `a1b2c3d4e5f6` -> **`b2c3d4e5f6a7`** (`add_twiggy_agent_tables`).
- **New Tables**: `agent_conversations`, `agent_messages`, `agent_action_proposals`, `user_food_preferences` (all using `String(36)` UUID PKs matching `users.id`).
- **Data Migration Compatibility**: `scripts/migrate_sqlite_to_postgres.py` inspects `Base.metadata.sorted_tables`, so importing all new models into `app.models.__init__` automatically preserves SQLite <-> PostgreSQL parity.

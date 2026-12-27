# TWIGGY AI — Backend Agent Implementation (`TWIGGY_AGENT_IMPLEMENTATION.md`)

## Implemented Modules (`backend/app/agent/`)

- **`config.py`**: `TwiggyAgentSettings` (`agent_settings`) loading `TWIGGY_*` environment configuration.
- **`prompts.py`**: `TWIGGY_SYSTEM_PROMPT` enforcing tool grounding, Allergy Shield preservation, human confirmation gating, and prompt-injection isolation across English, Tamil, Tanglish, and Hindi.
- **`language.py`**: `to_locale_code`, `extract_tamil_language_signal`, `TAMIL_DISH_ALIASES`, and `clean_spoken_text` (`₹` -> `"rupees"` / `"ரூபாய்"` / `"रुपये"`).
- **`providers/base.py`**: `ModelProvider` protocol & `ProviderUnavailableError`.
- **`providers/ollama.py`**: `OllamaProvider` calling `POST /api/chat` (`stream: false`, `options: {temperature: 0.2}`) with tool schemas and health probing (`/api/tags`).
- **`providers/openai.py`**: `OpenAIResponsesProvider` using the official OpenAI Responses API (`AsyncOpenAI().responses.create`) with function-call schema translation and cost cap enforcement.
- **`providers/fallback.py`**: `LocalToolPlannerProvider` issuing valid Ollama-format `tool_calls` for local development/testing when Ollama is offline, keeping tool execution and proposal gates identical.
- **`tools/`**:
  - `restaurants.py`: `search_restaurants_tool`, `get_menu_tool`, `get_group_order_tool`
  - `dishes.py`: `search_dishes_tool`, `check_availability_tool`, `recommend_food_tool`
  - `cart.py`: `get_cart_tool`, `request_cart_update_tool`
  - `checkout.py`: `prepare_checkout_tool`
  - `orders.py`: `track_order_tool`
- **`registry.py`**: `AgentToolRegistry` with Pydantic argument models (`SearchRestaurantsArgs`, `SearchDishesArgs`, `GetMenuArgs`, `CheckAvailabilityArgs`, `RecommendFoodArgs`, `RequestCartUpdateArgs`, `PrepareCheckoutArgs`, `TrackOrderArgs`, `GetGroupOrderArgs`), strict allowlist validation, and asyncio timeout execution (`15s`).
- **`services/approvals.py`**: `create_cart_proposal`, `confirm_proposal`, `cancel_proposal`, `list_pending_proposals` with UUID ownership checks, `300s` TTL expiration, atomic `PENDING -> EXECUTING -> EXECUTED` compare-and-set transition, live price-drift detection, restaurant open check, Allergy Shield re-verification, and `AuditLog` entries.
- **`services/conversations.py`**, **`context.py`**, **`memory.py`**: Persistent conversation history, sanitized context building (including recent recommended `dish_id`s for ordinal resolution), and consent-based preference storage/deletion.
- **`orchestrator.py`**: `TwiggyAgent` multi-step tool loop (`MAX_TOOL_CALLS=5`) wired into `backend/app/routers/agent.py`.

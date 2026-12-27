# TWIGGY AI — Test & Validation Report (`TWIGGY_TEST_REPORT.md`)

All checks below executed after the final code edit cleanly without skipped or relaxed assertions.

---

## 1. Automated Verification Results

| Suite | Command | Result | Scope & Key Assertions Verified |
|---|---|---|---|
| **Backend `pytest`** | `python -m pytest -p no:cacheprovider -v --tb=short` | **48 / 48 passed** | Auth, Commerce, 10 Innovations, Security, PostgreSQL DDL + topological migration (`b2c3d4e5f6a7`), Redis, Pilot Merchants, Bilingual EN/HI Chat, **`test_twiggy_agent.py`**, **`test_twiggy_tools.py`**, **`test_twiggy_approval.py`**, **`test_twiggy_security.py`**, **`test_twiggy_voice.py`** |
| **40-Intent Evaluation (`E4`)** | `python run_eval.py` (`eval/`) | **40 / 40 (100.0%)** | `0` constraint, allergen, dietary, unauthorized-order, or confirmation-bypass violations; `2.85` avg tool calls; `31.2 ms` avg latency; `100.0%` recovery success |
| **MCP Server** | `npm test` (`mcp-server/`) | **5 / 5 passed** | All 8 Streamable HTTP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`), `tool_version: 1.0.0`, cross-user isolation |
| **Frontend `Vitest` & Build** | `npm test` & `npm run build` (`frontend/`) | **5 / 5 passed**, **27 routes compiled** | Safety/Diet badges, `GenieWorkspace` EN/HI voice controls, `TwiggyOrb`, `ApprovalCard`, `TwiggyAssistant` Tamil/Tanglish/English controls, `/twiggy` + floating drawer build |
| **Alembic Migration** | `python -m alembic upgrade head` | **Upgraded to `b2c3d4e5f6a7`** | Created `agent_conversations`, `agent_messages`, `agent_action_proposals`, `user_food_preferences`; offline PostgreSQL `--sql` compilation test passed |

---

## 2. Provider & Runtime Capability Disclosures

- **Ollama / Qwen3 (`qwen3:4b`)**: On this Windows host, the `ollama` CLI binary was not present in `PATH` and port `11434` had no live daemon running (`ConnectTimeout` outside sandbox / `400` from sandbox local-IP egress block).
- **Verified Code Paths**:
  - Mocked Ollama two-step `qwen3:4b` HTTP tool calling (`MockHealthyOllama`) passed inside `test_ollama_provider_tool_calling_and_controlled_fallback`.
  - Transport/unavailability failover (`ProviderUnavailableError` -> OpenAI Responses fallback & local planner fallback) passed inside `test_twiggy_agent.py`.
  - Real end-to-end tool execution, human approval confirm/cancel/replay/expiry/price-drift checks, Tamil/Tanglish/Hindi/English NLU, and SSE streaming passed deterministically against the live seeded database (`120` restaurants, `3,000` dishes).

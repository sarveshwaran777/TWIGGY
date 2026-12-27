# TWIGGY AI — Model Configuration (`TWIGGY_MODEL_CONFIGURATION.md`)

## Environment Variables (`backend/.env.example`, `.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `TWIGGY_PROVIDER` | `ollama` | Primary provider (`ollama`, `openai`, `local`) |
| `TWIGGY_FALLBACK_PROVIDER` | `none` | Fallback on `ProviderUnavailableError` (`none`, `openai`, `local`) |
| `TWIGGY_MODEL` | `qwen3:4b` | Local Ollama reasoning/tool-calling model (`qwen3:4b` recommended first; evaluate `qwen3:8b` if RAM allows) |
| `TWIGGY_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama HTTP daemon endpoint |
| `TWIGGY_OPENAI_MODEL` | `gpt-4o-mini` | Optional OpenAI Responses API fallback model |
| `OPENAI_API_KEY` | `(unset)` | Secret key for optional cloud fallback; never commit |
| `TWIGGY_OPENAI_MAX_COST_USD` | `0.25` | Single-turn cost safety cap for OpenAI fallback |
| `TWIGGY_MAX_TOOL_CALLS` | `5` | Maximum bounded tool-calling loop iterations per user turn |
| `TWIGGY_TIMEOUT` | `60` | Model HTTP timeout in seconds |
| `TWIGGY_HISTORY_LIMIT` | `20` | Bounded trailing conversation history turns passed as context |
| `TWIGGY_MEMORY_ENABLED` | `true` | Enables consented preference loading in agent context |
| `TWIGGY_VOICE_ENABLED` | `true` | Enables spoken TTS voice synthesis in the frontend |
| `TWIGGY_DEFAULT_LANGUAGE` | `en-IN` | Default speech/response locale (`en-IN`, `ta-IN`, `hi-IN`) |

## Enabling Local Qwen3 via Ollama
1. Install Ollama from `https://ollama.com/` on your local machine.
2. Pull the initial 4B model: `ollama pull qwen3:4b` (or `ollama pull qwen3:8b` on higher-memory hardware).
3. Ensure `ollama serve` is listening on `127.0.0.1:11434`.
4. Verify live readiness via `GET /api/v1/agent/health` (`ollama.available: true`).
5. **Current Host Disclosure**: During local automated verification on this machine, `ollama` CLI was not installed in `PATH` and port `11434` was unreachable; `OllamaProvider` fallback behavior and full OpenAI/Ollama tool-call schemas are verified through real async HTTP adapters and mocked tool-calling tests in `backend/tests/test_twiggy_agent.py`.

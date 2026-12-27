# TWIGGY AI — Deployment Guide (`TWIGGY_DEPLOYMENT_GUIDE.md`)

## Local Development Deployment (Zero API Cost)
1. **Database Migration**:
   ```powershell
   cd backend
   python -m alembic upgrade head
   ```
2. **Optional Local Qwen3 Model via Ollama**:
   ```powershell
   ollama pull qwen3:4b
   ollama serve
   ```
   Set in `.env`: `TWIGGY_PROVIDER=ollama`, `TWIGGY_MODEL=qwen3:4b`, `TWIGGY_OLLAMA_URL=http://127.0.0.1:11434`.
   *(When local Ollama is offline during development, `LocalToolPlannerProvider` provides deterministic verified tool calling without crashing the assistant.)*
3. **Optional OpenAI Cloud Fallback**:
   Set `TWIGGY_FALLBACK_PROVIDER=openai`, `TWIGGY_OPENAI_MODEL=gpt-4o-mini`, `TWIGGY_OPENAI_MAX_COST_USD=0.25`, and `OPENAI_API_KEY` via secret management (never commit real keys).
4. **Start All Services**:
   - Backend (`FastAPI`): `cd backend ; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
   - MCP Server (`Streamable HTTP`): `cd mcp-server ; node dist/index.js` (`:8080/mcp`)
   - Frontend (`Next.js`): `cd frontend ; npm run start` (`:3000` -> `/twiggy`, `/genie`, floating `TwiggyOrb`)

## Production & Staging Guidance
- Keep Ollama/vLLM inference behind private VPC/internal networking — do not expose port `11434` directly to the public internet.
- Separate Postgres + Redis container capacity from GPU/CPU inference nodes; monitor `/api/v1/agent/health`, token usage, cost caps, and confirmation failure metrics continuously.
- Run with HTTPS termination via Nginx (`deploy/nginx/nginx.conf`), strong `JWT_SECRET` and `CONFIRMATION_HMAC_SECRET`, and automated PostgreSQL backups (`scripts/backup_db.py`).

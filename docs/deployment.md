# Twiggy Genie — Production Deployment Guide

## 1. Local Docker Compose (PostgreSQL + pgvector + Redis + Backend + MCP + Frontend)

1. Copy `.env.example` to `.env` and set strong random secrets for `JWT_SECRET` and `CONFIRMATION_HMAC_SECRET`.
2. Start all services:
   ```bash
   docker compose up --build -d
   ```
3. Verify services:
   - Frontend: `http://localhost:3000`
   - FastAPI Docs & Health: `http://localhost:8000/docs` and `http://localhost:8000/api/health`
   - Remote Streamable HTTP MCP Endpoint: `http://localhost:8080/mcp` (`GET http://localhost:8080/health`)

## 2. Cloud Deployment Architecture

- **Frontend (`frontend/`) -> Vercel**:
  - Root Directory: `frontend`
  - Build Command: `npm run build` (`vercel.json` included)
  - Environment Variables:
    - `NEXT_PUBLIC_API_URL=https://api.your-domain.com`
    - `NEXT_PUBLIC_MCP_URL=https://mcp.your-domain.com/mcp`
- **Database -> Managed PostgreSQL (with `pgvector`)**:
  - Run `alembic upgrade head` and `python -m app.seed.importer` once against `DATABASE_URL`.
- **Cache & SSE Pub/Sub -> Managed Redis**:
  - Configure `REDIS_URL=rediss://...` for horizontal multi-worker SSE synchronization.
- **Backend (`backend/`) -> Persistent Container Host (Railway / Render / Fly.io / Cloud Run min-instances=1)**:
  - Runs `uvicorn app.main:app --host 0.0.0.0 --port 8000` with persistent background simulator worker.
- **Remote MCP Server (`mcp-server/`) -> Public HTTPS Persistent Service**:
  - Exposes `/mcp` over HTTPS so ChatGPT, Claude Desktop, Cursor, and MCP Inspector can connect directly using `Authorization: Bearer <token>`.
  - Set `BACKEND_URL` to the backend's private or HTTPS URL.

## 3. Standalone Windows / Local Development Commands

```powershell
# 1. Database Migration & Idempotent Seeding (from backend/)
alembic upgrade head
python -m app.seed.importer

# 2. Start Backend API + Simulator (from backend/)
uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Start Remote MCP Server (from mcp-server/)
npm run build
npm start

# 4. Start Frontend (from frontend/)
npm run build
npm start
```

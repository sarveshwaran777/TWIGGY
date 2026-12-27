from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from app.agent.config import agent_settings
from app.agent.health import run_startup_ai_health_check
from app.cache import cache_bus
from app.config import settings
from app.core.middleware import ProductionSecurityAndObservabilityMiddleware
from app.core.observability import metrics_registry
from app.database import SessionLocal, db_health_check
from app.logging_config import configure_logging
from app.models.catalog import Restaurant
from app.routers.admin import router as admin_router
from app.routers.agent import router as agent_router
from app.routers.auth import router as auth_router
from app.routers.commerce import router as commerce_router
from app.routers.genie import router as genie_router
from app.routers.integrations import router as integrations_router
from app.routers.intelligence import router as intelligence_router
from app.routers.mcp_bridge import router as mcp_bridge_router
from app.routers.pilot import router as pilot_router
from app.services.simulator import simulator_worker


configure_logging(settings.LOG_LEVEL)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_runtime_secrets()
    await cache_bus.init()
    simulator_worker.start()
    _app.state.ai_startup_health = await run_startup_ai_health_check(app_env=settings.APP_ENV)
    try:
        yield
    finally:
        await simulator_worker.stop()
        await cache_bus.close()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="The Intelligence Layer for AI-Native Food Commerce (v2 Production API).",
    lifespan=lifespan,
)

app.add_middleware(ProductionSecurityAndObservabilityMiddleware)


@app.exception_handler(SQLAlchemyTimeoutError)
async def handle_db_pool_overload(request: Request, _exc: SQLAlchemyTimeoutError):
    metrics_registry.inc_overload_rejection()
    corr_id = request.headers.get("x-correlation-id", "")
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database connection pool saturated — graceful backpressure response. Retry shortly.",
            "retry_after": 2,
            "correlation_id": corr_id,
        },
        headers={"Retry-After": "2"},
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Correlation-ID", "X-RateLimit-Remaining"],
)

for router in [
    auth_router,
    commerce_router,
    intelligence_router,
    genie_router,
    agent_router,
    admin_router,
    mcp_bridge_router,
    integrations_router,
    pilot_router,
]:
    app.include_router(router, prefix="/api")
    app.include_router(router, prefix="/api/v1")


@app.get("/api/health")
@app.get("/api/v1/health")
def health_check(request: Request) -> dict:
    ai_startup = getattr(request.app.state, "ai_startup_health", None) or {}
    eff_provider = agent_settings.effective_ai_provider()
    return {
        "status": "ok",
        "service": "twiggy-genie-backend",
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
        "database": db_health_check(),
        "cache": cache_bus.stats(),
        "cache_mode": cache_bus.mode(),
        "payment_provider": settings.PAYMENT_PROVIDER,
        "ai_provider": eff_provider,
        "ai_startup": {
            "status": ai_startup.get("status", "unknown"),
            "provider": ai_startup.get("ai_provider", eff_provider),
            "model": ai_startup.get("model"),
            "model_available": ai_startup.get("model_available", False),
            "misconfigured_loopback": ai_startup.get("misconfigured_loopback", False),
        },
        "llm_mode": (
            eff_provider
            if eff_provider in {"gemini", "openai", "ollama"}
            else (
                "openai"
                if settings.OPENAI_API_KEY
                else ("gemini" if settings.GEMINI_API_KEY else "deterministic_local")
            )
        ),
    }


@app.get("/api/health/live")
@app.get("/api/v1/health/live")
def liveness_check() -> dict:
    return {"status": "alive"}


@app.get("/api/health/ready")
@app.get("/api/v1/health/ready")
def readiness_check(request: Request):
    db_status = db_health_check()
    if db_status.get("status") != "ok":
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": db_status})
    db = SessionLocal()
    try:
        rest_count = db.query(Restaurant).count()
    finally:
        db.close()
    if rest_count == 0:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "Catalog dataset not seeded"},
        )
    ai_startup = getattr(request.app.state, "ai_startup_health", None) or {}
    return {
        "status": "ready",
        "restaurants_seeded": rest_count,
        "cache_mode": cache_bus.mode(),
        "ai_provider": ai_startup.get("ai_provider", agent_settings.effective_ai_provider()),
        "ai_status": ai_startup.get("status", "unknown"),
    }

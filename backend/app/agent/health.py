from __future__ import annotations

import logging
from typing import Any, Dict

from app.agent.config import agent_settings
from app.agent.mcp_client import mcp_client
from app.agent.providers.gemini import GeminiProvider
from app.agent.providers.ollama import OllamaProvider
from app.agent.providers.openai import OpenAIResponsesProvider


logger = logging.getLogger(__name__)


async def collect_agent_health(
    include_mcp: bool = True,
    app_env: str | None = None,
) -> Dict[str, Any]:
    """Verify active AI provider connectivity and model availability without leaking secrets."""
    resolved_env = app_env
    if resolved_env is None:
        from app.config import settings

        resolved_env = settings.APP_ENV

    effective_provider = agent_settings.effective_ai_provider()
    misconfigured_loopback = agent_settings.is_production_ollama_loopback(resolved_env)

    mcp_hc = await mcp_client.check_health() if include_mcp else {"available": False, "latency_ms": 0.0}
    mcp_block = {
        "available": mcp_hc["available"],
        "read_only_tools": (
            ["search_restaurants", "get_menu", "view_cart"]
            if agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED and agent_settings.PHASE_E_CONTROLLED_CART_ENABLED
            else (["search_restaurants", "get_menu"] if agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED else [])
        ),
        "controlled_cart_tools": (
            ["propose_cart_change"] if agent_settings.PHASE_E_CONTROLLED_CART_ENABLED else []
        ),
        "latency_ms": mcp_hc["latency_ms"],
    }

    if effective_provider == "gemini":
        chat_model = (agent_settings.GEMINI_MODEL or "gemini-3.1-flash-lite-preview").strip()
        tool_model = (agent_settings.GEMINI_TOOL_MODEL or chat_model).strip()
        ghc = await GeminiProvider(model=chat_model).check_health()
        tool_hc = ghc if tool_model == chat_model else await GeminiProvider(model=tool_model).check_health()
        return {
            "status": "ok" if ghc["gemini_available"] and ghc["model_available"] else "degraded",
            "ai_provider": "gemini",
            "model": chat_model,
            "model_name": chat_model,
            "chat_model": chat_model,
            "tool_model": tool_model,
            "misconfigured_loopback": False,
            "phase_c_tools_enabled": agent_settings.PHASE_C_TOOLS_ENABLED,
            "phase_d_read_only_tools_enabled": agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED,
            "phase_d1_fast_path_enabled": agent_settings.PHASE_D1_FAST_PATH_ENABLED,
            "phase_d2_hardening_enabled": agent_settings.PHASE_D2_HARDENING_ENABLED,
            "phase_e_controlled_cart_enabled": agent_settings.PHASE_E_CONTROLLED_CART_ENABLED,
            "ollama_available": False,
            "gemini_available": ghc["gemini_available"],
            "model_available": ghc["model_available"],
            "chat_model_available": ghc["model_available"],
            "tool_model_available": tool_hc["model_available"],
            "mcp_available": mcp_hc["available"],
            "fallback_enabled": agent_settings.AI_FALLBACK_ENABLED,
            "think_enabled": False,
            "gemini": {
                "available": ghc["gemini_available"],
                "configured": ghc.get("configured", False),
                "model_available": ghc["model_available"],
                "latency_ms": ghc["latency_ms"],
            },
            "ollama": {
                "available": False,
                "model_available": False,
                "chat_model_available": False,
                "tool_model_available": False,
                "latency_ms": 0.0,
            },
            "mcp": mcp_block,
        }

    if effective_provider == "openai":
        openai_model = (agent_settings.TWIGGY_OPENAI_MODEL or "gpt-4o-mini").strip()
        ohc = await OpenAIResponsesProvider(model=openai_model).check_health()
        return {
            "status": "ok" if ohc["openai_available"] and ohc["model_available"] else "degraded",
            "ai_provider": "openai",
            "model": openai_model,
            "model_name": openai_model,
            "chat_model": openai_model,
            "tool_model": openai_model,
            "misconfigured_loopback": False,
            "phase_c_tools_enabled": agent_settings.PHASE_C_TOOLS_ENABLED,
            "phase_d_read_only_tools_enabled": agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED,
            "phase_d1_fast_path_enabled": agent_settings.PHASE_D1_FAST_PATH_ENABLED,
            "phase_d2_hardening_enabled": agent_settings.PHASE_D2_HARDENING_ENABLED,
            "phase_e_controlled_cart_enabled": agent_settings.PHASE_E_CONTROLLED_CART_ENABLED,
            "ollama_available": False,
            "openai_available": ohc["openai_available"],
            "model_available": ohc["model_available"],
            "chat_model_available": ohc["model_available"],
            "tool_model_available": ohc["model_available"],
            "mcp_available": mcp_hc["available"],
            "fallback_enabled": agent_settings.AI_FALLBACK_ENABLED,
            "think_enabled": False,
            "openai": {
                "available": ohc["openai_available"],
                "configured": ohc.get("configured", False),
                "model_available": ohc["model_available"],
                "latency_ms": ohc["latency_ms"],
            },
            "ollama": {
                "available": False,
                "model_available": False,
                "chat_model_available": False,
                "tool_model_available": False,
                "latency_ms": 0.0,
            },
            "mcp": mcp_block,
        }

    ollama = OllamaProvider()
    hc = await ollama.check_health()
    chat_model = (agent_settings.OLLAMA_CHAT_MODEL or agent_settings.OLLAMA_MODEL).strip()
    tool_model = (agent_settings.OLLAMA_TOOL_MODEL or agent_settings.OLLAMA_MODEL).strip()
    chat_hc = hc if chat_model == agent_settings.OLLAMA_MODEL else await OllamaProvider(model=chat_model).check_health()
    tool_hc = (
        hc
        if tool_model == agent_settings.OLLAMA_MODEL
        else (chat_hc if tool_model == chat_model else await OllamaProvider(model=tool_model).check_health())
    )
    return {
        "status": "ok" if hc["ollama_available"] and chat_hc["model_available"] else "degraded",
        "ai_provider": agent_settings.AI_PROVIDER,
        "model": agent_settings.OLLAMA_MODEL,
        "model_name": agent_settings.OLLAMA_MODEL,
        "chat_model": chat_model,
        "tool_model": tool_model,
        "misconfigured_loopback": misconfigured_loopback,
        **(
            {
                "config_warning": (
                    "OLLAMA_BASE_URL points to loopback in production; configure a reachable remote OLLAMA_BASE_URL or switch AI_PROVIDER=gemini / openai."
                )
            }
            if misconfigured_loopback
            else {}
        ),
        "phase_c_tools_enabled": agent_settings.PHASE_C_TOOLS_ENABLED,
        "phase_d_read_only_tools_enabled": agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED,
        "phase_d1_fast_path_enabled": agent_settings.PHASE_D1_FAST_PATH_ENABLED,
        "phase_d2_hardening_enabled": agent_settings.PHASE_D2_HARDENING_ENABLED,
        "phase_e_controlled_cart_enabled": agent_settings.PHASE_E_CONTROLLED_CART_ENABLED,
        "ollama_available": hc["ollama_available"],
        "model_available": hc["model_available"],
        "chat_model_available": chat_hc["model_available"],
        "tool_model_available": tool_hc["model_available"],
        "mcp_available": mcp_hc["available"],
        "fallback_enabled": agent_settings.AI_FALLBACK_ENABLED,
        "think_enabled": agent_settings.OLLAMA_THINK,
        "ollama": {
            "available": hc["ollama_available"],
            "model_available": hc["model_available"],
            "chat_model_available": chat_hc["model_available"],
            "tool_model_available": tool_hc["model_available"],
            "latency_ms": hc["latency_ms"],
        },
        "mcp": mcp_block,
    }


async def run_startup_ai_health_check(app_env: str | None = None) -> Dict[str, Any]:
    """Run non-fatal startup AI verification so server logs immediately reveal connectivity or misconfig."""
    try:
        report = await collect_agent_health(include_mcp=False, app_env=app_env)
    except Exception as exc:
        logger.warning("AI startup health check raised %s", type(exc).__name__)
        return {
            "status": "degraded",
            "ai_provider": agent_settings.effective_ai_provider(),
            "model": agent_settings.OLLAMA_MODEL,
            "model_available": False,
            "misconfigured_loopback": agent_settings.is_production_ollama_loopback(app_env or ""),
        }

    if report.get("misconfigured_loopback"):
        logger.error(
            "Startup AI check failed: AI_PROVIDER=ollama uses loopback URL inside production. "
            "Set a reachable remote OLLAMA_BASE_URL or switch AI_PROVIDER=gemini / openai."
        )
    elif report.get("status") != "ok":
        logger.warning(
            "Startup AI check degraded: provider=%s model=%s model_available=%s",
            report.get("ai_provider"),
            report.get("model"),
            report.get("model_available"),
        )
    else:
        logger.info(
            "Startup AI check passed: provider=%s model=%s",
            report.get("ai_provider"),
            report.get("model"),
        )
    return report

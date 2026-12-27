from __future__ import annotations

import json
import re

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.agent.mcp_client import McpAuthError, McpClientError, McpUnavailableError, mcp_client
from app.agent.memory import (
    delete_user_food_preferences,
    get_user_food_preferences,
    update_user_food_preferences,
)
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.base import (
    ModelNotFoundError,
    ProviderBusyError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.agent.providers.gemini import GeminiProvider
from app.agent.providers.ollama import OllamaProvider
from app.agent.schemas import (
    AgentActionDecisionResponse,
    AgentChatRequest,
    AgentChatResponse,
    UserFoodPreferencesOut,
    UserFoodPreferencesUpdate,
)
from app.agent.services.approvals import cancel_proposal, confirm_proposal
from app.agent.services.conversations import (
    delete_conversation,
    get_conversation_detail,
    list_user_conversations,
)
from app.core.security import bearer_scheme, get_current_user
from app.database import get_db
from app.models.agent import AgentConversation
from app.models.auth import User


router = APIRouter(prefix="/agent", tags=["twiggy-ai-agent"])


@router.get("/health")
async def agent_health() -> dict:
    """Report provider readiness without exposing internal service URLs, secrets, or local model inventories."""
    effective_provider = agent_settings.effective_ai_provider()
    mcp_hc = await mcp_client.check_health()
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
        gemini = GeminiProvider(model=chat_model)
        ghc = await gemini.check_health()
        tool_hc = ghc if tool_model == chat_model else await GeminiProvider(model=tool_model).check_health()
        return {
            "status": "ok" if ghc["gemini_available"] and ghc["model_available"] else "degraded",
            "ai_provider": "gemini",
            "model": chat_model,
            "model_name": chat_model,
            "chat_model": chat_model,
            "tool_model": tool_model,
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

    ollama = OllamaProvider()
    hc = await ollama.check_health()
    chat_model = (agent_settings.OLLAMA_CHAT_MODEL or agent_settings.OLLAMA_MODEL).strip()
    tool_model = (agent_settings.OLLAMA_TOOL_MODEL or agent_settings.OLLAMA_MODEL).strip()
    chat_hc = hc if chat_model == agent_settings.OLLAMA_MODEL else await OllamaProvider(model=chat_model).check_health()
    tool_hc = hc if tool_model == agent_settings.OLLAMA_MODEL else (
        chat_hc if tool_model == chat_model else await OllamaProvider(model=tool_model).check_health()
    )
    return {
        "status": "ok" if hc["ollama_available"] and chat_hc["model_available"] else "degraded",
        "ai_provider": agent_settings.AI_PROVIDER,
        "model": agent_settings.OLLAMA_MODEL,
        "model_name": agent_settings.OLLAMA_MODEL,
        "chat_model": chat_model,
        "tool_model": tool_model,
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


def _sanitize_error_detail(exc: Exception) -> str:
    msg = re.sub(r"https?://[^\s'\"]+", "[internal-service-endpoint]", str(exc))
    msg = msg.replace("11434", "[port]").replace("8080", "[port]")
    return msg


def _stream_agent_response(
    req: AgentChatRequest, user: User, db: Session, auth_token: Optional[str] = None
) -> StreamingResponse:
    if req.conversation_id:
        conv = db.get(AgentConversation, req.conversation_id)
        if not conv or conv.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    async def event_stream():
        try:
            async for event_name, payload in twiggy_agent.run_stream(
                db=db,
                user=user,
                message=req.message,
                conversation_id=req.conversation_id,
                requested_language=req.language,
                auth_token=auth_token,
            ):
                yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        except HTTPException as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': exc.status_code, 'detail': str(exc.detail)})}\n\n"
            )
        except McpAuthError as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 401, 'error_type': 'mcp_unauthorized', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )
        except ModelNotFoundError as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 503, 'error_type': 'model_unavailable', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )
        except ProviderResponseError as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 502, 'error_type': 'provider_response_error', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )
        except ProviderBusyError as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 503, 'error_type': 'provider_busy', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )
        except ProviderTimeoutError as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 503, 'error_type': 'provider_timeout', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )
        except (ProviderUnavailableError, McpUnavailableError, McpClientError) as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'status_code': 503, 'error_type': 'provider_unavailable', 'detail': _sanitize_error_detail(exc)})}\n\n"
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat", response_model=None, responses={200: {"model": AgentChatResponse}})
async def agent_chat(
    req: AgentChatRequest,
    user: User = Depends(get_current_user),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    token = credentials.credentials if credentials else None
    if req.stream:
        return _stream_agent_response(req, user, db, auth_token=token)
    try:
        return await twiggy_agent.run(
            db=db,
            user=user,
            message=req.message,
            conversation_id=req.conversation_id,
            requested_language=req.language,
            auth_token=token,
        )
    except McpAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"MCP authentication failed ({_sanitize_error_detail(exc)}).",
        ) from exc
    except ModelNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Configured AI model is currently unavailable ({_sanitize_error_detail(exc)}). Existing restaurant search, cart, and checkout remain available.",
        ) from exc
    except ProviderResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI assistant returned an invalid response ({_sanitize_error_detail(exc)}).",
        ) from exc
    except ProviderBusyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI assistant is currently busy ({_sanitize_error_detail(exc)}). Existing restaurant search, cart, and checkout remain available.",
            headers={"Retry-After": "5"},
        ) from exc
    except ProviderTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI assistant timed out ({_sanitize_error_detail(exc)}). Existing restaurant search, cart, and checkout remain available.",
            headers={"Retry-After": "5"},
        ) from exc
    except (ProviderUnavailableError, McpClientError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI assistant or MCP catalog service is currently unavailable ({_sanitize_error_detail(exc)}). Existing restaurant search, cart, and checkout remain available.",
        ) from exc


@router.post("/chat/stream")
async def agent_chat_stream(
    req: AgentChatRequest,
    user: User = Depends(get_current_user),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    token = credentials.credentials if credentials else None
    return _stream_agent_response(req, user, db, auth_token=token)


@router.get("/conversations")
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_user_conversations(db, user)


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_conversation_detail(db, user, conversation_id)


@router.delete("/conversations/{conversation_id}")
def remove_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return delete_conversation(db, user, conversation_id)


@router.post("/actions/{proposal_id}/confirm", response_model=AgentActionDecisionResponse)
def confirm_action_proposal(
    proposal_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return confirm_proposal(db, user, proposal_id)


@router.post("/actions/{proposal_id}/cancel", response_model=AgentActionDecisionResponse)
def cancel_action_proposal(
    proposal_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return cancel_proposal(db, user, proposal_id)


@router.get("/preferences", response_model=UserFoodPreferencesOut)
def read_agent_preferences(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_user_food_preferences(db, user)


@router.patch("/preferences", response_model=UserFoodPreferencesOut)
def write_agent_preferences(
    req: UserFoodPreferencesUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_user_food_preferences(
        db=db,
        user=user,
        consent_given=req.consent_given,
        preferences=req.preferences,
        preferred_language=req.preferred_language,
    )


@router.delete("/preferences")
def erase_agent_preferences(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return delete_user_food_preferences(db, user)

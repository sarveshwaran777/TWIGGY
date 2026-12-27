from __future__ import annotations

import asyncio
import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.orchestrator import genie_orchestrator
from app.cache import cache_bus
from app.core.security import get_current_user
from app.database import get_db
from app.models.agents_mcp import AgentEvent, AgentSession
from app.models.auth import User


router = APIRouter(prefix="/genie", tags=["genie-ai"])


class GenieChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: Optional[str] = None
    confirmation_id: Optional[str] = None
    approved: bool = False
    high_value_approved: bool = False
    ablation_mode: str = Field(default="full")
    preferred_language: Literal["auto", "en", "hi"] = Field(default="auto")


@router.post("/chat")
async def genie_chat(
    req: GenieChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return await genie_orchestrator.handle_turn(
        db=db,
        user=user,
        message=req.message,
        session_id=req.session_id,
        confirmation_id=req.confirmation_id,
        approved=req.approved,
        high_value_approved=req.high_value_approved,
        ablation_mode=req.ablation_mode,
        preferred_language=req.preferred_language,
    )


@router.post("/chat/stream")
async def genie_chat_stream(
    req: GenieChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Immediate ChatGPT/Gemini-style SSE streaming endpoint with progressive stage updates, voice_chunk, and word-group tokens."""

    async def stream_response():
        yield (
            f"event: status\n"
            f"data: {json.dumps({'stage': 'analyzing', 'text': 'Understanding constraints & Allergy Shield...'})}\n\n"
        )
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()

        async def _cb(ev_name: str, payload: dict) -> None:
            await queue.put((ev_name, payload))

        task = asyncio.create_task(
            genie_orchestrator.handle_turn(
                db=db,
                user=user,
                message=req.message,
                session_id=req.session_id,
                confirmation_id=req.confirmation_id,
                approved=req.approved,
                high_value_approved=req.high_value_approved,
                ablation_mode=req.ablation_mode,
                preferred_language=req.preferred_language,
                stream_callback=_cb,
            )
        )

        while not task.done():
            try:
                ev_name, payload = await asyncio.wait_for(queue.get(), timeout=0.05)
                yield f"event: {ev_name}\ndata: {json.dumps(payload)}\n\n"
            except asyncio.TimeoutError:
                continue

        while not queue.empty():
            ev_name, payload = queue.get_nowait()
            yield f"event: {ev_name}\ndata: {json.dumps(payload)}\n\n"

        result = await task
        yield (
            f"event: meta\n"
            f"data: {json.dumps({'session_id': result['session_id'], 'language': result.get('language', 'en'), 'latency_ms': result.get('latency_ms', 0)})}\n\n"
        )
        voice_summary = result.get("voice_summary") or result.get("reply", "")
        if voice_summary:
            yield f"event: voice_chunk\ndata: {json.dumps({'text': voice_summary, 'language': result.get('language', 'en')})}\n\n"

        # Stream reply tokens immediately in crisp word-group chunks for natural ChatGPT/Gemini typing
        reply_text = result.get("reply", "")
        tokens = reply_text.split(" ")
        chunk_size = 5
        for idx in range(0, len(tokens), chunk_size):
            piece = " ".join(tokens[idx : idx + chunk_size])
            if idx + chunk_size < len(tokens):
                piece += " "
            yield f"event: token\ndata: {json.dumps({'delta': piece})}\n\n"
            await asyncio.sleep(0)

        yield f"event: final\ndata: {json.dumps(result)}\n\n"

    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/sessions")
def list_genie_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = (
        db.query(AgentSession)
        .filter(AgentSession.user_id == user.id)
        .order_by(AgentSession.updated_at.desc())
        .limit(40)
        .all()
    )
    return [
        {
            "id": s.id,
            "title": s.title,
            "channel": s.channel,
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(),
        }
        for s in rows
    ]


@router.get("/sessions/{session_id}")
def get_genie_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sess = db.get(AgentSession, session_id)
    if not sess or sess.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Genie session not found")
    events = (
        db.query(AgentEvent)
        .filter(AgentEvent.session_id == sess.id)
        .order_by(AgentEvent.created_at.asc())
        .all()
    )
    return {
        "id": sess.id,
        "title": sess.title,
        "channel": sess.channel,
        "context_state": sess.context_state,
        "events": [
            {
                "id": e.id,
                "role": e.role,
                "agent_name": e.agent_name,
                "content": e.content,
                "structured_payload": e.structured_payload,
                "latency_ms": e.latency_ms,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


@router.get("/stream/{session_id}")
async def genie_stream(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sess = db.get(AgentSession, session_id)
    if not sess or sess.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Genie session not found")

    channel = f"genie:{session_id}"
    queue = cache_bus.subscribe(channel)

    async def event_generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'session_id': session_id})}\n\n"
            for _ in range(120):
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {item['type']}\ndata: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'ok': True})}\n\n"
        finally:
            cache_bus.unsubscribe(channel, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")

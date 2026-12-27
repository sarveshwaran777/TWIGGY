from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.database import locked_transaction
from app.models.agent import AgentConversation, AgentMessage
from app.models.auth import User


def get_or_create_conversation(
    db: Session,
    user: User,
    conversation_id: Optional[str] = None,
    title_hint: str = "Twiggy Chat",
    language: str = "en-IN",
) -> AgentConversation:
    if conversation_id:
        conv = db.get(AgentConversation, conversation_id)
        if not conv or conv.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
        return conv

    conv = AgentConversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=(title_hint or "Twiggy Chat")[:120],
        language=language,
    )
    with locked_transaction(db):
        db.add(conv)
        db.commit()
        db.refresh(conv)
    return conv


def append_message(
    db: Session,
    conversation: AgentConversation,
    role: str,
    content: str,
    language: str = "en-IN",
    tool_calls: Optional[List[Dict[str, Any]]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> AgentMessage:
    msg = AgentMessage(
        id=str(uuid.uuid4()),
        conversation_id=conversation.id,
        role=role,
        content=content,
        language=language,
        tool_calls_json=tool_calls or [],
        metadata_json=metadata or {},
    )
    with locked_transaction(db):
        db.add(msg)
        conversation.language = language
        conversation.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(msg)
    return msg


def get_conversation_detail(db: Session, user: User, conversation_id: str) -> Dict[str, Any]:
    conv = db.get(AgentConversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    msgs = (
        db.query(AgentMessage)
        .filter(AgentMessage.conversation_id == conv.id)
        .order_by(AgentMessage.created_at.asc())
        .all()
    )
    return {
        "id": conv.id,
        "title": conv.title,
        "language": conv.language,
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "language": m.language,
                "tool_calls": m.tool_calls_json,
                "metadata": m.metadata_json,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs[-agent_settings.TWIGGY_HISTORY_LIMIT :]
        ],
    }


def list_user_conversations(db: Session, user: User) -> List[Dict[str, Any]]:
    rows = (
        db.query(AgentConversation)
        .filter(AgentConversation.user_id == user.id)
        .order_by(AgentConversation.updated_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "id": r.id,
            "title": r.title,
            "language": r.language,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


def delete_conversation(db: Session, user: User, conversation_id: str) -> Dict[str, Any]:
    conv = db.get(AgentConversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    with locked_transaction(db):
        db.delete(conv)
        db.commit()
    return {"deleted": True, "conversation_id": conversation_id}

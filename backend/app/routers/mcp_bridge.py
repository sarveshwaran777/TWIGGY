from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.logging_config import redact_dict
from app.models.agents_mcp import McpClientSession, McpToolAudit
from app.models.auth import User


router = APIRouter(prefix="/mcp", tags=["mcp-fabric"])


class McpAuditRecordRequest(BaseModel):
    mcp_session_id: Optional[str] = Field(default=None, max_length=64)
    client_name: str = Field(default="external-mcp-client", max_length=120)
    tool_name: str = Field(min_length=1, max_length=64)
    request_summary: Dict[str, Any] = Field(default_factory=dict)
    response_summary: Dict[str, Any] = Field(default_factory=dict)
    status: str = Field(default="success", max_length=24)
    latency_ms: int = Field(default=0, ge=0)


@router.post("/audit")
def record_mcp_audit(
    req: McpAuditRecordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now = datetime.now(timezone.utc)
    if req.mcp_session_id:
        sess = (
            db.query(McpClientSession)
            .filter(McpClientSession.mcp_session_id == req.mcp_session_id)
            .first()
        )
        if sess is None:
            db.add(
                McpClientSession(
                    user_id=user.id,
                    client_name=req.client_name,
                    mcp_session_id=req.mcp_session_id,
                    last_seen_at=now,
                )
            )
        elif sess.user_id == user.id:
            sess.last_seen_at = now

    entry = McpToolAudit(
        mcp_session_id=req.mcp_session_id,
        user_id=user.id,
        tool_name=req.tool_name,
        request_summary=redact_dict(req.request_summary),
        response_summary=redact_dict(req.response_summary),
        status=req.status,
        latency_ms=req.latency_ms,
    )
    db.add(entry)
    db.commit()
    return {"id": entry.id, "status": "recorded"}


@router.get("/sessions")
def list_mcp_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(McpClientSession)
    if not user.is_admin:
        q = q.filter(McpClientSession.user_id == user.id)
    rows = q.order_by(McpClientSession.last_seen_at.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "client_name": r.client_name,
            "mcp_session_id": r.mcp_session_id,
            "last_seen_at": r.last_seen_at.isoformat(),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/audit")
def list_mcp_audit_logs(
    limit: int = 50,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(McpToolAudit)
    if not user.is_admin:
        q = q.filter(McpToolAudit.user_id == user.id)
    rows = q.order_by(McpToolAudit.created_at.desc()).limit(min(limit, 200)).all()
    return [
        {
            "id": r.id,
            "mcp_session_id": r.mcp_session_id,
            "user_id": r.user_id,
            "tool_name": r.tool_name,
            "request_summary": r.request_summary,
            "response_summary": r.response_summary,
            "status": r.status,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]

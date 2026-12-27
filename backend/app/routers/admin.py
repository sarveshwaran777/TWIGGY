from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.core.observability import metrics_registry
from app.core.security import get_current_user
from app.database import db_health_check, get_db, pool_status
from app.models.agents_mcp import AgentEvent, AgentSession, AuditLog, McpClientSession, McpToolAudit
from app.models.auth import User
from app.models.catalog import Dish, Restaurant, RestaurantDataVersion
from app.models.commerce import Order
from app.models.intelligence import SafetyAssessment
from app.models.recovery import RecoveryCase


router = APIRouter(tags=["admin-and-developer"])


@router.get("/admin/analytics")
def admin_analytics(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    restaurants = db.query(Restaurant).all()
    dishes_count = db.query(Dish).count()
    users_count = db.query(User).filter(User.is_eval_user == False).count()  # noqa: E712
    eval_users_count = db.query(User).filter(User.is_eval_user == True).count()  # noqa: E712
    orders = db.query(Order).all()

    status_dist = dict(Counter(o.status for o in orders))
    open_count = sum(1 for r in restaurants if r.is_open)
    closed_count = len(restaurants) - open_count
    suspicious_count = (
        db.query(RestaurantDataVersion)
        .filter(RestaurantDataVersion.has_suspicious_description == True)  # noqa: E712
        .count()
    )
    safety_blocks = db.query(SafetyAssessment).filter(SafetyAssessment.status == "BLOCKED").count()
    safety_unknowns = db.query(SafetyAssessment).filter(SafetyAssessment.status == "UNKNOWN").count()
    recovery_cases = db.query(RecoveryCase).count()
    mcp_audits = db.query(McpToolAudit).all()
    mcp_calls = len(mcp_audits)
    mcp_failures = sum(1 for a in mcp_audits if a.status != "success")
    agent_turns = db.query(AgentEvent).count()
    obs = metrics_registry.snapshot()

    eval_summary = None
    eval_path = Path(settings.REPORTS_DIR) / "eval_summary.json"
    if eval_path.exists():
        try:
            eval_summary = json.loads(eval_path.read_text(encoding="utf-8"))
        except Exception:
            eval_summary = None

    alerts = []
    if obs["server_error_rate_percent"] > 5.0:
        alerts.append({"severity": "critical", "code": "HIGH_5XX_RATE", "detail": f"5xx rate at {obs['server_error_rate_percent']}%"})
    if suspicious_count > 0:
        alerts.append({"severity": "warning", "code": "INJECTION_CATALOG_ISOLATED", "detail": f"{suspicious_count} catalog records flagged and quarantined"})
    if closed_count > 0:
        alerts.append({"severity": "info", "code": "CLOSED_RESTAURANTS", "detail": f"{closed_count} venues offline and blocked from ordering"})

    return {
        "restaurant_count": len(restaurants),
        "dish_count": dishes_count,
        "active_users": users_count,
        "eval_users": eval_users_count,
        "orders_count": len(orders),
        "order_status_distribution": status_dist,
        "restaurant_availability": {"open": open_count, "closed": closed_count},
        "suspicious_restaurants_flagged": suspicious_count,
        "safety_blocks": safety_blocks,
        "safety_unknowns": safety_unknowns,
        "recovery_cases": recovery_cases,
        "api_and_mcp_usage": {
            "mcp_tool_calls": mcp_calls,
            "mcp_tool_failures": mcp_failures,
            "agent_events": agent_turns,
        },
        "observability": obs,
        "cache": cache_bus.stats(),
        "database_pool": pool_status(),
        "alerts": alerts,
        "evaluation_metrics": eval_summary,
    }


@router.get("/developer/status")
def developer_console_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sessions_q = db.query(McpClientSession)
    audits_q = db.query(McpToolAudit)
    logs_q = db.query(AuditLog)
    if not user.is_admin:
        sessions_q = sessions_q.filter(McpClientSession.user_id == user.id)
        audits_q = audits_q.filter(McpToolAudit.user_id == user.id)
        logs_q = logs_q.filter(AuditLog.actor_user_id == user.id)

    sessions = sessions_q.order_by(McpClientSession.last_seen_at.desc()).limit(20).all()
    audits = audits_q.order_by(McpToolAudit.created_at.desc()).limit(40).all()
    logs = logs_q.order_by(AuditLog.created_at.desc()).limit(30).all()

    latencies = [a.latency_ms for a in audits if a.latency_ms is not None]
    avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    error_count = sum(1 for a in audits if a.status != "success")

    return {
        "auth_status": {"authenticated": True, "user_id": user.id, "is_eval_user": user.is_eval_user},
        "backend_health": db_health_check(),
        "mcp_endpoint": {
            "path": "/mcp",
            "transport": "Streamable HTTP",
            "auth_scheme": "Bearer JWT",
            "tools": [
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            ],
        },
        "metrics": {
            "active_mcp_sessions": len(sessions),
            "recorded_tool_calls": len(audits),
            "error_count": error_count,
            "avg_latency_ms": avg_latency_ms,
        },
        "mcp_sessions": [
            {
                "client_name": s.client_name,
                "mcp_session_id": s.mcp_session_id,
                "last_seen_at": s.last_seen_at.isoformat(),
            }
            for s in sessions
        ],
        "tool_call_history": [
            {
                "id": a.id,
                "tool_name": a.tool_name,
                "status": a.status,
                "latency_ms": a.latency_ms,
                "request_summary": a.request_summary,
                "response_summary": a.response_summary,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
        "audit_logs": [
            {
                "id": l.id,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "outcome": l.outcome,
                "details": l.details_json,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ],
    }


@router.get("/eval/report")
def get_eval_report(_user: User = Depends(get_current_user)) -> dict:
    report_path = Path(settings.REPORTS_DIR) / "eval_summary.json"
    if not report_path.exists():
        return {"available": False, "message": "Run evaluation suite to generate benchmark metrics."}
    return {"available": True, "report": json.loads(report_path.read_text(encoding="utf-8"))}

from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.innovations.recovery import trigger_order_recovery
from app.models.auth import User
from app.models.commerce import Order
from app.services.order_service import get_order_tracking, list_user_orders


def track_order_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    order_id = args.get("order_id")
    if not order_id:
        latest = db.query(Order).filter(Order.user_id == user.id).order_by(Order.placed_at.desc()).first()
        if not latest:
            return {"found": False, "orders": [], "detail": "No orders found for your account."}
        order_id = latest.id

    try:
        tracking = get_order_tracking(db, user, str(order_id)).model_dump()
        recovery = None
        if tracking["status"] in {"FAILED", "CANCELLED"}:
            recovery = trigger_order_recovery(db, user, str(order_id), tracking.get("failure_reason"))
        return {"found": True, "tracking": tracking, "recovery_suggestion": recovery}
    except HTTPException as exc:
        return {"found": False, "detail": exc.detail, "recent_orders": [o.model_dump() for o in list_user_orders(db, user, limit=5)]}

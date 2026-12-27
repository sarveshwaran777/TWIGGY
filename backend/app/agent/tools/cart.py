from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.agent.services.approvals import create_cart_proposal
from app.models.auth import User
from app.services.cart_service import build_cart_response, get_or_create_active_cart


def get_cart_tool(db: Session, user: User, _args: Dict[str, Any]) -> Dict[str, Any]:
    cart = get_or_create_active_cart(db, user.id)
    out = build_cart_response(db, user, cart, persist_safety_audit=False)
    return {"status": "ok", "cart": out.model_dump()}


def request_cart_update_tool(
    db: Session,
    user: User,
    args: Dict[str, Any],
    conversation_id: Optional[str] = None,
) -> Dict[str, Any]:
    action = str(args.get("action") or "add_to_cart")
    proposal = create_cart_proposal(
        db=db,
        user=user,
        action=action,
        arguments={
            k: v
            for k, v in args.items()
            if k in {"dish_id", "quantity", "cart_item_id", "replace_existing_restaurant_cart", "notes"}
        },
        conversation_id=conversation_id,
    )
    return {
        "status": "confirmation_required",
        "message": "Cart modification requires customer approval before execution.",
        "proposal": proposal,
    }

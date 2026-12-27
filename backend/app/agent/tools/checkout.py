from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.auth import User
from app.schemas.commerce import OrderPreviewRequest
from app.services.order_service import preview_order


def prepare_checkout_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    try:
        preview = preview_order(
            db,
            user,
            OrderPreviewRequest(
                promo_code=args.get("promo_code"),
                delivery_city=args.get("delivery_city"),
                delivery_address=args.get("delivery_address"),
            ),
        )
        return {
            "status": "preview_ready",
            "requires_explicit_checkout_confirmation": True,
            "preview": preview.model_dump(),
        }
    except HTTPException as exc:
        return {"status": "unavailable", "detail": exc.detail}

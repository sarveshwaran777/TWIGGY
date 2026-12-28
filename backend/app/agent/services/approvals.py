from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.database import locked_transaction
from app.innovations.allergy_shield import (
    evaluate_dish_safety,
    evaluate_restaurant_open,
    get_user_restrictions,
)
from app.models.agent import AgentActionProposal
from app.models.agents_mcp import AuditLog
from app.models.auth import User
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem
from app.schemas.commerce import (
    CartAddItemRequest,
    CartUpdateItemRequest,
    OrderPlaceRequest,
    OrderPreviewResponse,
)
from app.services.budget_service import (
    enforce_budget,
    projected_total_after_add,
    projected_total_after_update,
)
from app.services.cart_service import (
    add_item_to_cart,
    build_cart_response,
    delete_cart_item,
    get_or_create_active_cart,
    update_cart_item,
)
from app.services.order_service import place_order, preview_order


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _make_idempotency_key(user_id: str, action: str, arguments: Dict[str, Any], turn_nonce: str) -> str:
    raw = json.dumps(
        {"user_id": user_id, "action": action, "arguments": arguments, "nonce": turn_nonce},
        sort_keys=True,
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"prop_{digest}"


def _resolve_owned_cart_item(
    db: Session,
    user: User,
    cart_item_id: Optional[str] = None,
    dish_id: Optional[str] = None,
) -> tuple[CartItem, Cart]:
    """Resolve an active cart item strictly owned by the authenticated user (403 on cross-user access)."""
    item_id = str(cart_item_id or "").strip()
    if item_id:
        item = db.get(CartItem, item_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")
        cart = db.get(Cart, item.cart_id)
        if not cart or cart.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden cart item access")
        if cart.status != "ACTIVE":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cart is no longer active")
        return item, cart

    d_id = str(dish_id or "").strip()
    if d_id:
        cart = get_or_create_active_cart(db, user.id)
        item = (
            db.query(CartItem)
            .filter(CartItem.cart_id == cart.id, CartItem.dish_id == d_id)
            .first()
        )
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {d_id} is not in your active cart")
        return item, cart

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")


def _audit_proposal_rejection(db: Session, user: User, action: str, reason: str, details: Dict[str, Any]) -> None:
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="agent_proposal_rejected",
            resource_type="agent_action_proposal",
            resource_id=str(details.get("dish_id") or details.get("cart_item_id") or "cart"),
            outcome="blocked",
            details_json={"action": action, "reason": reason, **details},
        )
    )
    db.commit()


def create_cart_proposal(
    db: Session,
    user: User,
    action: str,
    arguments: Dict[str, Any],
    conversation_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a pending human-in-the-loop cart proposal after safety and catalog validation (never mutates Cart)."""
    if action not in {"add_to_cart", "update_cart_item", "remove_cart_item"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported proposal action: {action}")

    idem_key = idempotency_key or _make_idempotency_key(user.id, action, arguments, uuid.uuid4().hex[:12])
    existing = (
        db.query(AgentActionProposal)
        .filter(AgentActionProposal.user_id == user.id, AgentActionProposal.idempotency_key == idem_key)
        .first()
    )
    if existing and existing.status == "PENDING" and _as_utc(existing.expires_at) > datetime.now(timezone.utc):
        return {
            "proposal_id": existing.id,
            "action": existing.action,
            "status": existing.status,
            "arguments": existing.arguments,
            "preview_summary": existing.preview_summary,
            "idempotency_key": existing.idempotency_key,
            "expires_at": _as_utc(existing.expires_at).isoformat(),
        }

    stored_args = dict(arguments)
    preview_summary: Dict[str, Any] = {}
    if action == "add_to_cart":
        dish_id = str(stored_args.get("dish_id") or "").strip()
        raw_qty = stored_args.get("quantity", 1)
        qty = int(raw_qty if raw_qty is not None else 1)
        if qty < 1 or qty > 50:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Quantity must be between 1 and 50")
        dish = db.get(Dish, dish_id)
        if not dish:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {dish_id} not found")
        rest = db.get(Restaurant, dish.restaurant_id)
        if not rest:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found")
        is_open, open_reason = evaluate_restaurant_open(rest)
        if not is_open:
            _audit_proposal_rejection(db, user, action, open_reason, {"dish_id": dish.id, "restaurant_id": rest.id})
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)
        diet, allergens = get_user_restrictions(db, user)
        verdict = evaluate_dish_safety(db, dish, user_diet=diet, user_allergens=allergens, user_id=user.id, persist_audit=True)
        if verdict["status"] != "PASS":
            _audit_proposal_rejection(
                db, user, action, verdict["reason"], {"dish_id": dish.id, "safety_status": verdict["status"]}
            )
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=verdict["reason"])

        replace_cart = bool(stored_args.get("replace_existing_restaurant_cart", True))
        existing_cart = (
            db.query(Cart)
            .filter(Cart.user_id == user.id, Cart.status == "ACTIVE")
            .order_by(Cart.created_at.desc())
            .first()
        )
        if existing_cart and existing_cart.restaurant_id and existing_cart.restaurant_id != rest.id:
            if db.query(CartItem).filter(CartItem.cart_id == existing_cart.id).count() > 0 and not replace_cart:
                msg = (
                    f"Active cart contains items from {existing_cart.restaurant_id}. "
                    "Clear cart or explicitly replace it to add from another restaurant."
                )
                _audit_proposal_rejection(db, user, action, msg, {"dish_id": dish.id, "existing_restaurant_id": existing_cart.restaurant_id})
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)

        projected_total, _ = projected_total_after_add(
            db, user, dish, qty, replace_existing_restaurant_cart=replace_cart
        )
        enforce_budget(
            db,
            user,
            projected_total,
            stage="proposal_add_to_cart",
            resource_type="agent_action_proposal",
            resource_id=existing_cart.id if existing_cart else None,
            details={"dish_id": dish.id, "quantity": qty, "restaurant_id": rest.id},
            audit_action="agent_proposal_budget_blocked",
        )

        preview_summary = {
            "dish_id": dish.id,
            "dish_name": dish.name,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "quantity": qty,
            "unit_price": dish.price,
            "estimated_line_total": dish.price * qty,
            "safety_status": verdict["status"],
            "cross_contamination_status": verdict["cross_contamination_status"],
            "diet": diet,
            "allergens_checked": allergens,
            "replace_existing_restaurant_cart": replace_cart,
        }
    elif action == "update_cart_item":
        raw_qty = stored_args.get("quantity")
        if raw_qty is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Quantity is required for cart updates")
        qty = int(raw_qty)
        if qty < 1 or qty > 50:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Quantity must be between 1 and 50")
        item, _cart = _resolve_owned_cart_item(
            db, user, cart_item_id=stored_args.get("cart_item_id"), dish_id=stored_args.get("dish_id")
        )
        stored_args["cart_item_id"] = item.id
        dish = db.get(Dish, item.dish_id)
        if not dish:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish no longer exists")
        rest = db.get(Restaurant, dish.restaurant_id)
        if not rest:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant no longer exists")
        is_open, open_reason = evaluate_restaurant_open(rest)
        if not is_open:
            _audit_proposal_rejection(db, user, action, open_reason, {"cart_item_id": item.id, "dish_id": dish.id})
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)
        diet, allergens = get_user_restrictions(db, user)
        verdict = evaluate_dish_safety(db, dish, user_diet=diet, user_allergens=allergens, user_id=user.id, persist_audit=True)
        if verdict["status"] != "PASS":
            _audit_proposal_rejection(db, user, action, verdict["reason"], {"cart_item_id": item.id, "dish_id": dish.id})
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=verdict["reason"])

        projected_total, _ = projected_total_after_update(db, user, item, qty)
        enforce_budget(
            db,
            user,
            projected_total,
            stage="proposal_update_cart_item",
            resource_type="agent_action_proposal",
            resource_id=item.cart_id,
            details={"cart_item_id": item.id, "dish_id": dish.id, "new_quantity": qty},
            audit_action="agent_proposal_budget_blocked",
        )

        preview_summary = {
            "cart_item_id": item.id,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "quantity": qty,
            "old_quantity": item.quantity,
            "new_quantity": qty,
            "unit_price": dish.price,
            "estimated_line_total": dish.price * qty,
            "safety_status": verdict["status"],
            "cross_contamination_status": verdict["cross_contamination_status"],
        }
    else:
        item, _cart = _resolve_owned_cart_item(
            db, user, cart_item_id=stored_args.get("cart_item_id"), dish_id=stored_args.get("dish_id")
        )
        stored_args["cart_item_id"] = item.id
        dish = db.get(Dish, item.dish_id)
        rest = db.get(Restaurant, dish.restaurant_id) if dish else None
        preview_summary = {
            "cart_item_id": item.id,
            "dish_id": item.dish_id,
            "dish_name": dish.name if dish else item.dish_id,
            "restaurant_id": rest.id if rest else None,
            "restaurant_name": rest.name if rest else None,
            "quantity": item.quantity,
            "removed_quantity": item.quantity,
            "unit_price": dish.price if dish else item.unit_price_snapshot,
        }

    expires_at = datetime.now(timezone.utc) + timedelta(seconds=agent_settings.TWIGGY_PROPOSAL_TTL_SECONDS)
    prop = AgentActionProposal(
        id=str(uuid.uuid4()),
        user_id=user.id,
        conversation_id=conversation_id,
        action=action,
        arguments=stored_args,
        preview_summary=preview_summary,
        status="PENDING",
        idempotency_key=idem_key,
        expires_at=expires_at,
    )
    with locked_transaction(db):
        db.add(prop)
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="agent_proposal_created",
                resource_type="agent_action_proposal",
                resource_id=prop.id,
                outcome="pending",
                details_json={"action": action, "preview": preview_summary},
            )
        )
        db.commit()
        db.refresh(prop)

    return {
        "proposal_id": prop.id,
        "action": prop.action,
        "status": prop.status,
        "arguments": prop.arguments,
        "preview_summary": prop.preview_summary,
        "idempotency_key": prop.idempotency_key,
        "expires_at": _as_utc(prop.expires_at).isoformat(),
    }


def create_checkout_proposal(
    db: Session,
    user: User,
    preview: OrderPreviewResponse,
    conversation_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a pending human-in-the-loop proposal to place a fresh, HMAC-signed order preview."""
    idem_key = idempotency_key or _make_idempotency_key(
        user.id, "place_order", {"confirmation_id": preview.confirmation_id}, preview.confirmation_id
    )
    existing = (
        db.query(AgentActionProposal)
        .filter(AgentActionProposal.user_id == user.id, AgentActionProposal.idempotency_key == idem_key)
        .first()
    )
    if existing and existing.status == "PENDING" and _as_utc(existing.expires_at) > datetime.now(timezone.utc):
        return {
            "proposal_id": existing.id,
            "action": existing.action,
            "status": existing.status,
            "arguments": existing.arguments,
            "preview_summary": existing.preview_summary,
            "idempotency_key": existing.idempotency_key,
            "expires_at": _as_utc(existing.expires_at).isoformat(),
        }

    now = datetime.now(timezone.utc)
    conf_expires = datetime.fromisoformat(preview.expires_at)
    if conf_expires.tzinfo is None:
        conf_expires = conf_expires.replace(tzinfo=timezone.utc)
    expires_at = min(now + timedelta(seconds=agent_settings.TWIGGY_PROPOSAL_TTL_SECONDS), conf_expires)

    arguments = {
        "confirmation_id": preview.confirmation_id,
        "cart_hash": preview.cart_hash,
        "total_amount": preview.total_amount,
        "requires_high_value_ack": preview.requires_high_value_ack,
        # Clicking Confirm on a proposal whose preview explicitly flags a high-value total is the second approval.
        "high_value_approved": bool(preview.requires_high_value_ack),
    }
    preview_summary = {
        "confirmation_id": preview.confirmation_id,
        "restaurant_id": preview.restaurant_id,
        "restaurant_name": preview.restaurant_name,
        "item_count": sum(int(i.quantity) for i in preview.items),
        "items": [
            {
                "dish_id": i.dish_id,
                "dish_name": i.dish_name,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
                "line_total": i.line_total,
            }
            for i in preview.items
        ],
        "subtotal": preview.subtotal,
        "tax_amount": preview.tax_amount,
        "delivery_fee": preview.delivery_fee,
        "discount_amount": preview.discount_amount,
        "total_amount": preview.total_amount,
        "eta_minutes": preview.eta_minutes,
        "delivery_address": preview.delivery_address,
        "delivery_city": preview.delivery_city,
        "safety_status": preview.safety_status,
        "cross_contamination_status": preview.cross_contamination_status,
        "requires_high_value_ack": preview.requires_high_value_ack,
        "high_value_threshold": preview.high_value_threshold,
        "confirmation_expires_at": preview.expires_at,
    }
    prop = AgentActionProposal(
        id=str(uuid.uuid4()),
        user_id=user.id,
        conversation_id=conversation_id,
        action="place_order",
        arguments=arguments,
        preview_summary=preview_summary,
        status="PENDING",
        idempotency_key=idem_key,
        expires_at=expires_at,
    )
    with locked_transaction(db):
        db.add(prop)
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="agent_proposal_created",
                resource_type="agent_action_proposal",
                resource_id=prop.id,
                outcome="pending",
                details_json={"action": "place_order", "preview": preview_summary},
            )
        )
        db.commit()
        db.refresh(prop)

    return {
        "proposal_id": prop.id,
        "action": prop.action,
        "status": prop.status,
        "arguments": prop.arguments,
        "preview_summary": prop.preview_summary,
        "idempotency_key": prop.idempotency_key,
        "expires_at": _as_utc(prop.expires_at).isoformat(),
    }


def list_pending_proposals(db: Session, user: User, conversation_id: Optional[str] = None) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    q = db.query(AgentActionProposal).filter(
        AgentActionProposal.user_id == user.id,
        AgentActionProposal.status == "PENDING",
    )
    if conversation_id:
        q = q.filter(AgentActionProposal.conversation_id == conversation_id)
    rows = q.order_by(AgentActionProposal.created_at.desc()).all()
    out: List[Dict[str, Any]] = []
    for r in rows:
        if _as_utc(r.expires_at) <= now:
            continue
        out.append(
            {
                "proposal_id": r.id,
                "action": r.action,
                "status": r.status,
                "arguments": r.arguments,
                "preview_summary": r.preview_summary,
                "idempotency_key": r.idempotency_key,
                "expires_at": _as_utc(r.expires_at).isoformat(),
            }
        )
    return out


def confirm_proposal(db: Session, user: User, proposal_id: str) -> Dict[str, Any]:
    """Verify ownership, expiry, pending state, price/availability/Allergy Shield, then atomically execute."""
    now = datetime.now(timezone.utc)
    with locked_transaction(db):
        prop = db.get(AgentActionProposal, proposal_id)
        if not prop:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action proposal not found")
        if prop.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden proposal access")
        if prop.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Proposal already finalized with status {prop.status}",
            )
        if _as_utc(prop.expires_at) <= now:
            prop.status = "EXPIRED"
            prop.decided_at = now
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Action proposal has expired")

        claimed = (
            db.query(AgentActionProposal)
            .filter(
                AgentActionProposal.id == prop.id,
                AgentActionProposal.user_id == user.id,
                AgentActionProposal.status == "PENDING",
            )
            .update({"status": "EXECUTING"})
        )
        if claimed != 1:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate confirmation rejected")
        db.flush()

        try:
            if prop.action == "place_order":
                confirmation_id = str(prop.arguments.get("confirmation_id") or "").strip()
                if not confirmation_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Checkout proposal is missing confirmation_id",
                    )
                order_out = place_order(
                    db,
                    user,
                    OrderPlaceRequest(
                        confirmation_id=confirmation_id,
                        approved=True,
                        high_value_approved=bool(prop.arguments.get("high_value_approved"))
                        or bool(prop.preview_summary.get("requires_high_value_ack")),
                    ),
                )
                # place_order commits internally, so reload the proposal row before finalizing it.
                prop = db.get(AgentActionProposal, proposal_id)
                assert prop is not None
                prop.status = "EXECUTED"
                prop.decided_at = datetime.now(timezone.utc)
                prop.result_json = {
                    "order_id": order_out.id,
                    "status": order_out.status,
                    "total_amount": order_out.total_amount,
                    "order": order_out.model_dump(),
                }
                db.add(
                    AuditLog(
                        actor_user_id=user.id,
                        action="agent_proposal_confirmed",
                        resource_type="agent_action_proposal",
                        resource_id=prop.id,
                        outcome="executed",
                        details_json={
                            "action": prop.action,
                            "order_id": order_out.id,
                            "total_amount": order_out.total_amount,
                        },
                    )
                )
                db.commit()
                return {
                    "proposal_id": prop.id,
                    "action": prop.action,
                    "status": prop.status,
                    "cart": None,
                    "result": prop.result_json,
                    "decided_at": _as_utc(prop.decided_at).isoformat(),
                }

            if prop.action == "add_to_cart":
                dish_id = str(prop.arguments.get("dish_id") or "")
                qty = int(prop.arguments.get("quantity") or 1)
                dish = db.get(Dish, dish_id)
                if not dish:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish no longer exists")
                rest = db.get(Restaurant, dish.restaurant_id)
                if not rest:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant no longer exists")
                is_open, open_reason = evaluate_restaurant_open(rest)
                if not is_open:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)

                snapshot_price = prop.preview_summary.get("unit_price")
                if snapshot_price is not None and dish.price != int(snapshot_price):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Price changed from ₹{snapshot_price} to ₹{dish.price}; create a fresh proposal",
                    )

                diet, allergens = get_user_restrictions(db, user)
                verdict = evaluate_dish_safety(
                    db, dish, user_diet=diet, user_allergens=allergens, user_id=user.id, persist_audit=True
                )
                if verdict["status"] != "PASS":
                    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=verdict["reason"])

                projected_total, _ = projected_total_after_add(
                    db,
                    user,
                    dish,
                    qty,
                    replace_existing_restaurant_cart=bool(
                        prop.arguments.get("replace_existing_restaurant_cart", True)
                    ),
                )
                enforce_budget(
                    db,
                    user,
                    projected_total,
                    stage="proposal_confirm_add_to_cart",
                    resource_type="agent_action_proposal",
                    resource_id=prop.id,
                    details={"dish_id": dish.id, "quantity": qty},
                    audit_action="agent_proposal_budget_blocked",
                )

                cart_out = add_item_to_cart(
                    db,
                    user,
                    CartAddItemRequest(
                        dish_id=dish.id,
                        quantity=qty,
                        replace_existing_restaurant_cart=bool(
                            prop.arguments.get("replace_existing_restaurant_cart", True)
                        ),
                    ),
                )
            elif prop.action == "update_cart_item":
                item_id = str(prop.arguments.get("cart_item_id") or "")
                qty = int(prop.arguments.get("quantity") or 0)
                if qty < 1 or qty > 50:
                    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Quantity must be between 1 and 50")
                item, _active_cart = _resolve_owned_cart_item(db, user, cart_item_id=item_id)
                dish = db.get(Dish, item.dish_id)
                if not dish:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish no longer exists")
                rest = db.get(Restaurant, dish.restaurant_id)
                if not rest:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant no longer exists")
                is_open, open_reason = evaluate_restaurant_open(rest)
                if not is_open:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)
                snapshot_price = prop.preview_summary.get("unit_price")
                if snapshot_price is not None and dish.price != int(snapshot_price):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Price changed from ₹{snapshot_price} to ₹{dish.price}; create a fresh proposal",
                    )
                diet, allergens = get_user_restrictions(db, user)
                verdict = evaluate_dish_safety(
                    db, dish, user_diet=diet, user_allergens=allergens, user_id=user.id, persist_audit=True
                )
                if verdict["status"] != "PASS":
                    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=verdict["reason"])

                projected_total, _ = projected_total_after_update(db, user, item, qty)
                enforce_budget(
                    db,
                    user,
                    projected_total,
                    stage="proposal_confirm_update_cart_item",
                    resource_type="agent_action_proposal",
                    resource_id=prop.id,
                    details={"cart_item_id": item.id, "dish_id": dish.id, "new_quantity": qty},
                    audit_action="agent_proposal_budget_blocked",
                )

                cart_out = update_cart_item(
                    db,
                    user,
                    item.id,
                    CartUpdateItemRequest(quantity=qty),
                )
            else:
                item, _active_cart = _resolve_owned_cart_item(
                    db,
                    user,
                    cart_item_id=prop.arguments.get("cart_item_id"),
                    dish_id=prop.arguments.get("dish_id"),
                )
                cart_out = delete_cart_item(db, user, item.id)

            prop = db.get(AgentActionProposal, proposal_id)
            assert prop is not None
            prop.status = "EXECUTED"
            prop.decided_at = datetime.now(timezone.utc)
            prop.result_json = {"cart_id": cart_out.cart_id, "total_amount": cart_out.total_amount}
            db.add(
                AuditLog(
                    actor_user_id=user.id,
                    action="agent_proposal_confirmed",
                    resource_type="agent_action_proposal",
                    resource_id=prop.id,
                    outcome="executed",
                    details_json={"action": prop.action, "total_amount": cart_out.total_amount},
                )
            )
            db.commit()
            return {
                "proposal_id": prop.id,
                "action": prop.action,
                "status": prop.status,
                "cart": cart_out.model_dump(),
                "result": prop.result_json,
                "decided_at": _as_utc(prop.decided_at).isoformat(),
            }
        except HTTPException as exc:
            prop_err = db.get(AgentActionProposal, proposal_id)
            if prop_err is not None:
                prop_err.status = "FAILED"
                prop_err.decided_at = datetime.now(timezone.utc)
                prop_err.result_json = {"error": exc.detail}
                db.commit()
            raise


def cancel_proposal(db: Session, user: User, proposal_id: str) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    with locked_transaction(db):
        prop = db.get(AgentActionProposal, proposal_id)
        if not prop:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action proposal not found")
        if prop.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden proposal access")
        if prop.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot cancel proposal in status {prop.status}",
            )
        prop.status = "CANCELLED"
        prop.decided_at = now
        prop.result_json = {"cancelled_by": user.id}
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="agent_proposal_cancelled",
                resource_type="agent_action_proposal",
                resource_id=prop.id,
                outcome="cancelled",
                details_json={"action": prop.action},
            )
        )
        db.commit()
        if prop.action == "place_order":
            # Cancelling a checkout proposal must never create a brand-new empty cart as a side effect.
            active_cart = (
                db.query(Cart)
                .filter(Cart.user_id == user.id, Cart.status == "ACTIVE")
                .order_by(Cart.created_at.desc())
                .first()
            )
            cart_payload = (
                build_cart_response(db, user, active_cart).model_dump() if active_cart is not None else None
            )
        else:
            cart = get_or_create_active_cart(db, user.id)
            cart_payload = build_cart_response(db, user, cart).model_dump()
        return {
            "proposal_id": prop.id,
            "action": prop.action,
            "status": prop.status,
            "cart": cart_payload,
            "result": prop.result_json,
            "decided_at": _as_utc(prop.decided_at).isoformat(),
        }

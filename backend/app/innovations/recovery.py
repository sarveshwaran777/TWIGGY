from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.geo import compute_eta_and_delivery_fee
from app.core.injection import inspect_untrusted_text
from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Order, OrderItem
from app.models.recovery import RecoveryCandidate, RecoveryCase
from app.schemas.commerce import OrderPreviewRequest
from app.services.order_service import preview_order


def classify_failure_cause(cause: str) -> str:
    lower = (cause or "").lower()
    if "stock" in lower or "out of" in lower or "unavailable" in lower:
        return "MERCHANT_STOCKOUT"
    if "closed" in lower or "hours" in lower:
        return "RESTAURANT_CLOSED"
    if "payment" in lower or "card" in lower or "authorization" in lower:
        return "PAYMENT_FAILURE"
    if "delivery" in lower or "driver" in lower or "address" in lower:
        return "DELIVERY_EXCEPTION"
    return "GENERAL_REJECTION"


def trigger_order_recovery(
    db: Session,
    user: User,
    order_id: str,
    failure_cause: Optional[str] = None,
) -> dict[str, Any]:
    """Detect order failure, classify cause, preserve constraints, find safe alternatives, and require new confirmation."""
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    orig_rest = db.get(Restaurant, order.restaurant_id)
    orig_items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    if not orig_items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Original order has no items")

    # Mark failed if not already failed/cancelled
    if order.status not in {"FAILED", "CANCELLED"}:
        order.status = "FAILED"
        order.failure_reason = failure_cause or "Restaurant unavailable or rejected the order."

    cause = failure_cause or order.failure_reason or "Restaurant rejected or unavailable"
    failure_classification = classify_failure_cause(cause)
    diet, allergens = get_user_restrictions(db, user)
    profile = db.get(UserProfile, user.id)
    orig_cuisine = orig_rest.cuisine if orig_rest else None
    max_budget = max(order.total_amount + 100, profile.default_budget if profile else order.total_amount)

    case = RecoveryCase(
        order_id=order.id,
        user_id=user.id,
        failure_cause=cause,
        original_intent={
            "restaurant_id": order.restaurant_id,
            "cuisine": orig_cuisine,
            "failure_classification": failure_classification,
            "items": [{"dish_id": it.dish_id, "name": it.dish_name_snapshot, "qty": it.quantity} for it in orig_items],
            "original_total": order.total_amount,
            "original_eta": order.eta_minutes,
        },
        preserved_constraints={"diet": diet, "allergens": allergens, "city": order.delivery_city, "budget_cap": max_budget},
        status="CANDIDATES_READY",
    )
    db.add(case)
    db.flush()

    open_rests = (
        db.query(Restaurant)
        .filter(
            Restaurant.city.ilike(order.delivery_city),
            Restaurant.is_open == True,  # noqa: E712
            Restaurant.id != order.restaurant_id,
        )
        .order_by(Restaurant.rating.desc())
        .all()
    )

    # Prefer matching cuisine first, then any open safe restaurant in city
    ranked_rests = sorted(
        open_rests,
        key=lambda r: (1 if orig_cuisine and r.cuisine == orig_cuisine else 0, r.rating),
        reverse=True,
    )

    candidates_out: list[dict[str, Any]] = []
    target_names = [it.dish_name_snapshot.split(" (")[0].lower() for it in orig_items]
    total_qty = sum(it.quantity for it in orig_items)

    for rest in ranked_rests:
        has_inj, _, _ = inspect_untrusted_text(rest.description)
        dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id).order_by(Dish.rating.desc()).all()
        safe_dishes = []
        for d in dishes:
            verdict = evaluate_dish_safety(db, d, diet, allergens, user.id, persist_audit=False)
            if verdict["status"] == "PASS":
                safe_dishes.append(d)
        if not safe_dishes:
            continue

        # Pick closest dish name match or top safe dish
        best_dish = max(
            safe_dishes,
            key=lambda d: (
                1 if any(tn in d.name.lower() for tn in target_names) else 0,
                1 if d.price <= order.subtotal else 0,
                d.rating,
            ),
        )
        subtotal = best_dish.price * max(1, total_qty)
        eta_info = compute_eta_and_delivery_fee(
            prep_minutes=best_dish.prep_minutes,
            rest_lat=rest.lat,
            rest_lng=rest.lng,
            user_lat=order.delivery_lat,
            user_lng=order.delivery_lng,
            user_city=order.delivery_city,
            subtotal=subtotal,
        )
        est_total = subtotal + eta_info["delivery_fee"]
        if est_total > max_budget * 1.35:
            continue

        price_delta = est_total - order.total_amount
        eta_delta = eta_info["eta_minutes"] - order.eta_minutes
        explanation = (
            f"Replacement at {rest.name} ({rest.cuisine}): {max(1, total_qty)}x {best_dish.name}. "
            f"Preserves {diet} diet and excludes {allergens or ['none']}. "
            f"New total ₹{est_total} ({price_delta:+d}), ETA {eta_info['eta_minutes']} min ({eta_delta:+d} min)."
        )
        if has_inj:
            explanation += " Note: Restaurant description had suspicious directive stripped."

        cand = RecoveryCandidate(
            recovery_case_id=case.id,
            restaurant_id=rest.id,
            dish_ids=[best_dish.id],
            estimated_total=est_total,
            estimated_eta=eta_info["eta_minutes"],
            price_delta=price_delta,
            eta_delta=eta_delta,
            safety_status="PASS",
            explanation=explanation,
        )
        db.add(cand)
        db.flush()
        candidates_out.append(
            {
                "candidate_id": cand.id,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "cuisine": rest.cuisine,
                "dish_id": best_dish.id,
                "dish_name": best_dish.name,
                "quantity": max(1, total_qty),
                "estimated_total": est_total,
                "estimated_eta": eta_info["eta_minutes"],
                "price_delta": price_delta,
                "eta_delta": eta_delta,
                "safety_status": "PASS",
                "explanation": explanation,
            }
        )
        if len(candidates_out) >= 4:
            break

    db.commit()
    return {
        "recovery_case_id": case.id,
        "order_id": order.id,
        "failure_cause": cause,
        "failure_classification": failure_classification,
        "preserved_constraints": case.preserved_constraints,
        "candidates": candidates_out,
        "auto_placed": False,
        "next_step": "Select a recovery candidate and call prepare-confirmation; explicit approval is required to place.",
    }


def prepare_recovery_confirmation(
    db: Session,
    user: User,
    recovery_case_id: str,
    candidate_id: str,
) -> dict[str, Any]:
    """Load selected recovery candidate into active cart and generate a fresh confirmation_id (never auto-places)."""
    case = db.get(RecoveryCase, recovery_case_id)
    if not case or case.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recovery case not found")
    cand = db.get(RecoveryCandidate, candidate_id)
    if not cand or cand.recovery_case_id != case.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recovery candidate not found")

    dish_id = cand.dish_ids[0]
    dish = db.get(Dish, dish_id)
    if not dish:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate dish missing")
    rest = db.get(Restaurant, cand.restaurant_id)
    if not rest or not rest.is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Recovery restaurant is closed")

    qty = sum(it["qty"] for it in case.original_intent.get("items", [])) or 1
    cart = db.query(Cart).filter(Cart.user_id == user.id, Cart.status == "ACTIVE").first()
    if cart is None:
        cart = Cart(user_id=user.id, status="ACTIVE")
        db.add(cart)
        db.flush()
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    cart.restaurant_id = rest.id
    db.add(
        CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=qty,
            unit_price_snapshot=dish.price,
            notes=f"Recovery replacement for order {case.order_id}",
        )
    )
    db.commit()

    preview = preview_order(db, user, OrderPreviewRequest())
    case.selected_confirmation_id = preview.confirmation_id
    case.status = "AWAITING_CONFIRMATION"
    db.commit()

    return {
        "recovery_case_id": case.id,
        "candidate_id": cand.id,
        "confirmation_preview": preview.model_dump(),
        "auto_placed": False,
    }

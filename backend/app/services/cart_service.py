from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.innovations.allergy_shield import evaluate_cart_safety, evaluate_dish_safety, evaluate_restaurant_open, get_user_restrictions
from app.models.agents_mcp import AuditLog
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem
from app.schemas.commerce import CartAddItemRequest, CartItemOut, CartOut, CartUpdateItemRequest
from app.services.budget_service import (
    enforce_budget,
    projected_total_after_add,
    projected_total_after_update,
)


def get_or_create_active_cart(db: Session, user_id: str, orchestration_session_id: str | None = None) -> Cart:
    cart = (
        db.query(Cart)
        .filter(Cart.user_id == user_id, Cart.status == "ACTIVE")
        .order_by(Cart.created_at.desc())
        .first()
    )
    if cart is None:
        cart = Cart(
            user_id=user_id,
            status="ACTIVE",
            orchestration_session_id=orchestration_session_id,
        )
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def build_cart_response(db: Session, user: User, cart: Cart, persist_safety_audit: bool = False) -> CartOut:
    profile = db.get(UserProfile, user.id)
    city = profile.city if profile else "Bengaluru"
    items_rows = db.query(CartItem).filter(CartItem.cart_id == cart.id).order_by(CartItem.created_at).all()

    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    dish_ids = [row.dish_id for row in items_rows]
    dish_map = (
        {d.id: d for d in db.query(Dish).filter(Dish.id.in_(dish_ids)).all()}
        if dish_ids
        else {}
    )
    dishes_and_qty: list[tuple[Dish, int]] = []
    item_models: list[tuple[CartItem, Dish]] = []
    for row in items_rows:
        dish = dish_map.get(row.dish_id)
        if dish:
            dishes_and_qty.append((dish, row.quantity))
            item_models.append((row, dish))

    safety_summary = evaluate_cart_safety(
        db=db,
        user=user,
        cart_id=cart.id,
        dishes_and_qty=dishes_and_qty,
        persist_audit=persist_safety_audit,
    )

    verdict_by_dish = {v["dish_id"]: v for v in safety_summary["items"]}
    cart_items_out: list[CartItemOut] = []
    subtotal = 0
    max_prep = 0
    for row, dish in item_models:
        line_total = row.unit_price_snapshot * row.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        v = verdict_by_dish[dish.id]
        cart_items_out.append(
            CartItemOut(
                id=row.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                quantity=row.quantity,
                unit_price=row.unit_price_snapshot,
                line_total=line_total,
                safety_status=v["status"],
                cross_contamination_status=v["cross_contamination_status"],
                safety_reason=v["reason"],
                notes=row.notes,
            )
        )

    if restaurant and item_models:
        eta_info = compute_eta_and_delivery_fee(
            prep_minutes=max_prep,
            rest_lat=restaurant.lat,
            rest_lng=restaurant.lng,
            user_lat=profile.lat if profile else None,
            user_lng=profile.lng if profile else None,
            user_city=city,
            subtotal=subtotal,
        )
        delivery_fee = eta_info["delivery_fee"]
        eta_minutes = eta_info["eta_minutes"]
    else:
        delivery_fee = 0
        eta_minutes = 0

    tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
    discount_amount = 0
    total_amount = max(0, subtotal + tax_amount + delivery_fee - discount_amount)
    warnings = list(safety_summary["blocking_reasons"]) + list(safety_summary["unknown_warnings"])

    return CartOut(
        cart_id=cart.id,
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        city=city,
        items=cart_items_out,
        subtotal=subtotal,
        tax_amount=tax_amount,
        delivery_fee=delivery_fee,
        discount_amount=discount_amount,
        total_amount=total_amount,
        eta_minutes=eta_minutes,
        safety_status=safety_summary["overall_status"] if item_models else "PASS",
        cross_contamination_status="UNKNOWN",
        safety_warnings=warnings,
        requires_high_value_ack=total_amount > settings.HIGH_VALUE_ORDER_THRESHOLD,
        item_count=sum(r.quantity for r, _ in item_models),
    )


def add_item_to_cart(db: Session, user: User, req: CartAddItemRequest) -> CartOut:
    dish = db.get(Dish, req.dish_id)
    if not dish:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {req.dish_id} not found")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found")

    is_open, open_reason = evaluate_restaurant_open(restaurant)
    if not is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)

    diet, allergens = get_user_restrictions(db, user)
    verdict = evaluate_dish_safety(
        db=db,
        dish=dish,
        user_diet=diet,
        user_allergens=allergens,
        user_id=user.id,
        persist_audit=True,
    )
    if verdict["status"] == "BLOCKED":
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="cart_add_blocked_safety",
                resource_type="dish",
                resource_id=dish.id,
                outcome="blocked",
                details_json={"reason": verdict["reason"], "diet": diet, "allergens": allergens},
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=verdict["reason"])

    if verdict["status"] == "UNKNOWN" and not req.acknowledge_unknown_allergen:
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="cart_add_unknown_allergen_blocked",
                resource_type="dish",
                resource_id=dish.id,
                outcome="blocked",
                details_json={"reason": verdict["reason"], "allergens": allergens},
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"SAFETY_UNKNOWN_REQUIRES_ACK: {verdict['reason']} "
                "Cannot treat missing allergen declaration as proof of safety."
            ),
        )

    active_cart = (
        db.query(Cart)
        .filter(Cart.user_id == user.id, Cart.status == "ACTIVE")
        .order_by(Cart.created_at.desc())
        .first()
    )
    if active_cart and active_cart.restaurant_id and active_cart.restaurant_id != restaurant.id:
        existing_count = db.query(CartItem).filter(CartItem.cart_id == active_cart.id).count()
        if existing_count > 0 and not req.replace_existing_restaurant_cart:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Cart already contains items from restaurant {active_cart.restaurant_id}. "
                    "Clear cart or use multi-restaurant planning to order from multiple restaurants."
                ),
            )

    # Budget guardrail: compute the projected payable total BEFORE mutating the cart.
    projected_total, _ = projected_total_after_add(
        db,
        user,
        dish,
        req.quantity,
        replace_existing_restaurant_cart=req.replace_existing_restaurant_cart,
    )
    enforce_budget(
        db,
        user,
        projected_total,
        stage="cart_add",
        resource_type="cart",
        resource_id=active_cart.id if active_cart else None,
        details={"dish_id": dish.id, "quantity": req.quantity, "restaurant_id": restaurant.id},
    )

    cart = get_or_create_active_cart(db, user.id, orchestration_session_id=req.orchestration_session_id)
    if cart.restaurant_id and cart.restaurant_id != restaurant.id:
        existing_count = db.query(CartItem).filter(CartItem.cart_id == cart.id).count()
        if existing_count > 0:
            if not req.replace_existing_restaurant_cart:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Cart already contains items from restaurant {cart.restaurant_id}. "
                        "Clear cart or use multi-restaurant planning to order from multiple restaurants."
                    ),
                )
            db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()

    cart.restaurant_id = restaurant.id
    if req.orchestration_session_id:
        cart.orchestration_session_id = req.orchestration_session_id

    existing_item = (
        db.query(CartItem)
        .filter(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing_item:
        existing_item.quantity += req.quantity
        existing_item.unit_price_snapshot = dish.price
        if req.notes is not None:
            existing_item.notes = req.notes
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=req.quantity,
                unit_price_snapshot=dish.price,
                notes=req.notes,
            )
        )

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="cart_add_item",
            resource_type="cart",
            resource_id=cart.id,
            outcome="success",
            details_json={"dish_id": dish.id, "quantity": req.quantity, "safety_status": verdict["status"]},
        )
    )
    db.commit()
    return build_cart_response(db, user, cart)


def update_cart_item(db: Session, user: User, item_id: str, req: CartUpdateItemRequest) -> CartOut:
    item = db.get(CartItem, item_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")
    cart = db.get(Cart, item.cart_id)
    if not cart or cart.user_id != user.id or cart.status != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden cart access")

    old_qty = item.quantity
    dish_id = item.dish_id

    # Budget guardrail: compute projected payable total BEFORE mutating the item (removals are always allowed).
    if req.quantity > 0:
        projected_total, _ = projected_total_after_update(db, user, item, req.quantity)
        enforce_budget(
            db,
            user,
            projected_total,
            stage="cart_update",
            resource_type="cart",
            resource_id=cart.id,
            details={"cart_item_id": item_id, "dish_id": dish_id, "new_quantity": req.quantity},
        )

    if req.quantity == 0:
        db.delete(item)
        db.flush()
        remaining = db.query(CartItem).filter(CartItem.cart_id == cart.id).count()
        if remaining == 0:
            cart.restaurant_id = None
    else:
        item.quantity = req.quantity
        if req.notes is not None:
            item.notes = req.notes

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="cart_remove_item" if req.quantity == 0 else "cart_update_item",
            resource_type="cart",
            resource_id=cart.id,
            outcome="success",
            details_json={"cart_item_id": item_id, "dish_id": dish_id, "old_quantity": old_qty, "new_quantity": req.quantity},
        )
    )
    db.commit()
    return build_cart_response(db, user, cart)


def delete_cart_item(db: Session, user: User, item_id: str) -> CartOut:
    item = db.get(CartItem, item_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")
    cart = db.get(Cart, item.cart_id)
    if not cart or cart.user_id != user.id or cart.status != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden cart access")

    old_qty = item.quantity
    dish_id = item.dish_id
    db.delete(item)
    db.flush()
    remaining = db.query(CartItem).filter(CartItem.cart_id == cart.id).count()
    if remaining == 0:
        cart.restaurant_id = None
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="cart_remove_item",
            resource_type="cart",
            resource_id=cart.id,
            outcome="success",
            details_json={"cart_item_id": item_id, "dish_id": dish_id, "removed_quantity": old_qty},
        )
    )
    db.commit()
    return build_cart_response(db, user, cart)

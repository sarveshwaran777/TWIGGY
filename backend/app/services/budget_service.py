from __future__ import annotations

from typing import Any, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.models.agents_mcp import AuditLog
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem

DEFAULT_BUDGET_INR = 500


def get_user_budget(db: Session, user: User) -> int:
    """Return the customer's authoritative default budget (INR) from their profile."""
    profile = db.get(UserProfile, user.id)
    if profile is not None and getattr(profile, "default_budget", None) is not None:
        return int(profile.default_budget)
    return DEFAULT_BUDGET_INR


def payable_total(subtotal: int, tax_amount: int, delivery_fee: int, discount_amount: int = 0) -> int:
    """Payable cart total = subtotal + tax + delivery fee - discount."""
    return max(0, int(subtotal) + int(tax_amount) + int(delivery_fee) - int(discount_amount))


def project_cart_total(
    db: Session,
    user: User,
    restaurant: Optional[Restaurant],
    lines: Sequence[tuple[Dish, int, int]],
) -> int:
    """Project the payable cart total for a prospective (dish, quantity, unit_price) cart without mutating DB."""
    if not lines or restaurant is None:
        return 0
    profile = db.get(UserProfile, user.id)
    city = profile.city if profile else "Bengaluru"
    subtotal = sum(int(unit_price) * int(qty) for _, qty, unit_price in lines)
    max_prep = max(int(dish.prep_minutes) for dish, _, _ in lines)
    eta_info = compute_eta_and_delivery_fee(
        prep_minutes=max_prep,
        rest_lat=restaurant.lat,
        rest_lng=restaurant.lng,
        user_lat=profile.lat if profile else None,
        user_lng=profile.lng if profile else None,
        user_city=city,
        subtotal=subtotal,
    )
    tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
    return payable_total(subtotal, tax_amount, eta_info["delivery_fee"], 0)


def _get_active_cart(db: Session, user_id: str) -> Optional[Cart]:
    return (
        db.query(Cart)
        .filter(Cart.user_id == user_id, Cart.status == "ACTIVE")
        .order_by(Cart.created_at.desc())
        .first()
    )


def projected_total_after_add(
    db: Session,
    user: User,
    dish: Dish,
    quantity: int,
    *,
    replace_existing_restaurant_cart: bool = False,
) -> tuple[int, Optional[str]]:
    """Project payable total after adding `quantity` of `dish` to the active cart (no DB mutation)."""
    cart = _get_active_cart(db, user.id)
    cart_id: Optional[str] = None
    lines: list[tuple[Dish, int, int]] = []
    if cart is None:
        lines = [(dish, int(quantity), int(dish.price))]
    else:
        cart_id = cart.id
        if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
            # Caller is responsible for rejecting a cross-restaurant conflict when replacement is not requested.
            lines = [(dish, int(quantity), int(dish.price))]
        else:
            merged = False
            for row in db.query(CartItem).filter(CartItem.cart_id == cart.id).all():
                row_dish = db.get(Dish, row.dish_id)
                if row_dish is None:
                    continue
                if row.dish_id == dish.id:
                    lines.append((row_dish, int(row.quantity) + int(quantity), int(dish.price)))
                    merged = True
                else:
                    lines.append((row_dish, int(row.quantity), int(row.unit_price_snapshot)))
            if not merged:
                lines.append((dish, int(quantity), int(dish.price)))
    restaurant = db.get(Restaurant, dish.restaurant_id)
    return project_cart_total(db, user, restaurant, lines), cart_id


def projected_total_after_update(
    db: Session,
    user: User,
    item: CartItem,
    new_quantity: int,
) -> tuple[int, Optional[str]]:
    """Project payable total after changing one cart item quantity (no DB mutation)."""
    cart = db.get(Cart, item.cart_id)
    if cart is None:
        return 0, None
    lines: list[tuple[Dish, int, int]] = []
    for row in db.query(CartItem).filter(CartItem.cart_id == cart.id).all():
        row_dish = db.get(Dish, row.dish_id)
        if row_dish is None:
            continue
        qty = int(new_quantity) if row.id == item.id else int(row.quantity)
        lines.append((row_dish, qty, int(row.unit_price_snapshot)))
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    return project_cart_total(db, user, restaurant, lines), cart.id


def enforce_budget(
    db: Session,
    user: User,
    proposed_total: int,
    *,
    stage: str,
    resource_type: str = "cart",
    resource_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    audit_action: str = "budget_blocked",
) -> None:
    """Hard-block operations whose projected payable total exceeds the profile default budget (422 + AuditLog)."""
    budget = get_user_budget(db, user)
    proposed = int(proposed_total)
    if proposed <= budget:
        return
    over_by = proposed - budget
    remaining = max(0, budget - proposed)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action=audit_action,
            resource_type=resource_type,
            resource_id=resource_id or "budget",
            outcome="blocked",
            details_json={
                "stage": stage,
                "budget": budget,
                "projected_total": proposed,
                "over_by": over_by,
                "remaining_budget": remaining,
                **(details or {}),
            },
        )
    )
    db.commit()
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=(
            f"BUDGET_EXCEEDED: Projected payable total Rs {proposed} exceeds your budget of Rs {budget} "
            f"(over by Rs {over_by}; remaining budget Rs {remaining}). "
            "Reduce items or quantity, or update your default budget."
        ),
    )

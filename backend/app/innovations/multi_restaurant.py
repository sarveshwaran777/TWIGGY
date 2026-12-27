from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.intelligence import MultiRestaurantSession


def create_multi_restaurant_plan(
    db: Session,
    user: User,
    meal_goal: str,
    total_budget: int,
    dish_ids: Optional[list[str]] = None,
    cuisines: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Plan a multi-merchant meal while preserving the single-restaurant cart/order contract."""
    profile = db.get(UserProfile, user.id)
    city = profile.city if profile else "Bengaluru"
    diet, allergens = get_user_restrictions(db, user)

    selected_dishes: list[Dish] = []
    if dish_ids:
        for did in dish_ids:
            d = db.get(Dish, did)
            if not d:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {did} not found")
            rest = db.get(Restaurant, d.restaurant_id)
            if not rest or not rest.is_open:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Restaurant for {did} is closed")
            safety = evaluate_dish_safety(db, d, diet, allergens, user.id, persist_audit=True)
            if safety["status"] != "PASS":
                db.commit()
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=safety["reason"])
            selected_dishes.append(d)
    else:
        target_cuisines = cuisines or ["South Indian", "Desserts"]
        seen_rests: set[str] = set()
        remaining = total_budget
        for cuis in target_cuisines:
            rests = (
                db.query(Restaurant)
                .filter(
                    Restaurant.city.ilike(city),
                    Restaurant.is_open == True,  # noqa: E712
                    Restaurant.cuisine.ilike(f"%{cuis.strip()}%"),
                )
                .order_by(Restaurant.rating.desc())
                .all()
            )
            picked = None
            for r in rests:
                if r.id in seen_rests:
                    continue
                for d in db.query(Dish).filter(Dish.restaurant_id == r.id).order_by(Dish.price.asc()).all():
                    if d.price > remaining:
                        continue
                    safety = evaluate_dish_safety(db, d, diet, allergens, user.id, persist_audit=False)
                    if safety["status"] == "PASS":
                        picked = d
                        break
                if picked:
                    seen_rests.add(r.id)
                    selected_dishes.append(picked)
                    remaining = max(0, remaining - picked.price)
                    break

    if not selected_dishes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No safe open multi-restaurant dishes found in {city} within ₹{total_budget}.",
        )

    # Group dishes by restaurant -> separate independent merchant baskets
    by_rest: dict[str, list[Dish]] = {}
    for d in selected_dishes:
        by_rest.setdefault(d.restaurant_id, []).append(d)

    merchant_baskets: list[dict[str, Any]] = []
    combined_total = 0
    max_eta = 0

    for rid, r_dishes in by_rest.items():
        rest = db.get(Restaurant, rid)
        assert rest is not None
        subtotal = sum(d.price for d in r_dishes)
        eta_info = compute_eta_and_delivery_fee(
            prep_minutes=max(d.prep_minutes for d in r_dishes),
            rest_lat=rest.lat,
            rest_lng=rest.lng,
            user_lat=profile.lat if profile else None,
            user_lng=profile.lng if profile else None,
            user_city=city,
            subtotal=subtotal,
        )
        tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
        total = subtotal + tax_amount + eta_info["delivery_fee"]
        combined_total += total
        max_eta = max(max_eta, eta_info["eta_minutes"])
        merchant_baskets.append(
            {
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "cuisine": rest.cuisine,
                "items": [{"dish_id": d.id, "name": d.name, "price": d.price, "safety_status": "PASS"} for d in r_dishes],
                "subtotal": subtotal,
                "tax_amount": tax_amount,
                "delivery_fee": eta_info["delivery_fee"],
                "basket_total": total,
                "prep_minutes": eta_info["prep_minutes"],
                "travel_minutes": eta_info["travel_minutes"],
                "eta_minutes": eta_info["eta_minutes"],
                "requires_separate_confirmation": True,
            }
        )

    session_id = f"orch_{uuid.uuid4().hex[:16]}"
    plan_payload = {
        "merchant_baskets": merchant_baskets,
        "within_budget": combined_total <= total_budget,
        "single_restaurant_contract_preserved": True,
    }
    session_row = MultiRestaurantSession(
        id=session_id,
        user_id=user.id,
        city=city,
        meal_goal=meal_goal,
        total_budget=total_budget,
        combined_total=combined_total,
        max_eta_minutes=max_eta,
        status="PLANNED",
        plan_payload=plan_payload,
    )
    db.add(session_row)
    db.commit()

    return {
        "orchestration_session_id": session_id,
        "city": city,
        "meal_goal": meal_goal,
        "total_budget": total_budget,
        "combined_total": combined_total,
        "within_budget": combined_total <= total_budget,
        "max_eta_minutes": max_eta,
        "merchant_count": len(merchant_baskets),
        "merchant_baskets": merchant_baskets,
        "single_restaurant_contract_note": (
            "Each merchant basket converts into its own independent single-restaurant cart and order confirmation "
            "linked by orchestration_session_id."
        ),
    }

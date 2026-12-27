from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions, preload_dish_provenance
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.services.order_service import _compute_promo_discount


PROMOS = ["GENIE15", "FREEDEL", "FLAT50", None]


def optimize_budget_meal(
    db: Session,
    user: User,
    budget: int,
    cuisine: Optional[str] = None,
    max_eta_minutes: Optional[int] = None,
    min_items: int = 1,
    max_items: int = 2,
) -> dict[str, Any]:
    """Solve multi-objective budget optimization across dish price, delivery fees, promos, ETA, and quality."""
    profile = db.get(UserProfile, user.id)
    city = profile.city if profile else "Bengaluru"
    diet, allergens = get_user_restrictions(db, user)

    rest_q = db.query(Restaurant).filter(Restaurant.city.ilike(city), Restaurant.is_open == True)  # noqa: E712
    if cuisine:
        rest_q = rest_q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    restaurants = rest_q.all()
    if not restaurants:
        return {"city": city, "budget": budget, "diet": diet, "allergens": allergens, "solutions": []}

    rest_ids = [r.id for r in restaurants]
    all_dishes = (
        db.query(Dish)
        .filter(Dish.restaurant_id.in_(rest_ids), Dish.price <= budget)
        .order_by(Dish.price.asc())
        .all()
    )
    prov_map = preload_dish_provenance(db, all_dishes)
    dishes_by_rest: dict[str, list[Dish]] = {}
    for d in all_dishes:
        dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    options: list[dict[str, Any]] = []
    for rest in restaurants:
        dishes = dishes_by_rest.get(rest.id, [])
        safe_dishes = []
        for d in dishes:
            verdict = evaluate_dish_safety(
                db, d, diet, allergens, user.id, persist_audit=False, provenance=prov_map.get(d.id)
            )
            if verdict["status"] == "PASS":
                safe_dishes.append(d)
        if not safe_dishes:
            continue

        # Single-item and two-item bundles per restaurant
        bundles: list[list[Dish]] = [[d] for d in safe_dishes[:10]]
        if max_items >= 2 and len(safe_dishes) >= 2:
            for i in range(min(5, len(safe_dishes))):
                for j in range(i + 1, min(6, len(safe_dishes))):
                    if safe_dishes[i].price + safe_dishes[j].price <= budget + 100:
                        bundles.append([safe_dishes[i], safe_dishes[j]])

        for bundle in bundles:
            if len(bundle) < min_items:
                continue
            subtotal = sum(d.price for d in bundle)
            max_prep = max(d.prep_minutes for d in bundle)
            eta_info = compute_eta_and_delivery_fee(
                prep_minutes=max_prep,
                rest_lat=rest.lat,
                rest_lng=rest.lng,
                user_lat=profile.lat if profile else None,
                user_lng=profile.lng if profile else None,
                user_city=city,
                subtotal=subtotal,
            )
            if max_eta_minutes is not None and eta_info["eta_minutes"] > max_eta_minutes:
                continue

            best_promo = None
            best_discount = 0
            for code in PROMOS:
                disc = _compute_promo_discount(subtotal, eta_info["delivery_fee"], code)
                if disc > best_discount:
                    best_discount = disc
                    best_promo = code

            tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
            net_total = max(0, subtotal + tax_amount + eta_info["delivery_fee"] - best_discount)
            if net_total > budget:
                continue

            avg_rating = sum(d.rating for d in bundle) / len(bundle)
            savings_ratio = (best_discount + (45 - eta_info["delivery_fee"])) / max(1, budget)
            budget_efficiency = 1.0 - (net_total / max(1, budget)) * 0.5
            eta_score = max(0.1, 1.0 - eta_info["eta_minutes"] / 60.0)
            quality_score = (avg_rating * 0.5 + rest.rating * 0.5) / 5.0
            objective_score = round(
                0.35 * budget_efficiency + 0.25 * quality_score + 0.20 * eta_score + 0.20 * min(1.0, savings_ratio + 0.4),
                4,
            )

            options.append(
                {
                    "restaurant_id": rest.id,
                    "restaurant_name": rest.name,
                    "cuisine": rest.cuisine,
                    "restaurant_rating": rest.rating,
                    "items": [
                        {
                            "dish_id": d.id,
                            "name": d.name,
                            "price": d.price,
                            "rating": d.rating,
                            "veg_type": d.veg_type,
                        }
                        for d in bundle
                    ],
                    "subtotal": subtotal,
                    "tax_amount": tax_amount,
                    "delivery_fee": eta_info["delivery_fee"],
                    "recommended_promo": best_promo,
                    "discount_amount": best_discount,
                    "net_total": net_total,
                    "budget_remaining": budget - net_total,
                    "eta_minutes": eta_info["eta_minutes"],
                    "objective_score": objective_score,
                    "economic_rationale": (
                        f"Subtotal ₹{subtotal} + GST ₹{tax_amount} + Delivery ₹{eta_info['delivery_fee']} "
                        f"- Discount ₹{best_discount} = ₹{net_total} (no hidden charges; within ₹{budget} budget, "
                        f"ETA {eta_info['eta_minutes']} min at {rest.rating}★ quality)."
                    ),
                }
            )

    options.sort(key=lambda x: x["objective_score"], reverse=True)
    return {
        "city": city,
        "budget": budget,
        "diet": diet,
        "allergens": allergens,
        "solutions": options[:6],
    }

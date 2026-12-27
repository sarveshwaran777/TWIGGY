from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.innovations.allergy_shield import evaluate_dish_safety, evaluate_restaurant_open, get_user_restrictions
from app.innovations.food_intelligence import recommend_dishes
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant


def search_dishes_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    profile = db.get(UserProfile, user.id)
    city = str(args.get("city") or (profile.city if profile else "Bengaluru"))
    query = str(args.get("query") or "").strip()
    max_price = args.get("max_price")
    max_spice = args.get("max_spice")
    limit = min(int(args.get("limit") or 8), 20)

    diet, allergens = get_user_restrictions(db, user)
    q = (
        db.query(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .filter(Restaurant.city.ilike(city), Restaurant.is_open == True)  # noqa: E712
    )
    if query:
        q = q.filter(Dish.name.ilike(f"%{query}%"))
    if max_price is not None:
        q = q.filter(Dish.price <= int(max_price))
    if max_spice is not None:
        q = q.filter(Dish.spice_level <= int(max_spice))

    rows = q.order_by(Dish.rating.desc(), Dish.price.asc()).limit(40).all()
    results = []
    for dish, rest in rows:
        verdict = evaluate_dish_safety(db, dish, user_diet=diet, user_allergens=allergens, persist_audit=False)
        if verdict["status"] != "PASS":
            continue
        results.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "cuisine": rest.cuisine,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
                "safety_status": verdict["status"],
            }
        )
        if len(results) >= limit:
            break

    return {"city": city, "diet": diet, "allergens_excluded": allergens, "dishes": results}


def check_availability_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    dish_id = str(args.get("dish_id") or "")
    dish = db.get(Dish, dish_id)
    if not dish:
        return {"available": False, "reason": f"Dish {dish_id} not found"}
    rest = db.get(Restaurant, dish.restaurant_id)
    if not rest:
        return {"available": False, "reason": "Restaurant not found"}
    is_open, open_reason = evaluate_restaurant_open(rest)
    diet, allergens = get_user_restrictions(db, user)
    verdict = evaluate_dish_safety(db, dish, user_diet=diet, user_allergens=allergens, persist_audit=False)
    return {
        "available": is_open and verdict["status"] == "PASS",
        "dish_id": dish.id,
        "dish_name": dish.name,
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "restaurant_is_open": is_open,
        "open_reason": open_reason,
        "current_price": dish.price,
        "safety_status": verdict["status"],
        "safety_reason": verdict["reason"],
    }


def recommend_food_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    query_text = str(args.get("query") or args.get("message") or "vegetarian dinner")
    try:
        res = recommend_dishes(
            db=db,
            user=user,
            query_text=query_text,
            city_override=args.get("city"),
            max_budget_override=int(args["max_budget"]) if args.get("max_budget") is not None else None,
            max_eta_override=int(args["max_eta"]) if args.get("max_eta") is not None else None,
            cuisine_override=args.get("cuisine"),
            limit=min(int(args.get("limit") or 5), 10),
        )
        return res
    except HTTPException as exc:
        return {"recommendations": [], "error": exc.detail}

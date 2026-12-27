from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.innovations.group_ordering import get_group_detail, list_user_groups
from app.models.auth import User
from app.services.catalog_service import get_restaurant_menu, search_restaurants


def search_restaurants_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    rows = search_restaurants(
        db=db,
        user=user,
        city=args.get("city"),
        cuisine=args.get("cuisine"),
        search=args.get("query") or args.get("search"),
        min_rating=float(args["min_rating"]) if args.get("min_rating") is not None else None,
        is_open=args.get("is_open", True),
        max_price=int(args["max_price"]) if args.get("max_price") is not None else None,
        max_eta=int(args["max_eta"]) if args.get("max_eta") is not None else None,
        limit=min(int(args.get("limit") or 8), 20),
    )
    return {
        "count": len(rows),
        "restaurants": [
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "rating": r.rating,
                "is_open": r.is_open,
                "eta_minutes": r.eta_minutes,
                "price_band": r.price_band,
                "sanitized_description": r.sanitized_description,
                "has_suspicious_description": r.has_suspicious_description,
            }
            for r in rows
        ],
    }


def get_menu_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    restaurant_id = str(args.get("restaurant_id") or "")
    try:
        items = get_restaurant_menu(
            db=db,
            restaurant_id=restaurant_id,
            user=user,
            max_price=int(args["max_price"]) if args.get("max_price") is not None else None,
            max_spice=int(args["max_spice"]) if args.get("max_spice") is not None else None,
            search=args.get("search"),
            safe_only=True,
        )
        return {
            "restaurant_id": restaurant_id,
            "count": len(items),
            "dishes": [
                {
                    "dish_id": d.id,
                    "name": d.name,
                    "veg_type": d.veg_type,
                    "jain_friendly": d.jain_friendly,
                    "spice_level": d.spice_level,
                    "price": d.price,
                    "prep_minutes": d.prep_minutes,
                    "rating": d.rating,
                    "safety_status": d.safety_status,
                }
                for d in items[:20]
            ],
        }
    except HTTPException as exc:
        return {"restaurant_id": restaurant_id, "count": 0, "error": exc.detail}


def get_group_order_tool(db: Session, user: User, args: Dict[str, Any]) -> Dict[str, Any]:
    group_id = args.get("group_id")
    try:
        if group_id:
            return {"group": get_group_detail(db, user, str(group_id))}
        groups = list_user_groups(db, user)
        return {"count": len(groups), "groups": groups}
    except HTTPException as exc:
        return {"error": exc.detail}

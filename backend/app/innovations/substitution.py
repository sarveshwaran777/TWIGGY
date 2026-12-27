from __future__ import annotations

import math
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions, preload_dish_provenance
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, DishSafetyMetadata, Restaurant
from app.models.commerce import Cart, CartItem
from app.models.intelligence import SubstitutionCandidate
from app.services.cart_service import build_cart_response, get_or_create_active_cart


def _vec_cosine(v1: dict[str, float], v2: dict[str, float]) -> float:
    if not v1 or not v2:
        return 0.0
    common = set(v1.keys()) & set(v2.keys())
    dot = sum(v1[k] * v2[k] for k in common)
    n1 = math.sqrt(sum(x * x for x in v1.values())) or 1.0
    n2 = math.sqrt(sum(x * x for x in v2.values())) or 1.0
    return round(dot / (n1 * n2), 4)


def search_substitutions(
    db: Session,
    user: User,
    original_dish_id: str,
    request_reason: str = "less spicy",
    same_restaurant_only: bool = False,
    limit: int = 5,
) -> dict[str, Any]:
    """Find constraint-preserving substitutions without mutating the cart until approved."""
    orig_dish = db.get(Dish, original_dish_id)
    if not orig_dish:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {original_dish_id} not found")
    orig_rest = db.get(Restaurant, orig_dish.restaurant_id)
    orig_meta = db.get(DishSafetyMetadata, orig_dish.id)

    profile = db.get(UserProfile, user.id)
    city = profile.city if profile else (orig_rest.city if orig_rest else "Bengaluru")
    diet, allergens = get_user_restrictions(db, user)

    reason_lower = request_reason.lower()
    want_less_spicy = any(w in reason_lower for w in ["less spicy", "mild", "not spicy", "lower spice"])
    want_cheaper = any(w in reason_lower for w in ["cheap", "budget", "lower price", "affordable"])
    want_jain = "jain" in reason_lower

    query = db.query(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).filter(
        Restaurant.is_open == True,  # noqa: E712
        Dish.id != orig_dish.id,
    )
    if same_restaurant_only:
        query = query.filter(Dish.restaurant_id == orig_dish.restaurant_id)
    else:
        query = query.filter(Restaurant.city.ilike(city))

    pool = query.all()
    prov_map = preload_dish_provenance(db, [orig_dish, *pool])
    orig_prov = prov_map.get(orig_dish.id, {})
    cand_rest_ids = list({c.restaurant_id for c in pool})
    rest_map = (
        {r.id: r for r in db.query(Restaurant).filter(Restaurant.id.in_(cand_rest_ids)).all()}
        if cand_rest_ids
        else {}
    )
    scored: list[dict[str, Any]] = []
    for cand in pool:
        if want_less_spicy and cand.spice_level >= orig_dish.spice_level and cand.spice_level > 2:
            continue
        if want_cheaper and cand.price >= orig_dish.price:
            continue
        if want_jain and not cand.jain_friendly:
            continue

        cand_prov = prov_map.get(cand.id)
        safety = evaluate_dish_safety(
            db,
            cand,
            user_diet="jain" if want_jain else diet,
            user_allergens=allergens,
            user_id=user.id,
            persist_audit=False,
            provenance=cand_prov,
        )
        if safety["status"] != "PASS":
            continue

        cand_rest = rest_map.get(cand.restaurant_id)
        sim = _vec_cosine(orig_prov.get("semantic_vector", {}), cand_prov.get("semantic_vector", {}) if cand_prov else {})
        same_rest_bonus = 0.25 if cand.restaurant_id == orig_dish.restaurant_id else 0.0
        same_cuisine_bonus = 0.2 if cand_rest and orig_rest and cand_rest.cuisine == orig_rest.cuisine else 0.0
        spice_bonus = 0.2 if (want_less_spicy and cand.spice_level < orig_dish.spice_level) else 0.0
        price_bonus = 0.15 if (want_cheaper and cand.price < orig_dish.price) else 0.0
        rank_score = sim * 0.5 + same_rest_bonus + same_cuisine_bonus + spice_bonus + price_bonus

        scored.append(
            {
                "dish": cand,
                "restaurant": cand_rest,
                "similarity": round(min(1.0, sim + (0.2 if same_cuisine_bonus else 0.0)), 4),
                "rank_score": rank_score,
                "safety": safety,
            }
        )

    scored.sort(key=lambda x: x["rank_score"], reverse=True)
    top = scored[:limit]

    candidates_out: list[dict[str, Any]] = []
    for entry in top:
        cand: Dish = entry["dish"]
        cand_rest: Optional[Restaurant] = entry["restaurant"]
        rec = SubstitutionCandidate(
            user_id=user.id,
            original_dish_id=orig_dish.id,
            candidate_dish_id=cand.id,
            request_reason=request_reason,
            similarity_score=entry["similarity"],
            price_delta=cand.price - orig_dish.price,
            spice_delta=cand.spice_level - orig_dish.spice_level,
            safety_status=entry["safety"]["status"],
            approved_by_user=False,
        )
        db.add(rec)
        db.flush()
        candidates_out.append(
            {
                "candidate_record_id": rec.id,
                "candidate_dish_id": cand.id,
                "candidate_dish_name": cand.name,
                "restaurant_id": cand.restaurant_id,
                "restaurant_name": cand_rest.name if cand_rest else cand.restaurant_id,
                "cuisine": cand_rest.cuisine if cand_rest else "Unknown",
                "veg_type": cand.veg_type,
                "jain_friendly": cand.jain_friendly,
                "spice_level": cand.spice_level,
                "prep_minutes": cand.prep_minutes,
                "price": cand.price,
                "allergens": list(cand.allergens or []),
                "similarity_score": entry["similarity"],
                "price_delta": cand.price - orig_dish.price,
                "spice_delta": cand.spice_level - orig_dish.spice_level,
                "prep_delta": cand.prep_minutes - orig_dish.prep_minutes,
                "safety_status": entry["safety"]["status"],
                "cross_contamination_status": entry["safety"]["cross_contamination_status"],
                "comparison_summary": (
                    f"{cand.name} (Spice {cand.spice_level} vs {orig_dish.spice_level}, "
                    f"Prep {cand.prep_minutes}m vs {orig_dish.prep_minutes}m, "
                    f"Price ₹{cand.price} vs ₹{orig_dish.price}, {entry['safety']['status']})"
                ),
            }
        )

    db.commit()
    return {
        "original_dish": {
            "dish_id": orig_dish.id,
            "name": orig_dish.name,
            "restaurant_id": orig_dish.restaurant_id,
            "restaurant_name": orig_rest.name if orig_rest else orig_dish.restaurant_id,
            "cuisine": orig_rest.cuisine if orig_rest else "Unknown",
            "veg_type": orig_dish.veg_type,
            "jain_friendly": orig_dish.jain_friendly,
            "spice_level": orig_dish.spice_level,
            "prep_minutes": orig_dish.prep_minutes,
            "price": orig_dish.price,
            "allergens": list(orig_dish.allergens or []),
        },
        "request_reason": request_reason,
        "preserved_constraints": {"diet": diet, "allergens": allergens},
        "candidates": candidates_out,
        "requires_user_approval": True,
    }


def approve_substitution(
    db: Session,
    user: User,
    candidate_record_id: str,
    replace_in_cart: bool = True,
) -> dict[str, Any]:
    """Apply an explicit user-approved substitution to the active cart."""
    rec = db.get(SubstitutionCandidate, candidate_record_id)
    if not rec or rec.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Substitution candidate not found")

    cand_dish = db.get(Dish, rec.candidate_dish_id)
    if not cand_dish:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate dish missing")
    cand_rest = db.get(Restaurant, cand_dish.restaurant_id)
    if not cand_rest or not cand_rest.is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate restaurant is closed")

    diet, allergens = get_user_restrictions(db, user)
    safety = evaluate_dish_safety(db, cand_dish, diet, allergens, user.id, persist_audit=True)
    if safety["status"] != "PASS":
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=safety["reason"])

    rec.approved_by_user = True
    cart_out = None
    if replace_in_cart:
        cart = get_or_create_active_cart(db, user.id)
        old_item = (
            db.query(CartItem)
            .filter(CartItem.cart_id == cart.id, CartItem.dish_id == rec.original_dish_id)
            .first()
        )
        qty = old_item.quantity if old_item else 1
        if old_item:
            db.delete(old_item)
            db.flush()
        if cart.restaurant_id and cart.restaurant_id != cand_dish.restaurant_id:
            db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
        cart.restaurant_id = cand_dish.restaurant_id
        existing_cand = (
            db.query(CartItem)
            .filter(CartItem.cart_id == cart.id, CartItem.dish_id == cand_dish.id)
            .first()
        )
        if existing_cand:
            existing_cand.quantity += qty
            existing_cand.unit_price_snapshot = cand_dish.price
        else:
            db.add(
                CartItem(
                    cart_id=cart.id,
                    dish_id=cand_dish.id,
                    quantity=qty,
                    unit_price_snapshot=cand_dish.price,
                    notes=f"Substituted from {rec.original_dish_id} ({rec.request_reason})",
                )
            )
        db.commit()
        cart_out = build_cart_response(db, user, cart)
    else:
        db.commit()

    return {
        "status": "approved",
        "candidate_record_id": rec.id,
        "substituted_with": cand_dish.id,
        "cart": cart_out.model_dump() if cart_out else None,
    }

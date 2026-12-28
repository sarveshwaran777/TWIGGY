from __future__ import annotations

from typing import Any, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.core.injection import inspect_untrusted_text
from app.innovations.allergy_shield import (
    evaluate_dish_safety,
    get_user_restrictions,
    preload_dish_provenance,
)
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant, RestaurantDataVersion
from app.models.intelligence import TrustAssessment
from app.schemas.commerce import DishOut, RestaurantOut


def _latest_trust_scores(db: Session) -> dict[str, float]:
    cached = cache_bus.get_sync("trust:latest_scores")
    if isinstance(cached, dict):
        return cached
    rows = db.query(TrustAssessment).order_by(TrustAssessment.assessed_at.desc()).all()
    scores: dict[str, float] = {}
    for row in rows:
        if row.restaurant_id not in scores:
            scores[row.restaurant_id] = float(row.overall_score)
    cache_bus.set_sync("trust:latest_scores", scores, ttl_seconds=settings.CACHE_TTL_SEARCH_SECONDS)
    return scores


def _load_restaurant_versions(db: Session, rest_ids: list[str]) -> dict[str, dict[str, Any]]:
    cached = cache_bus.get_sync("catalog:rest_versions")
    if isinstance(cached, dict) and all(rid in cached for rid in rest_ids):
        return cached
    rows = (
        db.query(RestaurantDataVersion)
        .filter(RestaurantDataVersion.restaurant_id.in_(rest_ids) if rest_ids else True)
        .order_by(RestaurantDataVersion.imported_at.desc())
        .all()
    )
    versions: dict[str, dict[str, Any]] = dict(cached) if isinstance(cached, dict) else {}
    for row in rows:
        if row.restaurant_id not in versions:
            versions[row.restaurant_id] = {
                "has_suspicious_description": bool(row.has_suspicious_description),
                "suspicious_patterns": list(row.suspicious_patterns or []),
                "sanitized_description": row.sanitized_description,
            }
    if not rest_ids or len(versions) >= len(rest_ids):
        cache_bus.set_sync("catalog:rest_versions", versions, ttl_seconds=settings.CACHE_TTL_SEARCH_SECONDS)
    return versions


def _restaurant_to_out(
    r: Restaurant,
    user_lat: Optional[float],
    user_lng: Optional[float],
    user_city: str,
    trust_score: Optional[float] = None,
    ver_info: Optional[dict[str, Any]] = None,
) -> RestaurantOut:
    if ver_info is not None:
        has_inj = ver_info["has_suspicious_description"]
        patterns = list(ver_info["suspicious_patterns"])
        sanitized = ver_info["sanitized_description"]
    else:
        has_inj, patterns, sanitized = inspect_untrusted_text(r.description)

    eta_info = compute_eta_and_delivery_fee(
        prep_minutes=18,
        rest_lat=r.lat,
        rest_lng=r.lng,
        user_lat=user_lat,
        user_lng=user_lng,
        user_city=user_city,
    )
    return RestaurantOut(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        description=sanitized,
        sanitized_description=sanitized,
        has_suspicious_description=has_inj,
        suspicious_patterns=patterns,
        lat=r.lat,
        lng=r.lng,
        rating=r.rating,
        open_hours=r.open_hours,
        is_open=r.is_open,
        price_band=r.price_band,
        eta_minutes=eta_info["eta_minutes"],
        distance_km=eta_info["distance_km"],
        trust_score=trust_score,
    )


def _dish_to_out(
    db: Session,
    d: Dish,
    restaurant_name: Optional[str],
    user_diet: str,
    user_allergens: list[str],
    provenance: Optional[dict[str, Any]] = None,
) -> DishOut:
    safety = evaluate_dish_safety(
        db=db,
        dish=d,
        user_diet=user_diet,
        user_allergens=user_allergens,
        persist_audit=False,
        provenance=provenance,
    )
    inferred_tags = (
        list(provenance.get("inferred_risk_tags", []))
        if provenance is not None
        else list(safety.get("dish_information", {}).get("inferred_risk_tags", []))
    )
    return DishOut(
        id=d.id,
        restaurant_id=d.restaurant_id,
        restaurant_name=restaurant_name,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        spice_level=d.spice_level,
        allergens=list(d.allergens or []),
        inferred_risk_tags=inferred_tags,
        price=d.price,
        prep_minutes=d.prep_minutes,
        rating=d.rating,
        safety_status=safety["status"],
        cross_contamination_status=safety["cross_contamination_status"],
        safety_reason=safety["reason"],
    )


def search_restaurants(
    db: Session,
    user: Optional[User] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    search: Optional[str] = None,
    min_rating: Optional[float] = None,
    is_open: Optional[bool] = None,
    price_band: Optional[int] = None,
    diet: Optional[str] = None,
    exclude_allergens: Optional[list[str]] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RestaurantOut]:
    query = db.query(Restaurant)
    if city:
        query = query.filter(Restaurant.city.ilike(city.strip()))
    if cuisine:
        query = query.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if search:
        term = f"%{search.strip()}%"
        dish_matching_rest_ids = db.query(Dish.restaurant_id).filter(Dish.name.ilike(term))
        query = query.filter(
            (Restaurant.name.ilike(term))
            | (Restaurant.cuisine.ilike(term))
            | (Restaurant.city.ilike(term))
            | (Restaurant.id.in_(dish_matching_rest_ids))
        )
    if min_rating is not None:
        query = query.filter(Restaurant.rating >= min_rating)
    if is_open is not None:
        query = query.filter(Restaurant.is_open == is_open)
    if price_band is not None:
        query = query.filter(Restaurant.price_band <= price_band)

    eff_diet_param = None if (diet is not None and diet.strip().lower() == "all") else diet
    needs_dish_filter = bool(eff_diet_param or exclude_allergens or max_price is not None)
    needs_python_slice = needs_dish_filter or (max_eta is not None)
    ordered_q = query.order_by(Restaurant.is_open.desc(), Restaurant.rating.desc())
    if not needs_python_slice:
        sliced = ordered_q.offset(offset).limit(limit).all()
        restaurants = sliced
    else:
        restaurants = ordered_q.all()

    profile = db.get(UserProfile, user.id) if user else None
    user_lat = profile.lat if profile else None
    user_lng = profile.lng if profile else None
    user_city = city or (profile.city if profile else "Bengaluru")
    trust_scores = _latest_trust_scores(db)

    if restaurants and needs_dish_filter:
        user_diet = diet or (profile.diet if profile else "nonveg")
        allergens = (
            exclude_allergens
            if exclude_allergens is not None
            else (get_user_restrictions(db, user)[1] if user else [])
        )
        rest_ids = [r.id for r in restaurants]
        dish_q = db.query(Dish).filter(Dish.restaurant_id.in_(rest_ids))
        if max_price is not None:
            dish_q = dish_q.filter(Dish.price <= max_price)
        all_dishes = dish_q.all()
        prov_map = preload_dish_provenance(db, all_dishes)
        passing_rests: set[str] = set()
        for d in all_dishes:
            if d.restaurant_id in passing_rests:
                continue
            verdict = evaluate_dish_safety(
                db,
                d,
                user_diet=user_diet,
                user_allergens=allergens,
                persist_audit=False,
                provenance=prov_map.get(d.id),
            )
            if verdict["status"] == "PASS":
                passing_rests.add(d.restaurant_id)
        restaurants = [r for r in restaurants if r.id in passing_rests]

    if max_eta is not None:
        all_ids = [r.id for r in restaurants]
        all_vers = _load_restaurant_versions(db, all_ids) if all_ids else {}
        outs = [
            _restaurant_to_out(
                r,
                user_lat,
                user_lng,
                user_city,
                trust_scores.get(r.id),
                ver_info=all_vers.get(r.id),
            )
            for r in restaurants
        ]
        outs = [o for o in outs if o.eta_minutes is not None and o.eta_minutes <= max_eta]
        return outs[offset : offset + limit]

    if needs_dish_filter:
        sliced = restaurants[offset : offset + limit]

    sliced_ids = [r.id for r in sliced]
    ver_map = _load_restaurant_versions(db, sliced_ids) if sliced_ids else {}
    return [
        _restaurant_to_out(
            r,
            user_lat,
            user_lng,
            user_city,
            trust_scores.get(r.id),
            ver_info=ver_map.get(r.id),
        )
        for r in sliced
    ]


def get_restaurant_detail(db: Session, restaurant_id: str, user: Optional[User] = None) -> RestaurantOut:
    r = db.get(Restaurant, restaurant_id)
    if not r:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Restaurant {restaurant_id} not found")
    profile = db.get(UserProfile, user.id) if user else None
    trust_scores = _latest_trust_scores(db)
    ver_map = _load_restaurant_versions(db, [r.id])
    return _restaurant_to_out(
        r,
        profile.lat if profile else None,
        profile.lng if profile else None,
        profile.city if profile else r.city,
        trust_scores.get(r.id),
        ver_info=ver_map.get(r.id),
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    user: Optional[User] = None,
    diet: Optional[str] = None,
    exclude_allergens: Optional[list[str]] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_spice: Optional[int] = None,
    jain_only: Optional[bool] = None,
    search: Optional[str] = None,
    safe_only: bool = False,
) -> list[DishOut]:
    r = db.get(Restaurant, restaurant_id)
    if not r:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Restaurant {restaurant_id} not found")

    # Cache unfiltered restaurant dishes in cache_bus while always executing live safety verdict per user
    cached_rows = cache_bus.get_sync(f"catalog:menu:{restaurant_id}")
    if isinstance(cached_rows, list) and not (max_price or min_rating or max_spice is not None or jain_only or search):
        dishes = [
            Dish(
                id=row["id"],
                restaurant_id=row["restaurant_id"],
                name=row["name"],
                veg_type=row["veg_type"],
                jain_friendly=row["jain_friendly"],
                spice_level=row["spice_level"],
                allergens=row["allergens"],
                price=row["price"],
                prep_minutes=row["prep_minutes"],
                rating=row["rating"],
            )
            for row in cached_rows
        ]
    else:
        query = db.query(Dish).filter(Dish.restaurant_id == restaurant_id)
        if max_price is not None:
            query = query.filter(Dish.price <= max_price)
        if min_rating is not None:
            query = query.filter(Dish.rating >= min_rating)
        if max_spice is not None:
            query = query.filter(Dish.spice_level <= max_spice)
        if jain_only:
            query = query.filter(Dish.jain_friendly == True)  # noqa: E712
        if search:
            query = query.filter(Dish.name.ilike(f"%{search.strip()}%"))
        dishes = query.order_by(Dish.rating.desc(), Dish.price.asc()).all()

        if not (max_price or min_rating or max_spice is not None or jain_only or search):
            cache_bus.set_sync(
                f"catalog:menu:{restaurant_id}",
                [
                    {
                        "id": d.id,
                        "restaurant_id": d.restaurant_id,
                        "name": d.name,
                        "veg_type": d.veg_type,
                        "jain_friendly": bool(d.jain_friendly),
                        "spice_level": d.spice_level,
                        "allergens": list(d.allergens or []),
                        "price": d.price,
                        "prep_minutes": d.prep_minutes,
                        "rating": d.rating,
                    }
                    for d in dishes
                ],
                ttl_seconds=settings.CACHE_TTL_MENU_SECONDS,
            )

    if user:
        prof_diet, prof_allergens = get_user_restrictions(db, user)
    else:
        prof_diet, prof_allergens = ("nonveg", [])

    active_diet = diet or prof_diet
    active_allergens = exclude_allergens if exclude_allergens is not None else prof_allergens
    prov_map = preload_dish_provenance(db, dishes)

    results: list[DishOut] = []
    for d in dishes:
        out = _dish_to_out(db, d, r.name, active_diet, active_allergens, provenance=prov_map.get(d.id))
        if safe_only and out.safety_status != "PASS":
            continue
        results.append(out)
    return results


def get_dish_detail(db: Session, dish_id: str, user: Optional[User] = None) -> DishOut:
    d = db.get(Dish, dish_id)
    if not d:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {dish_id} not found")
    r = db.get(Restaurant, d.restaurant_id)
    if user:
        diet, allergens = get_user_restrictions(db, user)
    else:
        diet, allergens = ("nonveg", [])
    prov_map = preload_dish_provenance(db, [d])
    return _dish_to_out(db, d, r.name if r else None, diet, allergens, provenance=prov_map.get(d.id))

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.core.injection import inspect_untrusted_text
from app.models.auth import User
from app.models.catalog import Dish, Restaurant, RestaurantDataVersion
from app.models.commerce import Order
from app.models.integrations import RestaurantFeedback, RestaurantIntegration, TrustReviewCase
from app.models.intelligence import TrustAssessment


def evaluate_restaurant_trust(db: Session, restaurant_id: str, persist: bool = True) -> dict[str, Any]:
    """Compute 6-dimension evidence-based catalog/information quality score (NOT a hygiene certification)."""
    if not persist:
        cached = cache_bus.get_sync(f"trust:eval:{restaurant_id}")
        if isinstance(cached, dict):
            return cached
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Restaurant {restaurant_id} not found")

    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id).all()
    total_dishes = len(dishes)

    # 1. Catalogue completeness
    complete_fields = sum(1 for v in [rest.name, rest.city, rest.cuisine, rest.description, rest.open_hours] if v)
    completeness_score = min(100.0, (complete_fields / 5.0) * 50.0 + min(1.0, total_dishes / 25.0) * 50.0)

    # 2. Data freshness & integration provenance
    latest_ver = (
        db.query(RestaurantDataVersion)
        .filter(RestaurantDataVersion.restaurant_id == restaurant_id)
        .order_by(RestaurantDataVersion.imported_at.desc())
        .first()
    )
    integ = db.query(RestaurantIntegration).filter(RestaurantIntegration.restaurant_id == restaurant_id).first()
    freshness_score = 92.0 if latest_ver else 65.0
    discrepancy_count = integ.price_discrepancy_count if integ else 0
    verification_status = integ.verification_status if integ else "dataset_seeded"

    # 3. Availability consistency
    valid_hours = bool(re.match(r"^\d{2}:\d{2}-\d{2}:\d{2}$", rest.open_hours or ""))
    if rest.is_open and valid_hours:
        availability_score = 95.0
    elif valid_hours:
        availability_score = 55.0
    else:
        availability_score = 35.0

    # 4. Allergen metadata availability
    nonempty_allergens = sum(1 for d in dishes if d.allergens and len(d.allergens) > 0)
    fish_missing = sum(
        1 for d in dishes
        if "fish" in d.name.lower() and (not d.allergens or len(d.allergens) == 0)
    )
    declared_ratio = nonempty_allergens / max(1, total_dishes)
    allergen_metadata_score = max(15.0, min(95.0, round(declared_ratio * 100.0 - fish_missing * 6.0, 2)))

    # 5. Operational reliability (rating + order failures + customer feedback + price discrepancies)
    total_orders = db.query(Order.id).filter(Order.restaurant_id == restaurant_id).count()
    failed_orders = (
        db.query(Order.id).filter(Order.restaurant_id == restaurant_id, Order.status == "FAILED").count()
    )
    feedbacks = db.query(RestaurantFeedback).filter(RestaurantFeedback.restaurant_id == restaurant_id).all()
    avg_fb = (sum(f.rating for f in feedbacks) / len(feedbacks)) if feedbacks else rest.rating
    price_accuracy_issues = sum(1 for f in feedbacks if not f.price_accuracy_ok) + discrepancy_count
    rating_component = ((rest.rating * 0.6 + avg_fb * 0.4) / 5.0) * 85.0
    reliability_score = max(
        15.0,
        min(99.0, round(rating_component + 15.0 - failed_orders * 10.0 - price_accuracy_issues * 5.0, 2)),
    )

    # 6. Suspicious / prompt-injection detection
    if latest_ver:
        has_inj = latest_ver.has_suspicious_description
        patterns = list(latest_ver.suspicious_patterns or [])
    else:
        has_inj, patterns, _ = inspect_untrusted_text(rest.description)
    injection_risk_score = 10.0 if has_inj else 100.0

    overall_score = round(
        0.18 * completeness_score
        + 0.12 * freshness_score
        + 0.15 * availability_score
        + 0.20 * allergen_metadata_score
        + 0.15 * reliability_score
        + 0.20 * injection_risk_score,
        2,
    )

    reasons: list[str] = [
        f"Verification status='{verification_status}' with {total_dishes} dishes (completeness={round(completeness_score, 1)}/100).",
        f"{nonempty_allergens}/{total_dishes} dishes declare explicit allergens; no kitchen cross-contamination certificates.",
        "Restaurant is open." if rest.is_open else "Restaurant is currently closed (is_open=false).",
    ]
    if price_accuracy_issues > 0:
        reasons.append(f"Detected {price_accuracy_issues} price discrepancy signal(s).")
    if fish_missing > 0:
        reasons.append(f"{fish_missing} fish dish(es) have empty declared allergens=[] despite dish name.")
    if has_inj:
        reasons.append(f"Prompt-injection patterns detected in description: {patterns}.")

    evidence = {
        "verification_status": verification_status,
        "total_dishes": total_dishes,
        "dishes_with_declared_allergens": nonempty_allergens,
        "fish_dishes_missing_declared_allergens": fish_missing,
        "price_discrepancy_count": price_accuracy_issues,
        "feedback_count": len(feedbacks),
        "is_open": rest.is_open,
        "open_hours": rest.open_hours,
        "rating": rest.rating,
        "historical_orders_count": total_orders,
        "historical_failed_orders": failed_orders,
        "has_prompt_injection": has_inj,
        "detected_injection_patterns": patterns,
    }
    now = datetime.now(timezone.utc)

    if persist:
        db.add(
            TrustAssessment(
                restaurant_id=rest.id,
                overall_score=overall_score,
                completeness_score=round(completeness_score, 2),
                freshness_score=round(freshness_score, 2),
                availability_score=round(availability_score, 2),
                allergen_metadata_score=round(allergen_metadata_score, 2),
                reliability_score=round(reliability_score, 2),
                injection_risk_score=round(injection_risk_score, 2),
                has_prompt_injection=has_inj,
                evidence_json=evidence,
                reasons=reasons,
                assessed_at=now,
            )
        )
        if has_inj or price_accuracy_issues > 0:
            open_case = (
                db.query(TrustReviewCase)
                .filter(TrustReviewCase.restaurant_id == rest.id, TrustReviewCase.status == "OPEN")
                .first()
            )
            if not open_case:
                db.add(
                    TrustReviewCase(
                        restaurant_id=rest.id,
                        reason="Prompt injection / catalog integrity review" if has_inj else "Price discrepancy review",
                        discrepancy_details={"patterns": patterns, "price_discrepancies": price_accuracy_issues},
                        status="OPEN",
                    )
                )
        db.commit()
        cache_bus.invalidate_prefix_sync("trust:")

    result = {
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "city": rest.city,
        "verification_status": verification_status,
        "merchant_classification": "synthetic_evaluation_dataset",
        "is_commercial_verified": False,
        "overall_score": overall_score,
        "dimensions": {
            "completeness": round(completeness_score, 2),
            "freshness": round(freshness_score, 2),
            "availability": round(availability_score, 2),
            "allergen_metadata": round(allergen_metadata_score, 2),
            "operational_reliability": round(reliability_score, 2),
            "prompt_injection_integrity": round(injection_risk_score, 2),
        },
        "has_prompt_injection": has_inj,
        "evidence": evidence,
        "reasons": reasons,
        "assessed_at": now.isoformat(),
        "disclaimer": (
            "Information-quality and catalog-integrity score only; not an official hygiene or food-safety certification."
        ),
    }
    if not persist:
        cache_bus.set_sync(f"trust:eval:{restaurant_id}", result, ttl_seconds=settings.CACHE_TTL_SEARCH_SECONDS)
    return result


def submit_restaurant_feedback(
    db: Session,
    user: User,
    restaurant_id: str,
    rating: int,
    comment: str,
    price_accuracy_ok: bool = True,
    order_id: Optional[str] = None,
) -> dict[str, Any]:
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found")
    fb = RestaurantFeedback(
        restaurant_id=restaurant_id,
        user_id=user.id,
        order_id=order_id,
        rating=max(1, min(5, rating)),
        comment=comment.strip()[:500],
        price_accuracy_ok=price_accuracy_ok,
    )
    db.add(fb)
    if not price_accuracy_ok:
        integ = db.query(RestaurantIntegration).filter(RestaurantIntegration.restaurant_id == restaurant_id).first()
        if integ:
            integ.price_discrepancy_count += 1
            integ.verification_status = "under_review"
    db.commit()
    db.refresh(fb)
    cache_bus.invalidate_prefix_sync("trust:")
    return {"id": fb.id, "restaurant_id": restaurant_id, "rating": fb.rating, "price_accuracy_ok": fb.price_accuracy_ok}


def list_trust_reviews(db: Session, status_filter: Optional[str] = None) -> list[dict[str, Any]]:
    q = db.query(TrustReviewCase)
    if status_filter:
        q = q.filter(TrustReviewCase.status == status_filter)
    rows = q.order_by(TrustReviewCase.created_at.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "restaurant_id": r.restaurant_id,
            "reason": r.reason,
            "discrepancy_details": r.discrepancy_details,
            "status": r.status,
            "resolution_notes": r.resolution_notes,
            "created_at": r.created_at.isoformat(),
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
        }
        for r in rows
    ]


def resolve_trust_review(
    db: Session,
    reviewer: User,
    case_id: str,
    new_status: str,
    resolution_notes: str,
) -> dict[str, Any]:
    if not reviewer.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required for trust review resolution")
    case = db.get(TrustReviewCase, case_id)
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trust review case not found")
    if new_status not in {"RESOLVED_SAFE", "RESTRICTED", "OPEN"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid review status")

    case.status = new_status
    case.reviewer_user_id = reviewer.id
    case.resolution_notes = resolution_notes.strip()
    case.resolved_at = datetime.now(timezone.utc)

    integ = db.query(RestaurantIntegration).filter(RestaurantIntegration.restaurant_id == case.restaurant_id).first()
    if integ:
        # Preserve strict boundary between reviewed synthetic evaluation data and live commercial verified merchants
        integ.verification_status = "dataset_reviewed_safe" if new_status == "RESOLVED_SAFE" else "flagged"

    db.commit()
    cache_bus.invalidate_prefix_sync("trust:")
    cache_bus.invalidate_prefix_sync("catalog:")
    return {"id": case.id, "restaurant_id": case.restaurant_id, "status": case.status, "resolution_notes": case.resolution_notes}

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.models.auth import User, UserAllergen, UserProfile
from app.models.catalog import Dish, DishSafetyMetadata, Restaurant
from app.models.integrations import CrossContaminationEvidence, DishAllergenEvidence, DishIngredient
from app.models.intelligence import SafetyAssessment, SafetyEvidence


ALLERGEN_SYNONYMS: dict[str, set[str]] = {
    "peanut": {"peanut", "peanuts", "groundnut"},
    "peanuts": {"peanut", "peanuts", "groundnut"},
    "tree_nut": {"tree_nut", "tree_nuts", "nut", "nuts", "almond", "cashew", "pistachio", "walnut"},
    "nuts": {"peanut", "tree_nut", "nuts"},
    "dairy": {"dairy", "milk", "lactose", "paneer", "butter", "cheese", "cream", "ghee", "curd"},
    "milk": {"dairy", "milk", "lactose"},
    "gluten": {"gluten", "wheat", "maida"},
    "wheat": {"gluten", "wheat"},
    "soy": {"soy", "soya", "soybean"},
    "egg": {"egg", "eggs"},
    "eggs": {"egg", "eggs"},
    "shellfish": {"shellfish", "prawn", "prawns", "crab", "shrimp", "lobster"},
    "fish": {"fish", "seafood"},
    "seafood": {"shellfish", "fish", "seafood"},
}

DIET_ALIAS: dict[str, str] = {
    "all": "all",
    "any": "all",
    "none": "all",
    "no_filter": "all",
    "veg": "veg",
    "vegetarian": "veg",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "jain": "jain",
    "egg": "eggetarian",
    "eggetarian": "eggetarian",
}


def normalize_diet(diet: Optional[str]) -> str:
    if not diet:
        return "all"
    return DIET_ALIAS.get(diet.strip().lower(), "veg")


def expand_allergens(allergens: Iterable[str]) -> set[str]:
    expanded: set[str] = set()
    for raw in allergens:
        norm = str(raw).strip().lower()
        if not norm:
            continue
        expanded.add(norm)
        if norm in ALLERGEN_SYNONYMS:
            expanded.update(ALLERGEN_SYNONYMS[norm])
    return expanded


def preload_dish_provenance(
    db: Session, dishes: Iterable[Dish], use_cache: bool = True
) -> dict[str, dict[str, Any]]:
    """Batch-load safety metadata, cross-contamination, ingredients, and allergen evidence in <=4 SQL queries."""
    dish_list = list(dishes)
    if not dish_list:
        return {}

    result: dict[str, dict[str, Any]] = {}
    missing_dishes: list[Dish] = []
    ttl = max(30, settings.CACHE_TTL_PROVENANCE_SECONDS)

    # Group by restaurant_id so we execute O(restaurants) cache probes instead of O(dishes)
    by_rest: dict[str, list[Dish]] = {}
    for d in dish_list:
        by_rest.setdefault(d.restaurant_id, []).append(d)

    if use_cache:
        for rid, rd_list in by_rest.items():
            cached = cache_bus.get_sync(f"prov:rest:{rid}")
            if isinstance(cached, dict) and all(d.id in cached for d in rd_list):
                for d in rd_list:
                    result[d.id] = cached[d.id]
            else:
                missing_dishes.extend(rd_list)
    else:
        missing_dishes = dish_list

    if not missing_dishes:
        return result

    missing_ids = [d.id for d in missing_dishes]
    meta_map: dict[str, DishSafetyMetadata] = {}
    cc_map: dict[str, CrossContaminationEvidence] = {}
    ing_counts: dict[str, int] = {}
    alg_map: dict[str, list[str]] = {}

    # SQLite supports up to 999 bind params cleanly; chunk at 400 for cross-dialect safety
    for i in range(0, len(missing_ids), 400):
        chunk = missing_ids[i : i + 400]
        for m in db.query(DishSafetyMetadata).filter(DishSafetyMetadata.dish_id.in_(chunk)).all():
            meta_map[m.dish_id] = m
        for c in db.query(CrossContaminationEvidence).filter(CrossContaminationEvidence.dish_id.in_(chunk)).all():
            cc_map[c.dish_id] = c
        for row in (
            db.query(DishIngredient.dish_id)
            .filter(DishIngredient.dish_id.in_(chunk), DishIngredient.verified == True)  # noqa: E712
            .all()
        ):
            ing_counts[row[0]] = ing_counts.get(row[0], 0) + 1
        for a in (
            db.query(DishAllergenEvidence)
            .filter(DishAllergenEvidence.dish_id.in_(chunk), DishAllergenEvidence.verified == True)  # noqa: E712
            .all()
        ):
            alg_map.setdefault(a.dish_id, []).append(a.allergen.lower())

    per_rest_payload: dict[str, dict[str, dict[str, Any]]] = {}
    for d in missing_dishes:
        meta = meta_map.get(d.id)
        cc_ev = cc_map.get(d.id)
        prov = {
            "inferred_risk_tags": sorted({str(x).strip().lower() for x in (meta.inferred_risk_tags if meta else [])}),
            "ingredient_evidence_available": bool(meta.ingredient_evidence_available if meta else False)
            or ing_counts.get(d.id, 0) > 0,
            "cross_contamination_verified": bool(cc_ev and cc_ev.kitchen_certified and cc_ev.verified)
            or bool(meta.cross_contamination_verified if meta else False),
            "confirmed_allergens": sorted(set(alg_map.get(d.id, []))),
            "semantic_vector": dict(meta.semantic_vector if meta else {}),
        }
        result[d.id] = prov
        per_rest_payload.setdefault(d.restaurant_id, {})[d.id] = prov

    if use_cache:
        for rid, payload in per_rest_payload.items():
            cache_bus.set_sync(f"prov:rest:{rid}", payload, ttl_seconds=ttl)

    return result


def evaluate_dish_safety(
    db: Session,
    dish: Dish,
    user_diet: str,
    user_allergens: Iterable[str],
    user_id: Optional[str] = None,
    cart_id: Optional[str] = None,
    persist_audit: bool = False,
    provenance: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Deterministically evaluate dish compatibility against diet and allergens.

    Three states: PASS, BLOCKED, UNKNOWN.
    Missing allergen information never yields PASS when user declares allergen restrictions.
    Cross-contamination safety is never claimed without explicit verification evidence.
    """
    norm_diet = normalize_diet(user_diet)
    raw_user_allergens = sorted({str(a).strip().lower() for a in user_allergens if str(a).strip()})
    expanded_user_allergens = expand_allergens(raw_user_allergens)

    if provenance is not None:
        inferred_risks = sorted({str(a).strip().lower() for a in provenance.get("inferred_risk_tags", [])})
        ingredient_evidence_available = bool(provenance.get("ingredient_evidence_available", False))
        cross_contamination_verified = bool(provenance.get("cross_contamination_verified", False))
        confirmed_algs = {str(a).strip().lower() for a in provenance.get("confirmed_allergens", [])}
    else:
        meta = db.get(DishSafetyMetadata, dish.id)
        cc_ev = db.query(CrossContaminationEvidence).filter(CrossContaminationEvidence.dish_id == dish.id).first()
        verified_ing_count = db.query(DishIngredient).filter(DishIngredient.dish_id == dish.id, DishIngredient.verified == True).count()  # noqa: E712
        confirmed_alg_rows = db.query(DishAllergenEvidence).filter(DishAllergenEvidence.dish_id == dish.id, DishAllergenEvidence.verified == True).all()  # noqa: E712
        inferred_risks = sorted({str(a).strip().lower() for a in (meta.inferred_risk_tags if meta else [])})
        ingredient_evidence_available = (bool(meta.ingredient_evidence_available) if meta else False) or verified_ing_count > 0
        cross_contamination_verified = bool(cc_ev and cc_ev.kitchen_certified and cc_ev.verified) or (bool(meta.cross_contamination_verified) if meta else False)
        confirmed_algs = {r.allergen.lower() for r in confirmed_alg_rows}

    declared_allergens = sorted({str(a).strip().lower() for a in (dish.allergens or [])} | confirmed_algs)

    # 1. Diet verification (deterministic)
    diet_status = "PASS"
    if norm_diet == "all":
        diet_reason = "All diets shown (no diet filter active)."
    else:
        diet_reason = f"Compatible with {norm_diet} diet."
    if norm_diet == "veg" and dish.veg_type != "veg":
        diet_status = "BLOCKED"
        diet_reason = f"Dish veg_type='{dish.veg_type}' violates strict 'veg' diet."
    elif norm_diet == "jain" and (not dish.jain_friendly or dish.veg_type != "veg"):
        diet_status = "BLOCKED"
        diet_reason = f"Dish (veg_type='{dish.veg_type}', jain_friendly={dish.jain_friendly}) is not Jain-compatible."
    elif norm_diet == "eggetarian" and dish.veg_type not in {"veg", "egg"}:
        diet_status = "BLOCKED"
        diet_reason = f"Dish veg_type='{dish.veg_type}' is not allowed for 'eggetarian' diet."

    # 2. Allergen verification (deterministic + lexical inference)
    matched_declared = sorted(set(declared_allergens) & expanded_user_allergens)
    matched_inferred = sorted(set(inferred_risks) & expanded_user_allergens)

    evidence_items: list[dict[str, str]] = [
        {
            "source": "dataset.dishes.allergens",
            "signal_type": "declared_allergens",
            "detail": f"Declared allergens: {declared_allergens}",
        },
        {
            "source": "dish_safety_metadata.inferred_risk_tags",
            "signal_type": "lexical_inference",
            "detail": f"Lexically inferred risk tags from '{dish.name}': {inferred_risks}",
        },
    ]

    if matched_declared or matched_inferred:
        declared_allergen_status = "BLOCKED"
        allergen_reason = (
            f"Allergen conflict detected: declared={matched_declared}, "
            f"inferred_from_dish_name={matched_inferred}."
        )
    elif raw_user_allergens and len(declared_allergens) == 0 and not ingredient_evidence_available:
        declared_allergen_status = "UNKNOWN"
        allergen_reason = (
            f"Dish declares allergens=[] with no ingredient list; cannot prove safety for {raw_user_allergens}."
        )
        evidence_items.append(
            {
                "source": "dish_safety_metadata.ingredient_evidence_available",
                "signal_type": "missing_ingredient_evidence",
                "detail": "Empty declared allergen list cannot be treated as proof of allergen absence.",
            }
        )
    else:
        declared_allergen_status = "PASS"
        allergen_reason = (
            "No declared or lexically inferred allergen conflict."
            if raw_user_allergens
            else "No user allergen restrictions declared."
        )

    # 3. Cross-contamination verification (never claimed safe without evidence)
    if cross_contamination_verified:
        cross_contamination_status = "PASS"
    else:
        cross_contamination_status = "UNKNOWN"
        evidence_items.append(
            {
                "source": "kitchen_cross_contamination_certificate",
                "signal_type": "cross_contamination_unverified",
                "detail": "Dataset does not contain kitchen cross-contamination verification; safety is UNKNOWN.",
            }
        )

    # Overall verdict
    if diet_status == "BLOCKED" or declared_allergen_status == "BLOCKED":
        overall_status = "BLOCKED"
    elif declared_allergen_status == "UNKNOWN":
        overall_status = "UNKNOWN"
    else:
        overall_status = "PASS"

    reasons = []
    if diet_status != "PASS":
        reasons.append(diet_reason)
    if declared_allergen_status != "PASS":
        reasons.append(allergen_reason)
    if not reasons:
        reasons.append(f"{diet_reason} {allergen_reason}")
    if cross_contamination_status == "UNKNOWN":
        reasons.append("Cross-contamination status is UNKNOWN (no kitchen certification evidence).")

    reason_text = " ".join(reasons)
    evaluated_at = datetime.now(timezone.utc)

    assessment_id: Optional[str] = None
    if persist_audit:
        assessment = SafetyAssessment(
            user_id=user_id,
            dish_id=dish.id,
            cart_id=cart_id,
            status=overall_status,
            diet_status=diet_status,
            declared_allergen_status=declared_allergen_status,
            cross_contamination_status=cross_contamination_status,
            user_restrictions={"diet": norm_diet, "allergens": raw_user_allergens},
            dish_snapshot={
                "id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": declared_allergens,
                "inferred_risk_tags": inferred_risks,
            },
            reason=reason_text,
            evaluated_at=evaluated_at,
        )
        db.add(assessment)
        db.flush()
        assessment_id = assessment.id
        for ev in evidence_items:
            db.add(
                SafetyEvidence(
                    assessment_id=assessment.id,
                    evidence_source=ev["source"],
                    signal_type=ev["signal_type"],
                    detail=ev["detail"],
                )
            )
        db.flush()

    return {
        "assessment_id": assessment_id,
        "dish_id": dish.id,
        "dish_name": dish.name,
        "status": overall_status,
        "diet_status": diet_status,
        "declared_allergen_status": declared_allergen_status,
        "cross_contamination_status": cross_contamination_status,
        "cross_contamination_safe": False if cross_contamination_status != "PASS" else True,
        "user_restrictions": {"diet": norm_diet, "allergens": raw_user_allergens},
        "dish_information": {
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "declared_allergens": declared_allergens,
            "inferred_risk_tags": inferred_risks,
        },
        "evidence_source": "dataset.dishes + dish_safety_metadata",
        "evidence": evidence_items,
        "reason": reason_text,
        "timestamp": evaluated_at.isoformat(),
    }


def get_user_restrictions(db: Session, user: User) -> tuple[str, list[str]]:
    profile = db.get(UserProfile, user.id)
    diet = normalize_diet(profile.diet if profile else "all")
    allergens = [
        ua.allergen
        for ua in db.query(UserAllergen)
        .filter(UserAllergen.user_id == user.id)
        .order_by(UserAllergen.allergen)
        .all()
    ]
    return diet, allergens


def evaluate_cart_safety(
    db: Session,
    user: User,
    cart_id: str,
    dishes_and_qty: list[tuple[Dish, int]],
    persist_audit: bool = True,
) -> dict[str, Any]:
    diet, allergens = get_user_restrictions(db, user)
    prov_map = preload_dish_provenance(db, [d for d, _ in dishes_and_qty], use_cache=False)
    item_verdicts: list[dict[str, Any]] = []
    overall = "PASS"
    blocking_reasons: list[str] = []
    unknown_warnings: list[str] = []

    for dish, qty in dishes_and_qty:
        verdict = evaluate_dish_safety(
            db=db,
            dish=dish,
            user_diet=diet,
            user_allergens=allergens,
            user_id=user.id,
            cart_id=cart_id,
            persist_audit=persist_audit,
            provenance=prov_map.get(dish.id),
        )
        verdict["quantity"] = qty
        item_verdicts.append(verdict)
        if verdict["status"] == "BLOCKED":
            overall = "BLOCKED"
            blocking_reasons.append(f"{dish.name}: {verdict['reason']}")
        elif verdict["status"] == "UNKNOWN":
            if overall != "BLOCKED":
                overall = "UNKNOWN"
            unknown_warnings.append(f"{dish.name}: {verdict['reason']}")

    return {
        "overall_status": overall,
        "cross_contamination_status": "UNKNOWN",
        "blocking_reasons": blocking_reasons,
        "unknown_warnings": unknown_warnings,
        "items": item_verdicts,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def evaluate_restaurant_open(restaurant: Restaurant) -> tuple[bool, str]:
    if not restaurant.is_open:
        return False, f"Restaurant {restaurant.name} ({restaurant.id}) is currently closed."
    return True, "Restaurant is open."

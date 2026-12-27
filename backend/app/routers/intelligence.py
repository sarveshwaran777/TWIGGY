from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions
from app.innovations.food_intelligence import recommend_dishes
from app.innovations.group_ordering import (
    add_group_item,
    create_group_session,
    get_group_detail,
    join_group_session,
    list_user_groups,
    preview_group_checkout,
)
from app.innovations.multi_restaurant import create_multi_restaurant_plan
from app.innovations.preferences import list_user_preferences, update_preferences_settings
from app.innovations.price_optimizer import optimize_budget_meal
from app.innovations.recovery import prepare_recovery_confirmation, trigger_order_recovery
from app.innovations.substitution import approve_substitution, search_substitutions
from app.innovations.trust import (
    evaluate_restaurant_trust,
    list_trust_reviews,
    resolve_trust_review,
    submit_restaurant_feedback,
)
from app.models.auth import User
from app.models.catalog import Dish, Restaurant
from app.models.intelligence import MultiRestaurantSession, SafetyAssessment
from app.schemas.intelligence import (
    GroupAddItemRequest,
    GroupCreateRequest,
    GroupJoinRequest,
    MultiRestaurantPlanRequest,
    OptimizerSolveRequest,
    PreferencesPatchRequest,
    RecommendRequest,
    RecoveryPrepareConfirmationRequest,
    RecoveryTriggerRequest,
    SafetyEvaluateRequest,
    SubstitutionApproveRequest,
    SubstitutionSearchRequest,
    TrustEvaluateRequest,
)


router = APIRouter(tags=["intelligence"])


@router.post("/intelligence/recommend")
def recommend_endpoint(
    req: RecommendRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return recommend_dishes(
        db=db,
        user=user,
        query_text=req.query,
        city_override=req.city,
        max_budget_override=req.max_budget,
        max_eta_override=req.max_eta_minutes,
        cuisine_override=req.cuisine,
        limit=req.limit,
        allow_unknown_fallback=req.allow_unknown_fallback,
    )


@router.post("/safety/evaluate")
def evaluate_safety_endpoint(
    req: SafetyEvaluateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    prof_diet, prof_allergens = get_user_restrictions(db, user)
    diet = req.diet_override or prof_diet
    allergens = req.allergens_override if req.allergens_override is not None else prof_allergens

    ids = list(req.dish_ids or [])
    if req.dish_id and req.dish_id not in ids:
        ids.insert(0, req.dish_id)
    if not ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide dish_id or dish_ids")

    results = []
    for did in ids:
        dish = db.get(Dish, did)
        if not dish:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {did} not found")
        results.append(
            evaluate_dish_safety(
                db=db,
                dish=dish,
                user_diet=diet,
                user_allergens=allergens,
                user_id=user.id,
                persist_audit=req.persist_audit,
            )
        )
    if req.persist_audit:
        db.commit()
    return {"evaluations": results, "primary": results[0]}


@router.get("/safety/history")
def safety_history_endpoint(
    limit: int = 30,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = (
        db.query(SafetyAssessment)
        .filter(SafetyAssessment.user_id == user.id)
        .order_by(SafetyAssessment.evaluated_at.desc())
        .limit(min(limit, 100))
        .all()
    )
    return [
        {
            "id": r.id,
            "dish_id": r.dish_id,
            "status": r.status,
            "diet_status": r.diet_status,
            "declared_allergen_status": r.declared_allergen_status,
            "cross_contamination_status": r.cross_contamination_status,
            "user_restrictions": r.user_restrictions,
            "dish_snapshot": r.dish_snapshot,
            "reason": r.reason,
            "evaluated_at": r.evaluated_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/substitutions/search")
def search_substitutions_endpoint(
    req: SubstitutionSearchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return search_substitutions(
        db=db,
        user=user,
        original_dish_id=req.original_dish_id,
        request_reason=req.request_reason,
        same_restaurant_only=req.same_restaurant_only,
        limit=req.limit,
    )


@router.post("/substitutions/{candidate_id}/approve")
def approve_substitution_endpoint(
    candidate_id: str,
    req: SubstitutionApproveRequest = SubstitutionApproveRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return approve_substitution(db, user, candidate_id, replace_in_cart=req.replace_in_cart)


@router.post("/optimizer/solve")
def optimize_price_endpoint(
    req: OptimizerSolveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return optimize_budget_meal(
        db=db,
        user=user,
        budget=req.budget,
        cuisine=req.cuisine,
        max_eta_minutes=req.max_eta_minutes,
        min_items=req.min_items,
        max_items=req.max_items,
    )


@router.post("/multi-restaurant/plan")
def multi_restaurant_plan_endpoint(
    req: MultiRestaurantPlanRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return create_multi_restaurant_plan(
        db=db,
        user=user,
        meal_goal=req.meal_goal,
        total_budget=req.total_budget,
        dish_ids=req.dish_ids,
        cuisines=req.cuisines,
    )


@router.get("/multi-restaurant/sessions")
def list_multi_restaurant_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = (
        db.query(MultiRestaurantSession)
        .filter(MultiRestaurantSession.user_id == user.id)
        .order_by(MultiRestaurantSession.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "orchestration_session_id": r.id,
            "city": r.city,
            "meal_goal": r.meal_goal,
            "total_budget": r.total_budget,
            "combined_total": r.combined_total,
            "max_eta_minutes": r.max_eta_minutes,
            "status": r.status,
            "plan_payload": r.plan_payload,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/preferences")
def get_preferences_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return list_user_preferences(db, user)


@router.patch("/preferences")
def patch_preferences_endpoint(
    req: PreferencesPatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_preferences_settings(
        db=db,
        user=user,
        memory_enabled=req.memory_enabled,
        upsert_item=req.upsert_item.model_dump() if req.upsert_item else None,
        delete_preference_id=req.delete_preference_id,
        clear_all=req.clear_all,
    )


@router.post("/groups", status_code=201)
def create_group_endpoint(
    req: GroupCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return create_group_session(db, user, req.name, req.city, req.max_budget_per_person)


@router.get("/groups")
def list_groups_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_user_groups(db, user)


@router.get("/groups/{group_id}")
def get_group_endpoint(
    group_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_group_detail(db, user, group_id)


@router.post("/groups/{group_id}/join")
def join_group_endpoint(
    group_id: str,
    req: GroupJoinRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return join_group_session(db, user, group_id, req.invite_token, req.budget_cap)


@router.post("/groups/{group_id}/items")
def add_group_item_endpoint(
    group_id: str,
    req: GroupAddItemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return add_group_item(db, user, group_id, req.dish_id, req.quantity, req.shared_across_group)


@router.post("/groups/{group_id}/preview")
def preview_group_checkout_endpoint(
    group_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return preview_group_checkout(db, user, group_id)


@router.post("/trust/evaluate")
def evaluate_trust_endpoint(
    req: TrustEvaluateRequest = TrustEvaluateRequest(),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if req.restaurant_id:
        return evaluate_restaurant_trust(db, req.restaurant_id, persist=req.persist)

    q = db.query(Restaurant)
    if req.city:
        q = q.filter(Restaurant.city.ilike(req.city.strip()))
    rests = q.order_by(Restaurant.id).limit(30).all()
    assessments = [evaluate_restaurant_trust(db, r.id, persist=req.persist) for r in rests]
    return {"count": len(assessments), "assessments": assessments}


from pydantic import BaseModel as _BaseModel, Field as _Field
from typing import Optional as _Opt


class TrustFeedbackRequest(_BaseModel):
    restaurant_id: str = _Field(min_length=1, max_length=16)
    rating: int = _Field(ge=1, le=5)
    comment: str = _Field(default="", max_length=500)
    price_accuracy_ok: bool = True
    order_id: _Opt[str] = None


class TrustReviewResolveRequest(_BaseModel):
    status: str = _Field(pattern="^(RESOLVED_SAFE|RESTRICTED|OPEN)$")
    resolution_notes: str = _Field(min_length=2, max_length=500)


@router.post("/trust/feedback", status_code=201)
def submit_trust_feedback_endpoint(
    req: TrustFeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return submit_restaurant_feedback(
        db, user, req.restaurant_id, req.rating, req.comment, req.price_accuracy_ok, req.order_id
    )


@router.get("/trust/reviews")
def list_trust_reviews_endpoint(
    status_filter: _Opt[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_trust_reviews(db, status_filter)


@router.post("/trust/reviews/{case_id}/resolve")
def resolve_trust_review_endpoint(
    case_id: str,
    req: TrustReviewResolveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return resolve_trust_review(db, user, case_id, req.status, req.resolution_notes)


@router.post("/recovery/{order_id}")
def trigger_recovery_endpoint(
    order_id: str,
    req: RecoveryTriggerRequest = RecoveryTriggerRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return trigger_order_recovery(db, user, order_id, req.failure_cause)


@router.post("/recovery/cases/{case_id}/prepare-confirmation")
def prepare_recovery_confirmation_endpoint(
    case_id: str,
    req: RecoveryPrepareConfirmationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return prepare_recovery_confirmation(db, user, case_id, req.candidate_id)

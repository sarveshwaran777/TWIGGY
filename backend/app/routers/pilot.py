from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_admin, get_current_user
from app.database import get_db
from app.models.auth import User
from app.services.pilot_service import (
    PilotAvailabilityRequest,
    PilotDishUpdateRequest,
    PilotMenuImportRequest,
    PilotOrderDecisionRequest,
    PilotOrderPlaceRequest,
    PilotOrderPreviewRequest,
    PilotOrderStatusUpdateRequest,
    PilotRegisterRequest,
    PilotSafetyDeclarationRequest,
    PilotVerifyRequest,
    decide_merchant_order,
    get_merchant_analytics,
    import_pilot_menu,
    list_merchant_orders,
    list_pilot_merchants,
    list_pilot_menu,
    place_pilot_order,
    preview_pilot_order,
    register_pilot_merchant,
    update_dish_safety_declaration,
    update_merchant_availability,
    update_merchant_order_status,
    update_pilot_dish,
    verify_pilot_merchant,
)


router = APIRouter(tags=["pilot-merchants"])


@router.get("/pilot/merchants/classification")
def get_merchant_classification_policy() -> dict:
    return {
        "synthetic_dataset": {
            "restaurant_ids": "R001-R120",
            "dish_ids": "D0001-D3000",
            "merchant_classification": "synthetic_evaluation_dataset",
            "is_commercial_verified": False,
            "note": "Original 120 evaluation restaurants are NEVER classified as verified commercial merchants.",
        },
        "commercial_pilot": {
            "id_prefix": "PM-",
            "merchant_classification": "commercial_pilot_merchant",
            "verified_status_value": "COMMERCIAL_VERIFIED",
            "requires_admin_verification": True,
            "requires_fssai_license": True,
        },
    }


@router.post("/pilot/merchants", status_code=201)
def register_merchant_endpoint(
    req: PilotRegisterRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return register_pilot_merchant(db, user, req)


@router.get("/pilot/merchants")
def list_merchants_endpoint(
    verified_only: bool = Query(default=False),
    mine_only: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_pilot_merchants(db, user, verified_only=verified_only, mine_only=mine_only)


@router.post("/pilot/merchants/{merchant_id}/verify")
def verify_merchant_endpoint(
    merchant_id: str,
    req: PilotVerifyRequest,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return verify_pilot_merchant(db, admin, merchant_id, req)


@router.post("/pilot/merchants/{merchant_id}/menu/import")
def import_menu_endpoint(
    merchant_id: str,
    req: PilotMenuImportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return import_pilot_menu(db, user, merchant_id, req)


@router.get("/pilot/merchants/{merchant_id}/menu")
def get_pilot_menu_endpoint(
    merchant_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_pilot_menu(db, user, merchant_id)


@router.post("/pilot/merchants/{merchant_id}/dishes/{dish_id}/safety-declarations")
def declare_dish_safety_endpoint(
    merchant_id: str,
    dish_id: str,
    req: PilotSafetyDeclarationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_dish_safety_declaration(db, user, merchant_id, dish_id, req)


@router.patch("/pilot/merchants/{merchant_id}/availability")
def update_availability_endpoint(
    merchant_id: str,
    req: PilotAvailabilityRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_merchant_availability(db, user, merchant_id, req)


@router.patch("/pilot/merchants/{merchant_id}/dishes/{dish_id}")
def update_pilot_dish_endpoint(
    merchant_id: str,
    dish_id: str,
    req: PilotDishUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_pilot_dish(db, user, merchant_id, dish_id, req)


@router.post("/pilot/orders/preview")
def preview_pilot_order_endpoint(
    req: PilotOrderPreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return preview_pilot_order(db, user, req)


@router.post("/pilot/orders", status_code=201)
def place_pilot_order_endpoint(
    req: PilotOrderPlaceRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return place_pilot_order(db, user, req)


@router.get("/pilot/merchants/{merchant_id}/orders")
def list_merchant_orders_endpoint(
    merchant_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list_merchant_orders(db, user, merchant_id)


@router.post("/pilot/merchants/{merchant_id}/orders/{order_id}/decision")
def decide_merchant_order_endpoint(
    merchant_id: str,
    order_id: str,
    req: PilotOrderDecisionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return decide_merchant_order(db, user, merchant_id, order_id, req)


@router.post("/pilot/merchants/{merchant_id}/orders/{order_id}/status")
def update_merchant_order_status_endpoint(
    merchant_id: str,
    order_id: str,
    req: PilotOrderStatusUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_merchant_order_status(db, user, merchant_id, order_id, req)


@router.get("/pilot/merchants/{merchant_id}/analytics")
def merchant_analytics_endpoint(
    merchant_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_merchant_analytics(db, user, merchant_id)

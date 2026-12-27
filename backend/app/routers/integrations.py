from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.core.security import get_current_user
from app.database import db_health_check, get_db, pool_status
from app.integrations.delivery_provider import get_delivery_provider
from app.integrations.payment_provider import get_payment_provider, process_payment_webhook
from app.integrations.restaurant_provider import get_restaurant_provider
from app.models.auth import User
from app.models.commerce import Order
from app.models.integrations import DeliveryTracking, Payment, Refund


router = APIRouter(tags=["integrations"])


class CreatePaymentIntentRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    provider: Optional[str] = Field(default=None, max_length=32)


class ConfirmPaymentRequest(BaseModel):
    simulate_fail: bool = False


class RefundRequest(BaseModel):
    reason: str = Field(default="Requested by user", max_length=255)


class ValidateAddressRequest(BaseModel):
    city: str = Field(min_length=1, max_length=64)
    address_line: str = Field(min_length=1, max_length=255)
    lat: Optional[float] = None
    lng: Optional[float] = None


def _payment_to_dict(p: Payment) -> dict:
    return {
        "id": p.id,
        "order_id": p.order_id,
        "provider": p.provider,
        "provider_intent_id": p.provider_intent_id,
        "amount": p.amount,
        "currency": p.currency,
        "status": p.status,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


@router.get("/integrations/capabilities")
@router.get("/providers/health")
def list_integration_capabilities() -> dict:
    return {
        "llm": {
            "openai": {
                "provider": "openai",
                "mode": "openai_api_configured" if settings.OPENAI_API_KEY else "credentials_required_not_live",
                "model": settings.OPENAI_MODEL,
                "requires_env": ["OPENAI_API_KEY"],
                "fallback": "deterministic_local",
            },
            "gemini": {
                "provider": "gemini",
                "mode": "gemini_api_configured" if settings.GEMINI_API_KEY else "credentials_required_not_live",
                "model": settings.GEMINI_MODEL,
                "requires_env": ["GEMINI_API_KEY"],
                "fallback": "deterministic_local",
            },
            "deterministic_local": {
                "provider": "deterministic_local",
                "mode": "active",
                "cost_per_call_usd": 0.0,
            },
        },
        "restaurant": get_restaurant_provider().capabilities(),
        "delivery": get_delivery_provider().capabilities(),
        "payments": {
            "local_sandbox": get_payment_provider("local_sandbox").capabilities(),
            "stripe_test": get_payment_provider("stripe_test").capabilities(),
            "razorpay_test": get_payment_provider("razorpay_test").capabilities(),
        },
        "infrastructure": {
            "database": db_health_check(),
            "database_pool": pool_status(),
            "cache": cache_bus.stats(),
        },
    }


@router.post("/payments/intents", status_code=201)
def create_payment_intent(
    req: CreatePaymentIntentRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    order = db.get(Order, req.order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if order.status in {"CANCELLED", "FAILED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Cannot pay for order in status {order.status}")

    adapter = get_payment_provider(req.provider)
    payment = adapter.create_intent(db, order, user.id, idempotency_key=idempotency_key)
    return _payment_to_dict(payment)


@router.post("/payments/{payment_id}/confirm")
def confirm_payment_intent(
    payment_id: str,
    req: ConfirmPaymentRequest = ConfirmPaymentRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    payment = db.get(Payment, payment_id)
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    adapter = get_payment_provider(payment.provider)
    updated = adapter.confirm_intent(db, payment, simulate_fail=req.simulate_fail)
    return _payment_to_dict(updated)


@router.post("/payments/{payment_id}/refund")
def refund_payment_endpoint(
    payment_id: str,
    req: RefundRequest = RefundRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    payment = db.get(Payment, payment_id)
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    adapter = get_payment_provider(payment.provider)
    refund = adapter.refund_payment(db, payment, req.reason)
    return {
        "refund_id": refund.id,
        "provider_refund_id": refund.provider_refund_id,
        "payment_id": refund.payment_id,
        "order_id": refund.order_id,
        "amount": refund.amount,
        "status": refund.status,
        "reason": refund.reason,
    }


@router.get("/payments/orders/{order_id}")
def get_order_payment_status(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    payments = db.query(Payment).filter(Payment.order_id == order_id).order_by(Payment.created_at.desc()).all()
    refunds = db.query(Refund).filter(Refund.order_id == order_id).order_by(Refund.created_at.desc()).all()
    return {
        "order_id": order_id,
        "order_total": order.total_amount,
        "payments": [_payment_to_dict(p) for p in payments],
        "refunds": [
            {
                "id": r.id,
                "provider_refund_id": r.provider_refund_id,
                "amount": r.amount,
                "status": r.status,
                "reason": r.reason,
            }
            for r in refunds
        ],
    }


@router.post("/webhooks/payments/{provider}")
async def payment_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    raw_body = await request.body()
    sig = (
        request.headers.get("x-twiggy-signature")
        or request.headers.get("stripe-signature")
        or request.headers.get("x-razorpay-signature")
    )
    return process_payment_webhook(db, provider, raw_body, sig)


@router.post("/delivery/validate-address")
def validate_delivery_address(
    req: ValidateAddressRequest,
    _user: User = Depends(get_current_user),
) -> dict:
    return get_delivery_provider().validate_address(req.city, req.address_line, req.lat, req.lng)


@router.get("/delivery/orders/{order_id}")
def get_order_delivery_tracking(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    rec = db.query(DeliveryTracking).filter(DeliveryTracking.order_id == order_id).first()
    if not rec:
        return {"order_id": order_id, "status": "PENDING_DISPATCH", "provider": "geo_haversine"}
    return {
        "order_id": rec.order_id,
        "provider": rec.provider,
        "address_validated": rec.address_validated,
        "distance_km": rec.distance_km,
        "estimated_minutes": rec.estimated_minutes,
        "status": rec.status,
        "exception_reason": rec.exception_reason,
        "updated_at": rec.updated_at.isoformat(),
    }

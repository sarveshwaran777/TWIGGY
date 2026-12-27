from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.observability import metrics_registry
from app.models.commerce import Order, OrderEvent
from app.models.integrations import Payment, PaymentWebhookEvent, Refund


class PaymentProvider(ABC):
    """Abstract payment provider interface (no raw card credentials ever collected or stored)."""

    provider_name: str

    @abstractmethod
    def capabilities(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_intent(
        self, db: Session, order: Order, user_id: str, idempotency_key: Optional[str] = None
    ) -> Payment:
        ...

    @abstractmethod
    def confirm_intent(self, db: Session, payment: Payment, simulate_fail: bool = False) -> Payment:
        ...

    @abstractmethod
    def refund_payment(self, db: Session, payment: Payment, reason: str) -> Refund:
        ...

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature_header: Optional[str]) -> bool:
        ...


class LocalSandboxPaymentAdapter(PaymentProvider):
    """Full deterministic sandbox payment engine with HMAC-SHA256 webhook signature verification."""

    provider_name = "local_sandbox"

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "mode": "sandbox_test_active",
            "supports_intents": True,
            "supports_capture": True,
            "supports_refunds": True,
            "supports_signed_webhooks": True,
            "raw_card_storage": False,
        }

    def create_intent(
        self, db: Session, order: Order, user_id: str, idempotency_key: Optional[str] = None
    ) -> Payment:
        if idempotency_key:
            existing = (
                db.query(Payment)
                .filter(Payment.user_id == user_id, Payment.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing

        intent_id = f"pi_sandbox_{uuid.uuid4().hex[:18]}"
        payment = Payment(
            order_id=order.id,
            user_id=user_id,
            provider=self.provider_name,
            provider_intent_id=intent_id,
            idempotency_key=idempotency_key,
            amount=order.total_amount,
            currency="INR",
            status="REQUIRES_PAYMENT",
            metadata_json={"mode": "sandbox", "order_total": order.total_amount},
        )
        db.add(payment)
        db.commit()
        db.refresh(payment)
        return payment

    def confirm_intent(self, db: Session, payment: Payment, simulate_fail: bool = False) -> Payment:
        if payment.status == "CAPTURED":
            return payment
        if payment.status == "REFUNDED":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Payment already refunded")
        if simulate_fail:
            payment.status = "FAILED"
            metrics_registry.inc_payment_failure()
            order = db.get(Order, payment.order_id)
            if order and order.status == "PLACED":
                order.status = "FAILED"
                order.failure_reason = "Payment authorization failed in sandbox."
                db.add(
                    OrderEvent(
                        order_id=order.id,
                        from_status="PLACED",
                        to_status="FAILED",
                        actor="payment_gateway",
                        message="Payment failed; order marked FAILED for customer recovery.",
                        metadata_json={"payment_id": payment.id},
                    )
                )
            db.commit()
            db.refresh(payment)
            return payment

        payment.status = "CAPTURED"
        payment.updated_at = datetime.now(timezone.utc)
        order = db.get(Order, payment.order_id)
        if order:
            db.add(
                OrderEvent(
                    order_id=order.id,
                    from_status=order.status,
                    to_status=order.status,
                    actor="payment_gateway",
                    message=f"Payment {payment.provider_intent_id} captured (₹{payment.amount}).",
                    metadata_json={"payment_id": payment.id},
                )
            )
        db.commit()
        db.refresh(payment)
        return payment

    def refund_payment(self, db: Session, payment: Payment, reason: str) -> Refund:
        existing = db.query(Refund).filter(Refund.payment_id == payment.id, Refund.status == "SUCCEEDED").first()
        if existing:
            return existing
        if payment.status != "CAPTURED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot refund payment in status {payment.status}",
            )
        refund = Refund(
            payment_id=payment.id,
            order_id=payment.order_id,
            provider_refund_id=f"re_sandbox_{uuid.uuid4().hex[:16]}",
            amount=payment.amount,
            reason=reason,
            status="SUCCEEDED",
        )
        payment.status = "REFUNDED"
        db.add(refund)
        db.add(
            OrderEvent(
                order_id=payment.order_id,
                from_status=None,
                to_status="REFUNDED",
                actor="payment_gateway",
                message=f"Refund ₹{payment.amount} processed ({reason}).",
                metadata_json={"refund_id": refund.provider_refund_id},
            )
        )
        db.commit()
        db.refresh(refund)
        return refund

    def verify_webhook_signature(self, raw_body: bytes, signature_header: Optional[str]) -> bool:
        """Verify HMAC signature formatted as `t=<unix_ts>,v1=<hex_hmac>` with 300s replay window."""
        if not signature_header:
            return False
        parts: dict[str, str] = {}
        for seg in signature_header.split(","):
            if "=" in seg:
                k, v = seg.split("=", 1)
                parts[k.strip()] = v.strip()
        ts_str = parts.get("t")
        sig = parts.get("v1")
        if not ts_str or not sig:
            return False
        try:
            ts = int(ts_str)
        except ValueError:
            return False
        if abs(int(time.time()) - ts) > 300:
            return False
        signed_payload = f"{ts}.".encode("utf-8") + raw_body
        expected = hmac.new(
            settings.LOCAL_WEBHOOK_SECRET.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, sig)


class StripeTestPaymentAdapter(LocalSandboxPaymentAdapter):
    """Stripe test-mode adapter following official Stripe PaymentIntents + Stripe-Signature HMAC specs."""

    provider_name = "stripe_test"

    def capabilities(self) -> dict[str, Any]:
        has_key = bool(settings.STRIPE_SECRET_KEY)
        return {
            "provider": self.provider_name,
            "mode": "stripe_test_api_configured" if has_key else "credentials_required_not_live",
            "official_docs": "https://docs.stripe.com/api/payment_intents",
            "requires_env": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"],
            "supports_signed_webhooks": True,
            "raw_card_storage": False,
        }

    def create_intent(
        self, db: Session, order: Order, user_id: str, idempotency_key: Optional[str] = None
    ) -> Payment:
        if not settings.STRIPE_SECRET_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="STRIPE_SECRET_KEY is not configured; use local_sandbox provider or configure Stripe test keys.",
            )
        if idempotency_key:
            existing = (
                db.query(Payment)
                .filter(Payment.user_id == user_id, Payment.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing

        headers = {"Authorization": f"Bearer {settings.STRIPE_SECRET_KEY}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                "https://api.stripe.com/v1/payment_intents",
                headers=headers,
                data={
                    "amount": int(order.total_amount * 100),
                    "currency": "inr",
                    "metadata[order_id]": order.id,
                },
            )
            if resp.status_code >= 400:
                metrics_registry.inc_payment_failure()
                raise HTTPException(status_code=502, detail="Stripe test API error creating PaymentIntent")
            body = resp.json()

        payment = Payment(
            order_id=order.id,
            user_id=user_id,
            provider=self.provider_name,
            provider_intent_id=body["id"],
            idempotency_key=idempotency_key,
            amount=order.total_amount,
            currency="INR",
            status="REQUIRES_PAYMENT",
            metadata_json={"stripe_status": body.get("status")},
        )
        db.add(payment)
        db.commit()
        db.refresh(payment)
        return payment

    def verify_webhook_signature(self, raw_body: bytes, signature_header: Optional[str]) -> bool:
        secret = settings.STRIPE_WEBHOOK_SECRET
        if not secret or not signature_header:
            return False
        parts: dict[str, str] = {}
        for seg in signature_header.split(","):
            if "=" in seg:
                k, v = seg.split("=", 1)
                parts[k.strip()] = v.strip()
        ts_str, sig = parts.get("t"), parts.get("v1")
        if not ts_str or not sig:
            return False
        try:
            if abs(int(time.time()) - int(ts_str)) > 300:
                return False
        except ValueError:
            return False
        expected = hmac.new(
            secret.encode("utf-8"), f"{ts_str}.".encode("utf-8") + raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, sig)


class RazorpayTestPaymentAdapter(LocalSandboxPaymentAdapter):
    """Razorpay test-mode adapter following official Razorpay HMAC-SHA256 webhook verification."""

    provider_name = "razorpay_test"

    def capabilities(self) -> dict[str, Any]:
        has_keys = bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)
        return {
            "provider": self.provider_name,
            "mode": "razorpay_test_api_configured" if has_keys else "credentials_required_not_live",
            "official_docs": "https://razorpay.com/docs/api/orders/",
            "requires_env": ["RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"],
            "supports_signed_webhooks": True,
            "raw_card_storage": False,
        }

    def create_intent(
        self, db: Session, order: Order, user_id: str, idempotency_key: Optional[str] = None
    ) -> Payment:
        if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET not configured; use local_sandbox provider or configure Razorpay test keys.",
            )
        if idempotency_key:
            existing = (
                db.query(Payment)
                .filter(Payment.user_id == user_id, Payment.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing

        headers = {"Content-Type": "application/json"}
        if idempotency_key:
            headers["X-Razorpay-Idempotency"] = idempotency_key
        with httpx.Client(timeout=8.0, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)) as client:
            resp = client.post(
                "https://api.razorpay.com/v1/orders",
                headers=headers,
                json={
                    "amount": int(order.total_amount * 100),
                    "currency": "INR",
                    "receipt": order.id[:40],
                },
            )
            if resp.status_code >= 400:
                metrics_registry.inc_payment_failure()
                raise HTTPException(status_code=502, detail="Razorpay test API error creating order")
            body = resp.json()

        payment = Payment(
            order_id=order.id,
            user_id=user_id,
            provider=self.provider_name,
            provider_intent_id=body["id"],
            idempotency_key=idempotency_key,
            amount=order.total_amount,
            currency="INR",
            status="REQUIRES_PAYMENT",
            metadata_json={"razorpay_status": body.get("status")},
        )
        db.add(payment)
        db.commit()
        db.refresh(payment)
        return payment

    def verify_webhook_signature(self, raw_body: bytes, signature_header: Optional[str]) -> bool:
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        if not secret or not signature_header:
            return False
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header.strip())


def get_payment_provider(provider_override: Optional[str] = None) -> PaymentProvider:
    name = (provider_override or settings.PAYMENT_PROVIDER).strip().lower()
    if name == "stripe_test":
        return StripeTestPaymentAdapter()
    if name == "razorpay_test":
        return RazorpayTestPaymentAdapter()
    return LocalSandboxPaymentAdapter()


def process_payment_webhook(
    db: Session,
    provider_name: str,
    raw_body: bytes,
    signature_header: Optional[str],
) -> dict[str, Any]:
    adapter = get_payment_provider(provider_name)
    if not adapter.verify_webhook_signature(raw_body, signature_header):
        metrics_registry.inc_payment_failure()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired webhook signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed webhook JSON") from exc

    event_id = str(payload.get("event_id") or payload.get("id") or "")
    event_type = str(payload.get("event_type") or payload.get("type") or "")
    intent_id = str(payload.get("provider_intent_id") or payload.get("data", {}).get("object", {}).get("id", ""))
    if not event_id or not event_type:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing event_id or event_type")

    dup = (
        db.query(PaymentWebhookEvent)
        .filter(PaymentWebhookEvent.provider == adapter.provider_name, PaymentWebhookEvent.event_id == event_id)
        .first()
    )
    if dup:
        return {"status": "duplicate_ignored", "event_id": event_id}

    db.add(
        PaymentWebhookEvent(
            provider=adapter.provider_name,
            event_id=event_id,
            event_type=event_type,
            signature_verified=True,
            payload_json={"event_type": event_type, "provider_intent_id": intent_id},
        )
    )

    payment = (
        db.query(Payment).filter(Payment.provider_intent_id == intent_id).first()
        if intent_id
        else None
    )
    reconciled = False
    if payment:
        if event_type in {"payment.captured", "payment_intent.succeeded"}:
            adapter.confirm_intent(db, payment, simulate_fail=False)
            reconciled = True
        elif event_type in {"payment.failed", "payment_intent.payment_failed"}:
            adapter.confirm_intent(db, payment, simulate_fail=True)
            reconciled = True

    db.commit()
    return {"status": "processed", "event_id": event_id, "event_type": event_type, "reconciled": reconciled}

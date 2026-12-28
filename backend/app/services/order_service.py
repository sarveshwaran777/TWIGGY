from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.observability import metrics_registry
from app.core.security import compute_cart_hash, sign_confirmation, verify_confirmation_signature
from app.database import locked_transaction
from app.innovations.allergy_shield import evaluate_cart_safety, evaluate_restaurant_open
from app.integrations.delivery_provider import get_delivery_provider
from app.integrations.payment_provider import get_payment_provider
from app.integrations.restaurant_provider import get_restaurant_provider
from app.models.agents_mcp import AuditLog
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Order, OrderConfirmation, OrderEvent, OrderItem
from app.models.integrations import IdempotencyRecord, Payment
from app.services.budget_service import enforce_budget
from app.schemas.commerce import (
    CartItemOut,
    OrderCancelRequest,
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderTrackingResponse,
)


LIFECYCLE_STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TERMINAL_STATUSES = {"DELIVERED", "CANCELLED", "FAILED"}


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_promo_discount(subtotal: int, delivery_fee: int, promo_code: Optional[str]) -> int:
    if not promo_code:
        return 0
    code = promo_code.strip().upper()
    if code == "GENIE15" and subtotal >= 250:
        return min(100, round(subtotal * 0.15))
    if code == "FREEDEL" and subtotal >= 199:
        return delivery_fee
    if code == "FLAT50" and subtotal >= 300:
        return 50
    return 0


def preview_order(db: Session, user: User, req: OrderPreviewRequest) -> OrderPreviewResponse:
    cart = (
        db.query(Cart)
        .filter(Cart.user_id == user.id, Cart.status == "ACTIVE")
        .order_by(Cart.created_at.desc())
        .first()
    )
    if not cart or not cart.restaurant_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Active cart is empty")

    cart_items = db.query(CartItem).filter(CartItem.cart_id == cart.id).all()
    if not cart_items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Active cart has no items")

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if not restaurant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found")

    is_open, open_reason = evaluate_restaurant_open(restaurant)
    if not is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=open_reason)

    profile = db.get(UserProfile, user.id)
    delivery_city = (req.delivery_city or (profile.city if profile else restaurant.city)).strip()
    delivery_address = (req.delivery_address or (profile.address_line if profile else "City Center")).strip()
    delivery_lat = req.delivery_lat if req.delivery_lat is not None else (profile.lat if profile else None)
    delivery_lng = req.delivery_lng if req.delivery_lng is not None else (profile.lng if profile else None)

    delivery_adapter = get_delivery_provider()
    addr_check = delivery_adapter.validate_address(delivery_city, delivery_address, delivery_lat, delivery_lng)
    if not addr_check["eligible"]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=addr_check["reason"])

    dishes_and_qty: list[tuple[Dish, int]] = []
    hash_items: list[dict] = []
    subtotal = 0
    max_prep = 0
    for ci in cart_items:
        dish = db.get(Dish, ci.dish_id)
        if not dish:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {ci.dish_id} missing")
        dishes_and_qty.append((dish, ci.quantity))
        hash_items.append({"dish_id": dish.id, "quantity": ci.quantity, "unit_price": dish.price})
        subtotal += dish.price * ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)

    rest_adapter = get_restaurant_provider()
    avail = rest_adapter.verify_items_and_prices(
        db, restaurant.id, [(d.id, ci.unit_price_snapshot) for ci, (d, _) in zip(cart_items, dishes_and_qty)]
    )
    if not avail["available"]:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=avail["reason"])

    safety = evaluate_cart_safety(db, user, cart.id, dishes_and_qty, persist_audit=True)
    if safety["overall_status"] == "BLOCKED":
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Order blocked by Allergy Shield: " + "; ".join(safety["blocking_reasons"]),
        )
    if safety["overall_status"] == "UNKNOWN" and not req.acknowledge_unknown_allergen:
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="SAFETY_UNKNOWN_REQUIRES_ACK: " + "; ".join(safety["unknown_warnings"]),
        )

    eta_info = delivery_adapter.estimate_delivery(
        prep_minutes=max_prep,
        restaurant=restaurant,
        city=delivery_city,
        lat=delivery_lat,
        lng=delivery_lng,
        subtotal=subtotal,
    )
    delivery_fee = eta_info["delivery_fee"]
    tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
    discount_amount = _compute_promo_discount(subtotal, delivery_fee, req.promo_code)
    total_amount = max(0, subtotal + tax_amount + delivery_fee - discount_amount)

    enforce_budget(
        db,
        user,
        total_amount,
        stage="order_preview",
        resource_type="cart",
        resource_id=cart.id,
        details={
            "restaurant_id": restaurant.id,
            "subtotal": subtotal,
            "tax_amount": tax_amount,
            "delivery_fee": delivery_fee,
            "discount_amount": discount_amount,
        },
    )

    cart_hash = compute_cart_hash(
        restaurant_id=restaurant.id,
        items=hash_items,
        total_amount=total_amount,
        delivery_city=delivery_city,
        delivery_address=delivery_address,
    )
    confirmation_id = f"cnf_{uuid.uuid4().hex[:20]}"
    sig = sign_confirmation(confirmation_id, user.id, cart.id, cart_hash, total_amount)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)
    requires_high_value = total_amount > settings.HIGH_VALUE_ORDER_THRESHOLD

    verdict_by_dish = {v["dish_id"]: v for v in safety["items"]}
    preview_items = [
        CartItemOut(
            id=ci.id,
            dish_id=dish.id,
            dish_name=dish.name,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            spice_level=dish.spice_level,
            allergens=list(dish.allergens or []),
            quantity=ci.quantity,
            unit_price=dish.price,
            line_total=dish.price * ci.quantity,
            safety_status=verdict_by_dish[dish.id]["status"],
            cross_contamination_status=verdict_by_dish[dish.id]["cross_contamination_status"],
            safety_reason=verdict_by_dish[dish.id]["reason"],
            notes=ci.notes,
        )
        for ci, (dish, _) in zip(cart_items, dishes_and_qty)
    ]

    conf = OrderConfirmation(
        confirmation_id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        cart_hash=cart_hash,
        signature_hmac=sig,
        subtotal=subtotal,
        tax_amount=tax_amount,
        delivery_fee=delivery_fee,
        discount_amount=discount_amount,
        total_amount=total_amount,
        eta_minutes=eta_info["eta_minutes"],
        requires_high_value_ack=requires_high_value,
        safety_status=safety["overall_status"],
        preview_payload={
            "delivery_address": delivery_address,
            "delivery_city": delivery_city,
            "delivery_lat": delivery_lat,
            "delivery_lng": delivery_lng,
            "promo_code": req.promo_code,
            "tax_amount": tax_amount,
            "discount_amount": discount_amount,
            "delivery_fee": delivery_fee,
            "distance_km": eta_info["distance_km"],
        },
        expires_at=expires_at,
    )
    db.add(conf)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="order_preview_created",
            resource_type="order_confirmation",
            resource_id=confirmation_id,
            outcome="success",
            details_json={"total_amount": total_amount, "tax_amount": tax_amount, "requires_high_value_ack": requires_high_value},
        )
    )
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        cart_hash=cart_hash,
        items=preview_items,
        subtotal=subtotal,
        tax_amount=tax_amount,
        delivery_fee=delivery_fee,
        discount_amount=discount_amount,
        total_amount=total_amount,
        eta_minutes=eta_info["eta_minutes"],
        delivery_address=delivery_address,
        delivery_city=delivery_city,
        safety_status=safety["overall_status"],
        cross_contamination_status="UNKNOWN",
        requires_high_value_ack=requires_high_value,
        high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
        expires_at=expires_at.isoformat(),
        disclaimer=(
            "Cross-contamination safety is UNKNOWN. Explicit user approval required to place order."
            + (
                f" Additional explicit confirmation required because total exceeds Rs {settings.HIGH_VALUE_ORDER_THRESHOLD}."
                if requires_high_value
                else ""
            )
        ),
    )


def place_order(
    db: Session,
    user: User,
    req: OrderPlaceRequest,
    idempotency_key: Optional[str] = None,
) -> OrderOut:
    if not req.approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user approval (approved=true) is required before placing an order.",
        )

    req_hash = hashlib.sha256(
        f"{req.confirmation_id}:{req.approved}:{req.high_value_approved}".encode("utf-8")
    ).hexdigest()

    with locked_transaction(db):
        if idempotency_key:
            idem = (
                db.query(IdempotencyRecord)
                .filter(
                    IdempotencyRecord.user_id == user.id,
                    IdempotencyRecord.endpoint == "/orders",
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .first()
            )
            if idem:
                if idem.request_hash != req_hash:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Idempotency-Key reused with different confirmation payload.",
                    )
                return OrderOut(**idem.response_body)

        q = db.query(OrderConfirmation).filter(OrderConfirmation.confirmation_id == req.confirmation_id)
        if not settings.is_sqlite:
            q = q.with_for_update()
        conf = q.first()

        if not conf:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid confirmation_id")
        if conf.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Confirmation does not belong to user")
        if conf.consumed_at is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Confirmation already consumed")
        if datetime.now(timezone.utc) > _as_utc(conf.expires_at):
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Confirmation expired; preview again")

        if not verify_confirmation_signature(
            conf.confirmation_id,
            conf.user_id,
            conf.cart_id,
            conf.cart_hash,
            conf.total_amount,
            conf.signature_hmac,
        ):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tampered confirmation signature")

        if conf.requires_high_value_ack and not req.high_value_approved:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail=(
                    f"Order total Rs {conf.total_amount} exceeds Rs {settings.HIGH_VALUE_ORDER_THRESHOLD}; "
                    "explicit high_value_approved=true confirmation is required."
                ),
            )

        cart = db.get(Cart, conf.cart_id)
        if not cart or cart.user_id != user.id or cart.status != "ACTIVE":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Associated cart is no longer active")

        cart_items = db.query(CartItem).filter(CartItem.cart_id == cart.id).all()
        if not cart_items or not cart.restaurant_id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cart is empty")

        restaurant = db.get(Restaurant, cart.restaurant_id)
        if not restaurant or not restaurant.is_open:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Restaurant is closed or unavailable")

        dishes_and_qty: list[tuple[Dish, int]] = []
        hash_items: list[dict] = []
        subtotal = 0
        for ci in cart_items:
            dish = db.get(Dish, ci.dish_id)
            if not dish:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dish {ci.dish_id} unavailable")
            dishes_and_qty.append((dish, ci.quantity))
            hash_items.append({"dish_id": dish.id, "quantity": ci.quantity, "unit_price": dish.price})
            subtotal += dish.price * ci.quantity

        delivery_address = str(conf.preview_payload.get("delivery_address", "City Center"))
        delivery_city = str(conf.preview_payload.get("delivery_city", restaurant.city))
        delivery_lat = conf.preview_payload.get("delivery_lat")
        delivery_lng = conf.preview_payload.get("delivery_lng")
        promo_code = conf.preview_payload.get("promo_code")

        delivery_adapter = get_delivery_provider()
        eta_info = delivery_adapter.estimate_delivery(
            prep_minutes=max(d.prep_minutes for d, _ in dishes_and_qty),
            restaurant=restaurant,
            city=delivery_city,
            lat=delivery_lat,
            lng=delivery_lng,
            subtotal=subtotal,
        )
        delivery_fee = eta_info["delivery_fee"]
        tax_amount = round(subtotal * settings.TAX_RATE_PERCENT / 100.0)
        discount_amount = _compute_promo_discount(subtotal, delivery_fee, promo_code)
        recomputed_total = max(0, subtotal + tax_amount + delivery_fee - discount_amount)

        recomputed_hash = compute_cart_hash(
            restaurant_id=restaurant.id,
            items=hash_items,
            total_amount=recomputed_total,
            delivery_city=delivery_city,
            delivery_address=delivery_address,
        )
        if recomputed_hash != conf.cart_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cart or pricing changed since preview; please call preview_order again.",
            )

        safety = evaluate_cart_safety(db, user, cart.id, dishes_and_qty, persist_audit=True)
        if safety["overall_status"] == "BLOCKED":
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Order blocked by Allergy Shield: " + "; ".join(safety["blocking_reasons"]),
            )
        if safety["overall_status"] == "UNKNOWN" and not req.acknowledge_unknown_allergen:
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="SAFETY_UNKNOWN_REQUIRES_ACK: " + "; ".join(safety["unknown_warnings"]),
            )

        enforce_budget(
            db,
            user,
            recomputed_total,
            stage="order_place",
            resource_type="order_confirmation",
            resource_id=conf.confirmation_id,
            details={
                "restaurant_id": restaurant.id,
                "subtotal": subtotal,
                "tax_amount": tax_amount,
                "delivery_fee": delivery_fee,
                "discount_amount": discount_amount,
            },
        )

        now = datetime.now(timezone.utc)
        order = Order(
            user_id=user.id,
            restaurant_id=restaurant.id,
            confirmation_id=conf.confirmation_id,
            orchestration_session_id=cart.orchestration_session_id,
            status="PLACED",
            subtotal=conf.subtotal,
            tax_amount=conf.tax_amount,
            delivery_fee=conf.delivery_fee,
            discount_amount=conf.discount_amount,
            total_amount=conf.total_amount,
            eta_minutes=conf.eta_minutes,
            delivery_address=delivery_address,
            delivery_city=delivery_city,
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
            placed_at=now,
        )
        db.add(order)
        db.flush()

        for ci, (dish, qty) in zip(cart_items, dishes_and_qty):
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=dish.id,
                    dish_name_snapshot=dish.name,
                    veg_type_snapshot=dish.veg_type,
                    jain_friendly_snapshot=dish.jain_friendly,
                    allergens_snapshot=list(dish.allergens or []),
                    quantity=qty,
                    unit_price_snapshot=dish.price,
                    line_total_snapshot=dish.price * qty,
                )
            )

        rest_ack = get_restaurant_provider().submit_order(db, order.id, restaurant.id)
        delivery_adapter.create_dispatch(
            db, order.id, float(eta_info["distance_km"]), order.eta_minutes, address_validated=True
        )

        db.add(
            OrderEvent(
                order_id=order.id,
                from_status=None,
                to_status="PLACED",
                actor="user",
                message=f"Order placed after explicit confirmation (merchant ref {rest_ack['merchant_ref']}).",
                metadata_json={"confirmation_id": conf.confirmation_id, "tax_amount": conf.tax_amount},
            )
        )
        conf.consumed_at = now
        cart.status = "CONVERTED"
        db.add(
            AuditLog(
                actor_user_id=user.id,
                action="order_placed",
                resource_type="order",
                resource_id=order.id,
                outcome="success",
                details_json={"total_amount": order.total_amount, "restaurant_id": restaurant.id},
            )
        )
        db.flush()
        order_out = build_order_out(db, order)
        if idempotency_key:
            db.add(
                IdempotencyRecord(
                    user_id=user.id,
                    endpoint="/orders",
                    idempotency_key=idempotency_key,
                    request_hash=req_hash,
                    response_status=201,
                    response_body=order_out.model_dump(),
                )
            )
        db.commit()
        return order_out


def build_order_out(db: Session, order: Order) -> OrderOut:
    restaurant = db.get(Restaurant, order.restaurant_id)
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    events = (
        db.query(OrderEvent)
        .filter(OrderEvent.order_id == order.id)
        .order_by(OrderEvent.created_at.asc())
        .all()
    )
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else order.restaurant_id,
        confirmation_id=order.confirmation_id,
        orchestration_session_id=order.orchestration_session_id,
        status=order.status,
        subtotal=order.subtotal,
        tax_amount=order.tax_amount,
        delivery_fee=order.delivery_fee,
        discount_amount=order.discount_amount,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        failure_reason=order.failure_reason,
        placed_at=_as_utc(order.placed_at).isoformat(),
        updated_at=_as_utc(order.updated_at).isoformat(),
        items=[
            OrderItemOut(
                dish_id=it.dish_id,
                dish_name=it.dish_name_snapshot,
                veg_type=it.veg_type_snapshot,
                jain_friendly=it.jain_friendly_snapshot,
                allergens=list(it.allergens_snapshot or []),
                quantity=it.quantity,
                unit_price=it.unit_price_snapshot,
                line_total=it.line_total_snapshot,
            )
            for it in items
        ],
        events=[
            OrderEventOut(
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor=ev.actor,
                message=ev.message,
                created_at=_as_utc(ev.created_at).isoformat(),
            )
            for ev in events
        ],
    )


def list_user_orders(db: Session, user: User, limit: int = 50) -> list[OrderOut]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
        .all()
    )
    return [build_order_out(db, o) for o in orders]


def get_order_for_user(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return build_order_out(db, order)


def _auto_refund_captured_payments(db: Session, order: Order, reason: str) -> None:
    captured = (
        db.query(Payment)
        .filter(Payment.order_id == order.id, Payment.status == "CAPTURED")
        .all()
    )
    for pay in captured:
        get_payment_provider(pay.provider).refund_payment(db, pay, reason)


def cancel_order_for_user(db: Session, user: User, order_id: str, req: OrderCancelRequest) -> OrderOut:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if order.status in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel order in terminal status {order.status}",
        )
    if order.status == "OUT_FOR_DELIVERY":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is already out for delivery and cannot be cancelled",
        )

    prev = order.status
    reason = req.reason or "Cancelled by user"
    order.status = "CANCELLED"
    get_restaurant_provider().cancel_order(db, order.id, order.restaurant_id, reason)
    get_delivery_provider().cancel_dispatch(db, order.id, reason)
    db.add(
        OrderEvent(
            order_id=order.id,
            from_status=prev,
            to_status="CANCELLED",
            actor="user",
            message=reason,
            metadata_json={},
        )
    )
    _auto_refund_captured_payments(db, order, reason)
    db.commit()
    db.refresh(order)
    return build_order_out(db, order)


def get_order_tracking(db: Session, user: User, order_id: str) -> OrderTrackingResponse:
    order_out = get_order_for_user(db, user, order_id)
    stage_index = LIFECYCLE_STAGES.index(order_out.status) if order_out.status in LIFECYCLE_STAGES else 0
    if order_out.status in {"CANCELLED", "FAILED"}:
        progress = 0
        remaining = 0
    else:
        progress = round(((stage_index + 1) / len(LIFECYCLE_STAGES)) * 100)
        remaining = max(0, round(order_out.eta_minutes * (1.0 - stage_index / max(1, len(LIFECYCLE_STAGES) - 1))))

    return OrderTrackingResponse(
        order_id=order_out.id,
        restaurant_id=order_out.restaurant_id,
        restaurant_name=order_out.restaurant_name,
        status=order_out.status,
        eta_minutes=order_out.eta_minutes,
        remaining_minutes=remaining,
        progress_percent=progress,
        lifecycle_stages=LIFECYCLE_STAGES,
        failure_reason=order_out.failure_reason,
        events=order_out.events,
    )


def advance_order_status(
    db: Session,
    order: Order,
    to_status: str,
    actor: str = "simulator",
    message: str = "",
    failure_reason: Optional[str] = None,
) -> Order:
    prev = order.status
    order.status = to_status
    if failure_reason:
        order.failure_reason = failure_reason
    if to_status == "FAILED":
        metrics_registry.inc_order_failure()
        get_delivery_provider().cancel_dispatch(db, order.id, failure_reason or "Order failed")
        _auto_refund_captured_payments(db, order, failure_reason or "Order failed")
    db.add(
        OrderEvent(
            order_id=order.id,
            from_status=prev,
            to_status=to_status,
            actor=actor,
            message=message or f"Order transitioned from {prev} to {to_status}",
            metadata_json={},
        )
    )
    db.commit()
    db.refresh(order)
    return order

from __future__ import annotations

import secrets
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.geo import compute_eta_and_delivery_fee
from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.collaboration import GroupBasket, GroupBasketItem, GroupMember, GroupSession
from app.models.commerce import Cart, CartItem
from app.schemas.commerce import OrderPreviewRequest
from app.services.order_service import preview_order


def create_group_session(
    db: Session,
    organizer: User,
    name: str,
    city: Optional[str] = None,
    max_budget_per_person: Optional[int] = None,
) -> dict[str, Any]:
    profile = db.get(UserProfile, organizer.id)
    diet, allergens = get_user_restrictions(db, organizer)
    target_city = (city or (profile.city if profile else "Bengaluru")).strip()
    invite_token = f"grp_{secrets.token_urlsafe(16)}"

    group = GroupSession(
        organizer_user_id=organizer.id,
        name=name.strip(),
        city=target_city,
        invite_token=invite_token,
        status="OPEN",
        max_budget_per_person=max_budget_per_person,
    )
    db.add(group)
    db.flush()

    db.add(
        GroupMember(
            group_id=group.id,
            user_id=organizer.id,
            display_name=organizer.full_name,
            diet_snapshot=diet,
            allergens_snapshot=allergens,
            budget_cap=max_budget_per_person or (profile.default_budget if profile else 500),
        )
    )
    db.add(GroupBasket(group_id=group.id, conflict_summary={}))
    db.commit()
    return get_group_detail(db, organizer, group.id)


def join_group_session(
    db: Session,
    user: User,
    group_id: str,
    invite_token: str,
    budget_cap: Optional[int] = None,
) -> dict[str, Any]:
    group = db.get(GroupSession, group_id)
    if not group or group.invite_token != invite_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid group or invitation token")
    if group.status != "OPEN":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Group session is closed")

    existing = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group.id, GroupMember.user_id == user.id)
        .first()
    )
    if not existing:
        profile = db.get(UserProfile, user.id)
        diet, allergens = get_user_restrictions(db, user)
        db.add(
            GroupMember(
                group_id=group.id,
                user_id=user.id,
                display_name=user.full_name,
                diet_snapshot=diet,
                allergens_snapshot=allergens,
                budget_cap=budget_cap or group.max_budget_per_person or (profile.default_budget if profile else 500),
            )
        )
        db.commit()
    return get_group_detail(db, user, group.id)


def add_group_item(
    db: Session,
    user: User,
    group_id: str,
    dish_id: str,
    quantity: int = 1,
    shared_across_group: bool = False,
) -> dict[str, Any]:
    group = db.get(GroupSession, group_id)
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found")

    member = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group.id, GroupMember.user_id == user.id)
        .first()
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Join group before adding items")

    dish = db.get(Dish, dish_id)
    if not dish:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found")
    rest = db.get(Restaurant, dish.restaurant_id)
    if not rest or not rest.is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Restaurant is closed")

    # Individual safety check for the adding member
    own_safety = evaluate_dish_safety(
        db, dish, member.diet_snapshot, member.allergens_snapshot, user.id, persist_audit=True
    )
    if own_safety["status"] == "BLOCKED":
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=own_safety["reason"])

    # If shared item, verify ALL members' dietary & allergen constraints without revealing who has what!
    all_members = db.query(GroupMember).filter(GroupMember.group_id == group.id).all()
    if shared_across_group:
        for m in all_members:
            m_verdict = evaluate_dish_safety(db, dish, m.diet_snapshot, m.allergens_snapshot, m.user_id, persist_audit=False)
            if m_verdict["status"] == "BLOCKED":
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="GROUP_CONFLICT: Shared dish conflicts with one or more group member dietary/allergen constraints.",
                )

    basket = db.query(GroupBasket).filter(GroupBasket.group_id == group.id).first()
    assert basket is not None
    if basket.restaurant_id and basket.restaurant_id != rest.id:
        existing_items = db.query(GroupBasketItem).filter(GroupBasketItem.basket_id == basket.id).count()
        if existing_items > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Group basket is anchored to restaurant {basket.restaurant_id}.",
            )
    basket.restaurant_id = rest.id

    # Check member budget cap
    current_member_spend = sum(
        it.unit_price * it.quantity
        for it in db.query(GroupBasketItem)
        .filter(GroupBasketItem.basket_id == basket.id, GroupBasketItem.member_user_id == user.id)
        .all()
    )
    if current_member_spend + dish.price * quantity > member.budget_cap:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Adding item exceeds your personal group budget cap (₹{member.budget_cap}).",
        )

    db.add(
        GroupBasketItem(
            basket_id=basket.id,
            member_user_id=user.id,
            dish_id=dish.id,
            quantity=quantity,
            unit_price=dish.price,
            safety_status=own_safety["status"],
        )
    )
    db.commit()
    return get_group_detail(db, user, group.id)


def get_group_detail(db: Session, viewer: User, group_id: str) -> dict[str, Any]:
    group = db.get(GroupSession, group_id)
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found")

    viewer_member = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group.id, GroupMember.user_id == viewer.id)
        .first()
    )
    if not viewer_member and not viewer.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group")

    members = db.query(GroupMember).filter(GroupMember.group_id == group.id).all()
    basket = db.query(GroupBasket).filter(GroupBasket.group_id == group.id).first()
    items = db.query(GroupBasketItem).filter(GroupBasketItem.basket_id == basket.id).all() if basket else []

    # Privacy-preserving member list: NEVER leak another user's diet or allergens!
    members_public = []
    for m in members:
        is_self = m.user_id == viewer.id
        entry: dict[str, Any] = {
            "user_id": m.user_id,
            "display_name": m.display_name,
            "is_organizer": m.user_id == group.organizer_user_id,
            "is_self": is_self,
        }
        if is_self:
            entry["my_diet"] = m.diet_snapshot
            entry["my_allergens"] = list(m.allergens_snapshot or [])
            entry["my_budget_cap"] = m.budget_cap
        members_public.append(entry)

    # Aggregate conflict check across basket items (anonymized, no member profile leak)
    conflict_alerts: list[dict[str, Any]] = []
    items_out: list[dict[str, Any]] = []
    member_subtotals: dict[str, int] = {m.user_id: 0 for m in members}
    subtotal = 0

    for it in items:
        dish = db.get(Dish, it.dish_id)
        if not dish:
            continue
        line_total = it.unit_price * it.quantity
        subtotal += line_total
        member_subtotals[it.member_user_id] = member_subtotals.get(it.member_user_id, 0) + line_total
        owner_member = next((m for m in members if m.user_id == it.member_user_id), None)

        affected_count = 0
        for m in members:
            if m.user_id == it.member_user_id:
                continue
            v = evaluate_dish_safety(db, dish, m.diet_snapshot, m.allergens_snapshot, persist_audit=False)
            if v["status"] == "BLOCKED":
                affected_count += 1
        if affected_count > 0:
            conflict_alerts.append(
                {
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "warning": (
                        f"'{dish.name}' has dietary/allergen conflict with {affected_count} other participant(s) "
                        "(keep strictly packaged separately; member profiles remain private)."
                    ),
                }
            )

        items_out.append(
            {
                "id": it.id,
                "dish_id": dish.id,
                "dish_name": dish.name,
                "member_display_name": owner_member.display_name if owner_member else "Member",
                "is_mine": it.member_user_id == viewer.id,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
                "line_total": line_total,
                "safety_status": it.safety_status,
            }
        )

    rest = db.get(Restaurant, basket.restaurant_id) if basket and basket.restaurant_id else None
    delivery_fee = 0
    eta_minutes = 0
    if rest and items_out:
        eta_info = compute_eta_and_delivery_fee(20, rest.lat, rest.lng, None, None, group.city, subtotal)
        delivery_fee = eta_info["delivery_fee"]
        eta_minutes = eta_info["eta_minutes"]

    n_members = max(1, len(members))
    fee_share = delivery_fee // n_members
    contributions = [
        {
            "display_name": m.display_name,
            "items_subtotal": member_subtotals.get(m.user_id, 0),
            "delivery_fee_share": fee_share if items_out else 0,
            "estimated_share": member_subtotals.get(m.user_id, 0) + (fee_share if items_out else 0),
        }
        for m in members
    ]

    return {
        "group_id": group.id,
        "name": group.name,
        "city": group.city,
        "status": group.status,
        "invite_token": group.invite_token if viewer.id == group.organizer_user_id else None,
        "restaurant_id": rest.id if rest else None,
        "restaurant_name": rest.name if rest else None,
        "members": members_public,
        "items": items_out,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total_amount": subtotal + delivery_fee,
        "eta_minutes": eta_minutes,
        "contributions": contributions,
        "conflict_alerts": conflict_alerts,
        "privacy_guarantee": "Individual dietary restrictions and allergen profiles are never exposed to other group members.",
    }


def list_user_groups(db: Session, user: User) -> list[dict[str, Any]]:
    member_rows = db.query(GroupMember).filter(GroupMember.user_id == user.id).all()
    return [get_group_detail(db, user, m.group_id) for m in member_rows]


def preview_group_checkout(db: Session, organizer: User, group_id: str) -> dict[str, Any]:
    group = db.get(GroupSession, group_id)
    if not group or group.organizer_user_id != organizer.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only group organizer can preview checkout")
    basket = db.query(GroupBasket).filter(GroupBasket.group_id == group.id).first()
    if not basket or not basket.restaurant_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Group basket is empty")
    items = db.query(GroupBasketItem).filter(GroupBasketItem.basket_id == basket.id).all()
    if not items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Group basket has no items")

    # Sync organizer's active cart cleanly for standard two-stage confirmation
    cart = db.query(Cart).filter(Cart.user_id == organizer.id, Cart.status == "ACTIVE").first()
    if cart is None:
        cart = Cart(user_id=organizer.id, status="ACTIVE")
        db.add(cart)
        db.flush()
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    cart.restaurant_id = basket.restaurant_id
    grouped_qty: dict[str, int] = {}
    for it in items:
        grouped_qty[it.dish_id] = grouped_qty.get(it.dish_id, 0) + it.quantity
    for did, qty in grouped_qty.items():
        d = db.get(Dish, did)
        if d:
            db.add(CartItem(cart_id=cart.id, dish_id=did, quantity=qty, unit_price_snapshot=d.price))
    db.commit()

    preview = preview_order(db, organizer, OrderPreviewRequest(delivery_city=group.city))
    return {"group_id": group.id, "preview": preview.model_dump()}

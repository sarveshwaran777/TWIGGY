from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user, get_optional_user
from app.database import get_db
from app.models.auth import User
from app.models.commerce import Order
from app.schemas.commerce import (
    CartAddItemRequest,
    CartOut,
    CartUpdateItemRequest,
    DishOut,
    OrderCancelRequest,
    OrderOut,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderTrackingResponse,
    RestaurantOut,
)
from app.services.cart_service import (
    add_item_to_cart,
    build_cart_response,
    delete_cart_item,
    get_or_create_active_cart,
    update_cart_item,
)
from app.services.catalog_service import (
    get_dish_detail,
    get_restaurant_detail,
    get_restaurant_menu,
    search_restaurants,
)
from app.services.order_service import (
    advance_order_status,
    build_order_out,
    cancel_order_for_user,
    get_order_for_user,
    get_order_tracking,
    list_user_orders,
    place_order,
    preview_order,
)


router = APIRouter(tags=["commerce"])


@router.get("/restaurants", response_model=list[RestaurantOut])
def list_restaurants_endpoint(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    search: Optional[str] = None,
    diet: Optional[str] = None,
    exclude_allergens: Optional[str] = Query(default=None, description="Comma-separated allergens"),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    max_price: Optional[int] = Query(default=None, ge=1),
    max_eta: Optional[int] = Query(default=None, ge=5, le=180),
    is_open: Optional[bool] = None,
    price_band: Optional[int] = Query(default=None, ge=1, le=4),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[RestaurantOut]:
    allergens_list = (
        [a.strip() for a in exclude_allergens.split(",") if a.strip()]
        if exclude_allergens is not None
        else None
    )
    return search_restaurants(
        db=db,
        user=user,
        city=city,
        cuisine=cuisine,
        search=search,
        min_rating=min_rating,
        is_open=is_open,
        price_band=price_band,
        diet=diet,
        exclude_allergens=allergens_list,
        max_price=max_price,
        max_eta=max_eta,
        limit=limit,
        offset=offset,
    )


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantOut)
def get_restaurant_endpoint(
    restaurant_id: str,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RestaurantOut:
    return get_restaurant_detail(db, restaurant_id, user)


@router.get("/restaurants/{restaurant_id}/menu", response_model=list[DishOut])
def get_menu_endpoint(
    restaurant_id: str,
    diet: Optional[str] = None,
    exclude_allergens: Optional[str] = Query(default=None, description="Comma-separated allergens"),
    max_price: Optional[int] = Query(default=None, ge=1),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5),
    jain_only: Optional[bool] = None,
    search: Optional[str] = None,
    safe_only: bool = False,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[DishOut]:
    allergens_list = (
        [a.strip() for a in exclude_allergens.split(",") if a.strip()]
        if exclude_allergens is not None
        else None
    )
    return get_restaurant_menu(
        db=db,
        restaurant_id=restaurant_id,
        user=user,
        diet=diet,
        exclude_allergens=allergens_list,
        max_price=max_price,
        min_rating=min_rating,
        max_spice=max_spice,
        jain_only=jain_only,
        search=search,
        safe_only=safe_only,
    )


@router.get("/dishes/{dish_id}", response_model=DishOut)
def get_dish_endpoint(
    dish_id: str,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> DishOut:
    return get_dish_detail(db, dish_id, user)


@router.get("/cart", response_model=CartOut)
def get_cart_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    cart = get_or_create_active_cart(db, user.id)
    return build_cart_response(db, user, cart)


@router.post("/cart/items", response_model=CartOut)
def add_cart_item_endpoint(
    req: CartAddItemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return add_item_to_cart(db, user, req)


@router.patch("/cart/items/{item_id}", response_model=CartOut)
def patch_cart_item_endpoint(
    item_id: str,
    req: CartUpdateItemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return update_cart_item(db, user, item_id, req)


@router.delete("/cart/items/{item_id}", response_model=CartOut)
def delete_cart_item_endpoint(
    item_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return delete_cart_item(db, user, item_id)


@router.post("/orders/preview", response_model=OrderPreviewResponse)
def preview_order_endpoint(
    req: OrderPreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    return preview_order(db, user, req)


@router.post("/orders", response_model=OrderOut, status_code=201)
def place_order_endpoint(
    req: OrderPlaceRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return place_order(db, user, req, idempotency_key=idempotency_key)


@router.get("/orders", response_model=list[OrderOut])
def list_orders_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    return list_user_orders(db, user)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order_endpoint(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return get_order_for_user(db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order_endpoint(
    order_id: str,
    req: OrderCancelRequest = OrderCancelRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return cancel_order_for_user(db, user, order_id, req)


@router.get("/orders/{order_id}/tracking", response_model=OrderTrackingResponse)
def track_order_endpoint(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderTrackingResponse:
    return get_order_tracking(db, user, order_id)


class SimulateFailureRequest(BaseModel):
    reason: str = Field(default="Restaurant rejected order due to kitchen item stockout", max_length=255)


@router.post("/orders/{order_id}/simulate-failure", response_model=OrderOut)
def simulate_order_failure_endpoint(
    order_id: str,
    req: SimulateFailureRequest = SimulateFailureRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if order.status in {"DELIVERED", "CANCELLED", "FAILED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Order already {order.status}")
    updated = advance_order_status(
        db,
        order,
        to_status="FAILED",
        actor="restaurant_simulator",
        message=req.reason,
        failure_reason=req.reason,
    )
    return build_order_out(db, updated)

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    sanitized_description: str
    has_suspicious_description: bool = False
    suspicious_patterns: List[str] = Field(default_factory=list)
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    eta_minutes: Optional[int] = None
    distance_km: Optional[float] = None
    trust_score: Optional[float] = None
    merchant_classification: str = "synthetic_evaluation_dataset"
    is_commercial_verified: bool = False


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: Optional[str] = None
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    inferred_risk_tags: List[str] = Field(default_factory=list)
    price: int
    prep_minutes: int
    rating: float
    safety_status: Optional[str] = None
    cross_contamination_status: str = "UNKNOWN"
    safety_reason: Optional[str] = None


class CartAddItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)
    notes: Optional[str] = Field(default=None, max_length=255)
    orchestration_session_id: Optional[str] = Field(default=None, max_length=48)
    acknowledge_unknown_allergen: bool = False
    replace_existing_restaurant_cart: bool = False


class CartUpdateItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)
    notes: Optional[str] = Field(default=None, max_length=255)


class CartItemOut(BaseModel):
    id: str
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    quantity: int
    unit_price: int
    line_total: int
    safety_status: str
    cross_contamination_status: str
    safety_reason: str
    notes: Optional[str] = None


class CartOut(BaseModel):
    cart_id: str
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    city: str
    items: List[CartItemOut]
    subtotal: int
    tax_amount: int = 0
    delivery_fee: int
    discount_amount: int
    total_amount: int
    eta_minutes: int
    safety_status: str
    cross_contamination_status: str
    safety_warnings: List[str] = Field(default_factory=list)
    requires_high_value_ack: bool
    item_count: int


class OrderPreviewRequest(BaseModel):
    delivery_address: Optional[str] = Field(default=None, max_length=255)
    delivery_city: Optional[str] = Field(default=None, max_length=64)
    delivery_lat: Optional[float] = None
    delivery_lng: Optional[float] = None
    promo_code: Optional[str] = Field(default=None, max_length=32)
    acknowledge_unknown_allergen: bool = False


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    cart_hash: str
    items: List[CartItemOut]
    subtotal: int
    tax_amount: int = 0
    delivery_fee: int
    discount_amount: int
    total_amount: int
    eta_minutes: int
    delivery_address: str
    delivery_city: str
    safety_status: str
    cross_contamination_status: str
    requires_high_value_ack: bool
    high_value_threshold: int
    expires_at: str
    disclaimer: str


class OrderPlaceRequest(BaseModel):
    confirmation_id: str = Field(min_length=8, max_length=48)
    approved: bool = Field(...)
    high_value_approved: bool = False
    acknowledge_unknown_allergen: bool = False


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: List[str]
    quantity: int
    unit_price: int
    line_total: int


class OrderEventOut(BaseModel):
    from_status: Optional[str] = None
    to_status: str
    actor: str
    message: str
    created_at: str


class OrderOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    confirmation_id: str
    orchestration_session_id: Optional[str] = None
    status: str
    subtotal: int
    tax_amount: int = 0
    delivery_fee: int
    discount_amount: int
    total_amount: int
    eta_minutes: int
    delivery_address: str
    delivery_city: str
    failure_reason: Optional[str] = None
    placed_at: str
    updated_at: str
    items: List[OrderItemOut]
    events: List[OrderEventOut] = Field(default_factory=list)


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = Field(default="Cancelled by user", max_length=255)


class OrderTrackingResponse(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    eta_minutes: int
    remaining_minutes: int
    progress_percent: int
    lifecycle_stages: List[str]
    failure_reason: Optional[str] = None
    events: List[OrderEventOut]

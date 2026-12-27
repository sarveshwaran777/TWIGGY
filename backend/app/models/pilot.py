from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base_types import Base, JSONBCompat, new_uuid, utcnow


class PilotMerchant(Base):
    """Commercial pilot restaurant onboarding entity — strictly separate from the 120 synthetic dataset rows."""

    __tablename__ = "pilot_merchants"
    __table_args__ = (
        Index("ix_pilot_merchants_city_verified_open", "city", "is_commercial_verified", "is_open"),
    )

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    legal_entity_name: Mapped[str] = mapped_column(String(200), nullable=False)
    fssai_license: Mapped[str] = mapped_column(String(32), nullable=False)
    gstin: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    contact_phone: Mapped[str] = mapped_column(String(24), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False, default="10:00-22:30")
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    merchant_classification: Mapped[str] = mapped_column(
        String(48), nullable=False, default="commercial_pilot_merchant"
    )
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_VERIFICATION", index=True
    )
    is_commercial_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    verified_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    dishes: Mapped[List["PilotDish"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )


class PilotDish(Base):
    """Commercial pilot restaurant dish with explicit merchant ingredient, allergen & pricing declarations."""

    __tablename__ = "pilot_dishes"
    __table_args__ = (
        Index("ix_pilot_dishes_merchant_avail", "merchant_id", "is_available"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    merchant_id: Mapped[str] = mapped_column(
        String(24), ForeignKey("pilot_merchants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False, default="veg")
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    ingredients: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    allergens: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    shared_equipment_risks: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    kitchen_certified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    certificate_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    declaration_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    merchant: Mapped["PilotMerchant"] = relationship(back_populates="dishes")


class PilotOrder(Base):
    """Order lifecycle for verified commercial pilot merchants (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)."""

    __tablename__ = "pilot_orders"
    __table_args__ = (
        Index("ix_pilot_orders_merchant_status", "merchant_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    merchant_id: Mapped[str] = mapped_column(
        String(24), ForeignKey("pilot_merchants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    confirmation_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PLACED", index=True)
    subtotal: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    delivery_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=29)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PASS")
    cross_contamination_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    delivery_city: Mapped[str] = mapped_column(String(64), nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(255), nullable=False)
    items_snapshot: Mapped[List[Dict[str, Any]]] = mapped_column(JSONBCompat, nullable=False, default=list)
    status_history: Mapped[List[Dict[str, Any]]] = mapped_column(JSONBCompat, nullable=False, default=list)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

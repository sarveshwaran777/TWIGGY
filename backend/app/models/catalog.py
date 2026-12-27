from __future__ import annotations

from datetime import datetime
from typing import Any, List
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base_types import Base, JSONBCompat, new_uuid, utcnow


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (Index("ix_restaurants_city_open_rating", "city", "is_open", "rating"),)

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    dishes: Mapped[List["Dish"]] = relationship(back_populates="restaurant", cascade="all, delete-orphan")
    data_versions: Mapped[List["RestaurantDataVersion"]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan"
    )


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        Index("ix_dishes_rest_veg_price", "restaurant_id", "veg_type", "price"),
        Index("ix_dishes_rest_rating_price", "restaurant_id", "rating", "price"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    allergens: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    price: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False, index=True)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")
    safety_metadata: Mapped["DishSafetyMetadata | None"] = relationship(
        back_populates="dish", uselist=False, cascade="all, delete-orphan"
    )


class RestaurantDataVersion(Base):
    __tablename__ = "restaurant_data_versions"
    __table_args__ = (Index("ix_rdv_rest_imported", "restaurant_id", "imported_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    has_suspicious_description: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    suspicious_patterns: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    sanitized_description: Mapped[str] = mapped_column(Text, nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="data_versions")


class DishSafetyMetadata(Base):
    __tablename__ = "dish_safety_metadata"

    dish_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True
    )
    declared_allergens_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ingredient_evidence_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cross_contamination_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    inferred_risk_tags: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    semantic_vector: Mapped[dict[str, float]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    dish: Mapped["Dish"] = relationship(back_populates="safety_metadata")

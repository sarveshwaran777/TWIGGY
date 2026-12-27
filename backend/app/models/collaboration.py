from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base_types import Base, JSONBCompat, new_uuid, utcnow


class GroupSession(Base):
    __tablename__ = "group_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organizer_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    invite_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")
    max_budget_per_person: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    members: Mapped[List["GroupMember"]] = relationship(back_populates="group", cascade="all, delete-orphan")
    basket: Mapped["GroupBasket | None"] = relationship(
        back_populates="group", uselist=False, cascade="all, delete-orphan"
    )


class GroupMember(Base):
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_member_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    group_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("group_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    diet_snapshot: Mapped[str] = mapped_column(String(24), nullable=False)
    allergens_snapshot: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    budget_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    group: Mapped["GroupSession"] = relationship(back_populates="members")


class GroupBasket(Base):
    __tablename__ = "group_baskets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    group_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("group_sessions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    restaurant_id: Mapped[Optional[str]] = mapped_column(
        String(16), ForeignKey("restaurants.id"), nullable=True
    )
    conflict_summary: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    group: Mapped["GroupSession"] = relationship(back_populates="basket")
    items: Mapped[List["GroupBasketItem"]] = relationship(
        back_populates="basket", cascade="all, delete-orphan"
    )


class GroupBasketItem(Base):
    __tablename__ = "group_basket_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    basket_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("group_baskets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    basket: Mapped["GroupBasket"] = relationship(back_populates="items")

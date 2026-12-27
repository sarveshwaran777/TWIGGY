from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base_types import Base, JSONBCompat, new_uuid, utcnow


class RecoveryCase(Base):
    __tablename__ = "recovery_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    failure_cause: Mapped[str] = mapped_column(Text, nullable=False)
    original_intent: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    preserved_constraints: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="CANDIDATES_READY")
    selected_confirmation_id: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    candidates: Mapped[List["RecoveryCandidate"]] = relationship(
        back_populates="recovery_case", cascade="all, delete-orphan"
    )


class RecoveryCandidate(Base):
    __tablename__ = "recovery_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    recovery_case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"), nullable=False)
    dish_ids: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    estimated_total: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_eta: Mapped[int] = mapped_column(Integer, nullable=False)
    price_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_status: Mapped[str] = mapped_column(String(16), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    recovery_case: Mapped["RecoveryCase"] = relationship(back_populates="candidates")

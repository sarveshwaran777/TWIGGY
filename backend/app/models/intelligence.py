from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base_types import Base, JSONBCompat, new_uuid, utcnow


class SafetyAssessment(Base):
    __tablename__ = "safety_assessments"
    __table_args__ = (Index("ix_safety_user_eval", "user_id", "evaluated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dish_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cart_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    diet_status: Mapped[str] = mapped_column(String(16), nullable=False)
    declared_allergen_status: Mapped[str] = mapped_column(String(16), nullable=False)
    cross_contamination_status: Mapped[str] = mapped_column(String(16), nullable=False)
    user_restrictions: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    dish_snapshot: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    evidence: Mapped[List["SafetyEvidence"]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan"
    )


class SafetyEvidence(Base):
    __tablename__ = "safety_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assessment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("safety_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_source: Mapped[str] = mapped_column(String(120), nullable=False)
    signal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    assessment: Mapped["SafetyAssessment"] = relationship(back_populates="evidence")


class UserPreference(Base):
    __tablename__ = "user_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    preference_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    preference_key: Mapped[str] = mapped_column(String(120), nullable=False)
    preference_value: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="learned")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class UserPreferenceEvent(Base):
    __tablename__ = "user_preference_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SubstitutionCandidate(Base):
    __tablename__ = "substitution_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"), nullable=False)
    candidate_dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"), nullable=False)
    request_reason: Mapped[str] = mapped_column(String(255), nullable=False)
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    price_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    spice_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_status: Mapped[str] = mapped_column(String(16), nullable=False)
    approved_by_user: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TrustAssessment(Base):
    __tablename__ = "trust_assessments"
    __table_args__ = (Index("ix_trust_rest_assessed", "restaurant_id", "assessed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    completeness_score: Mapped[float] = mapped_column(Float, nullable=False)
    freshness_score: Mapped[float] = mapped_column(Float, nullable=False)
    availability_score: Mapped[float] = mapped_column(Float, nullable=False)
    allergen_metadata_score: Mapped[float] = mapped_column(Float, nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    injection_risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    has_prompt_injection: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_json: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    reasons: Mapped[List[str]] = mapped_column(JSONBCompat, nullable=False, default=list)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class MultiRestaurantSession(Base):
    __tablename__ = "multi_restaurant_sessions"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    meal_goal: Mapped[str] = mapped_column(String(255), nullable=False)
    total_budget: Mapped[int] = mapped_column(Integer, nullable=False)
    combined_total: Mapped[int] = mapped_column(Integer, nullable=False)
    max_eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PLANNED")
    plan_payload: Mapped[Dict[str, Any]] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

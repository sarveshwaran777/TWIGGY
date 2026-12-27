from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class RecommendRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    city: Optional[str] = Field(default=None, max_length=64)
    max_budget: Optional[int] = Field(default=None, ge=1)
    max_eta_minutes: Optional[int] = Field(default=None, ge=5)
    cuisine: Optional[str] = Field(default=None, max_length=64)
    limit: int = Field(default=8, ge=1, le=30)
    allow_unknown_fallback: bool = False


class SafetyEvaluateRequest(BaseModel):
    dish_id: Optional[str] = Field(default=None, max_length=16)
    dish_ids: Optional[List[str]] = None
    diet_override: Optional[str] = Field(default=None, max_length=24)
    allergens_override: Optional[List[str]] = None
    persist_audit: bool = True


class SubstitutionSearchRequest(BaseModel):
    original_dish_id: str = Field(min_length=1, max_length=16)
    request_reason: str = Field(default="less spicy", max_length=255)
    same_restaurant_only: bool = False
    limit: int = Field(default=5, ge=1, le=15)


class SubstitutionApproveRequest(BaseModel):
    replace_in_cart: bool = True


class OptimizerSolveRequest(BaseModel):
    budget: int = Field(ge=50, le=50000)
    cuisine: Optional[str] = Field(default=None, max_length=64)
    max_eta_minutes: Optional[int] = Field(default=None, ge=5)
    min_items: int = Field(default=1, ge=1, le=5)
    max_items: int = Field(default=2, ge=1, le=5)


class MultiRestaurantPlanRequest(BaseModel):
    meal_goal: str = Field(min_length=1, max_length=255)
    total_budget: int = Field(ge=100, le=50000)
    dish_ids: Optional[List[str]] = None
    cuisines: Optional[List[str]] = None


class PreferenceUpsertItem(BaseModel):
    preference_type: str = Field(default="cuisine", max_length=32)
    preference_key: str = Field(min_length=1, max_length=120)
    preference_value: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.85, ge=0.05, le=0.99)
    source: str = Field(default="explicit", max_length=32)


class PreferencesPatchRequest(BaseModel):
    memory_enabled: Optional[bool] = None
    upsert_item: Optional[PreferenceUpsertItem] = None
    delete_preference_id: Optional[str] = None
    clear_all: bool = False


class GroupCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    city: Optional[str] = Field(default=None, max_length=64)
    max_budget_per_person: Optional[int] = Field(default=None, ge=50, le=50000)


class GroupJoinRequest(BaseModel):
    invite_token: str = Field(min_length=6, max_length=64)
    budget_cap: Optional[int] = Field(default=None, ge=50, le=50000)


class GroupAddItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=20)
    shared_across_group: bool = False


class TrustEvaluateRequest(BaseModel):
    restaurant_id: Optional[str] = Field(default=None, max_length=16)
    city: Optional[str] = Field(default=None, max_length=64)
    persist: bool = True


class RecoveryTriggerRequest(BaseModel):
    failure_cause: Optional[str] = Field(default=None, max_length=255)


class RecoveryPrepareConfirmationRequest(BaseModel):
    candidate_id: str = Field(min_length=1, max_length=64)

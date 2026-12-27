from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


LanguageCode = Literal["auto", "en-IN", "ta-IN", "hi-IN"]


class AgentChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str = Field(min_length=1, max_length=1500)
    language: LanguageCode = "auto"
    stream: bool = False

    @field_validator("message")
    @classmethod
    def _reject_blank_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message must not be empty or whitespace only")
        return stripped


class PendingActionOut(BaseModel):
    proposal_id: str
    action: str
    status: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    preview_summary: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str
    expires_at: str


class AgentChatResponse(BaseModel):
    conversation_id: str
    reply: str
    voice_summary: str
    language: str
    provider: str
    model: Optional[str] = None
    tool_model: Optional[str] = None
    provider_fallback_used: bool = False
    filtered_reasoning: bool = False
    streamed: bool = False
    actions: List[Dict[str, Any]] = Field(default_factory=list)
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    pending_actions: List[PendingActionOut] = Field(default_factory=list)
    cart: Optional[Dict[str, Any]] = None
    checkout_preview: Optional[Dict[str, Any]] = None
    latency_ms: int = 0
    estimated_cost_usd: float = 0.0


class AgentActionDecisionResponse(BaseModel):
    proposal_id: str
    action: str
    status: str
    cart: Optional[Dict[str, Any]] = None
    result: Dict[str, Any] = Field(default_factory=dict)
    decided_at: Optional[str] = None


class UserFoodPreferencesUpdate(BaseModel):
    consent_given: bool
    preferred_language: Optional[str] = None
    preferences: Dict[str, Any] = Field(default_factory=dict)


class UserFoodPreferencesOut(BaseModel):
    user_id: str
    consent_given: bool
    consent_at: Optional[str] = None
    preferred_language: str
    preferences: Dict[str, Any] = Field(default_factory=dict)
    updated_at: str

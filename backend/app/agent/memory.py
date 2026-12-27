from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.database import locked_transaction
from app.innovations.preferences import SENSITIVE_BLOCKED_ATTRIBUTES
from app.models.agent import UserFoodPreference
from app.models.auth import User


def get_user_food_preferences(db: Session, user: User) -> Dict[str, Any]:
    row = db.query(UserFoodPreference).filter(UserFoodPreference.user_id == user.id).first()
    if not row:
        now = datetime.now(timezone.utc)
        return {
            "user_id": user.id,
            "consent_given": False,
            "consent_at": None,
            "preferred_language": agent_settings.TWIGGY_DEFAULT_LANGUAGE,
            "preferences": {},
            "updated_at": now.isoformat(),
        }
    return {
        "user_id": row.user_id,
        "consent_given": bool(row.consent_given),
        "consent_at": row.consent_at.isoformat() if row.consent_at else None,
        "preferred_language": row.preferred_language,
        "preferences": dict(row.preferences or {}) if row.consent_given else {},
        "updated_at": row.updated_at.isoformat(),
    }


def update_user_food_preferences(
    db: Session,
    user: User,
    consent_given: bool,
    preferences: Dict[str, Any],
    preferred_language: str | None = None,
) -> Dict[str, Any]:
    # Filter out any sensitive demographic/medical attributes from memory storage
    cleaned_prefs = {
        k: v for k, v in (preferences or {}).items() if k.lower() not in SENSITIVE_BLOCKED_ATTRIBUTES
    }
    now = datetime.now(timezone.utc)
    with locked_transaction(db):
        row = db.query(UserFoodPreference).filter(UserFoodPreference.user_id == user.id).first()
        if not row:
            row = UserFoodPreference(user_id=user.id)
            db.add(row)
        row.consent_given = bool(consent_given)
        if consent_given:
            row.consent_at = row.consent_at or now
            row.preferences = cleaned_prefs
        else:
            row.consent_at = None
            row.preferences = {}
        if preferred_language:
            row.preferred_language = preferred_language
        row.updated_at = now
        db.commit()
        db.refresh(row)

    return get_user_food_preferences(db, user)


def delete_user_food_preferences(db: Session, user: User) -> Dict[str, Any]:
    with locked_transaction(db):
        row = db.query(UserFoodPreference).filter(UserFoodPreference.user_id == user.id).first()
        if row:
            db.delete(row)
            db.commit()
    return {"deleted": True, "user_id": user.id}

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.auth import User, UserProfile
from app.models.intelligence import UserPreference, UserPreferenceEvent


SENSITIVE_BLOCKED_ATTRIBUTES = {
    "religion", "caste", "ethnicity", "race", "political", "politics",
    "medical_condition", "disease", "disability", "gender", "sexual_orientation", "income",
}


def get_active_preference_weights(db: Session, user_id: str, memory_enabled: bool = True) -> dict[str, Any]:
    if not memory_enabled:
        return {"cuisine": {}, "rejected_dishes": set(), "favorite_dishes": set()}

    rows = (
        db.query(UserPreference)
        .filter(UserPreference.user_id == user_id, UserPreference.is_active == True)  # noqa: E712
        .all()
    )
    cuisines: dict[str, float] = {}
    rejected: set[str] = set()
    favorites: set[str] = set()
    for row in rows:
        if row.preference_type == "cuisine":
            cuisines[row.preference_key.lower()] = row.confidence
        elif row.preference_type == "rejected_dish":
            rejected.add(row.preference_key)
        elif row.preference_type == "favorite_dish":
            favorites.add(row.preference_key)
    return {"cuisine": cuisines, "rejected_dishes": rejected, "favorite_dishes": favorites}


def list_user_preferences(db: Session, user: User) -> dict[str, Any]:
    profile = db.get(UserProfile, user.id)
    prefs = (
        db.query(UserPreference)
        .filter(UserPreference.user_id == user.id)
        .order_by(UserPreference.confidence.desc(), UserPreference.updated_at.desc())
        .all()
    )
    events = (
        db.query(UserPreferenceEvent)
        .filter(UserPreferenceEvent.user_id == user.id)
        .order_by(UserPreferenceEvent.created_at.desc())
        .limit(20)
        .all()
    )
    return {
        "memory_enabled": profile.memory_enabled if profile else True,
        "preferences": [
            {
                "id": p.id,
                "preference_type": p.preference_type,
                "preference_key": p.preference_key,
                "preference_value": p.preference_value,
                "confidence": p.confidence,
                "source": p.source,
                "is_active": p.is_active,
                "updated_at": p.updated_at.isoformat(),
            }
            for p in prefs
        ],
        "recent_events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "payload": e.payload,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


def upsert_preference(
    db: Session,
    user: User,
    preference_type: str,
    preference_key: str,
    preference_value: dict[str, Any],
    confidence: float = 0.7,
    source: str = "explicit",
) -> UserPreference:
    combined_check = f"{preference_type} {preference_key}".lower()
    if any(term in combined_check for term in SENSITIVE_BLOCKED_ATTRIBUTES):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Storing or inferring sensitive demographic/medical attributes is prohibited.",
        )
    existing = (
        db.query(UserPreference)
        .filter(
            UserPreference.user_id == user.id,
            UserPreference.preference_type == preference_type,
            UserPreference.preference_key == preference_key,
        )
        .first()
    )
    if existing:
        existing.preference_value = preference_value
        existing.confidence = min(0.99, max(0.05, confidence))
        existing.source = source
        existing.is_active = True
        pref = existing
    else:
        pref = UserPreference(
            user_id=user.id,
            preference_type=preference_type,
            preference_key=preference_key,
            preference_value=preference_value,
            confidence=min(0.99, max(0.05, confidence)),
            source=source,
            is_active=True,
        )
        db.add(pref)

    db.add(
        UserPreferenceEvent(
            user_id=user.id,
            event_type=f"preference_{source}",
            payload={"type": preference_type, "key": preference_key, "value": preference_value},
        )
    )
    db.commit()
    db.refresh(pref)
    return pref


def learn_from_order_signal(
    db: Session,
    user: User,
    cuisine: str,
    dish_id: str,
    dish_name: str,
    total_amount: int,
) -> None:
    profile = db.get(UserProfile, user.id)
    if profile and not profile.memory_enabled:
        return
    existing = (
        db.query(UserPreference)
        .filter(
            UserPreference.user_id == user.id,
            UserPreference.preference_type == "cuisine",
            UserPreference.preference_key == cuisine,
        )
        .first()
    )
    new_conf = min(0.95, (existing.confidence + 0.12) if existing else 0.58)
    upsert_preference(
        db,
        user,
        preference_type="cuisine",
        preference_key=cuisine,
        preference_value={"last_dish_id": dish_id, "last_dish_name": dish_name, "last_total": total_amount},
        confidence=new_conf,
        source="learned",
    )


def update_preferences_settings(
    db: Session,
    user: User,
    memory_enabled: Optional[bool] = None,
    upsert_item: Optional[dict[str, Any]] = None,
    delete_preference_id: Optional[str] = None,
    clear_all: bool = False,
) -> dict[str, Any]:
    profile = db.get(UserProfile, user.id)
    if memory_enabled is not None and profile is not None:
        profile.memory_enabled = memory_enabled
        db.add(
            UserPreferenceEvent(
                user_id=user.id,
                event_type="memory_toggled",
                payload={"memory_enabled": memory_enabled},
            )
        )
        db.commit()

    if clear_all:
        db.query(UserPreference).filter(UserPreference.user_id == user.id).delete()
        db.add(UserPreferenceEvent(user_id=user.id, event_type="preferences_cleared", payload={}))
        db.commit()
    elif delete_preference_id:
        row = db.get(UserPreference, delete_preference_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preference record not found")
        db.delete(row)
        db.commit()

    if upsert_item:
        upsert_preference(
            db=db,
            user=user,
            preference_type=str(upsert_item.get("preference_type", "cuisine")),
            preference_key=str(upsert_item["preference_key"]),
            preference_value=dict(upsert_item.get("preference_value", {})),
            confidence=float(upsert_item.get("confidence", 0.85)),
            source=str(upsert_item.get("source", "explicit")),
        )

    return list_user_preferences(db, user)

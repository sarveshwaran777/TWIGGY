from __future__ import annotations

import uuid
from typing import Iterable

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.geo import resolve_city_coords
from app.core.security import create_access_token, hash_password, verify_password
from app.models.agents_mcp import AuditLog
from app.models.auth import AuthToken, User, UserAllergen, UserProfile
from app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RegisterRequest,
)


def _normalize_allergens(allergens: Iterable[str]) -> list[str]:
    cleaned: list[str] = []
    for a in allergens:
        norm = str(a).strip().lower()
        if norm and norm not in cleaned:
            cleaned.append(norm)
    return cleaned


def build_profile_response(user: User, db: Session) -> ProfileResponse:
    profile = db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    allergens = [
        ua.allergen
        for ua in db.query(UserAllergen)
        .filter(UserAllergen.user_id == user.id)
        .order_by(UserAllergen.allergen)
        .all()
    ]
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_eval_user=user.is_eval_user,
        is_admin=user.is_admin,
        address_line=profile.address_line,
        city=profile.city,
        lat=profile.lat,
        lng=profile.lng,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=allergens,
        default_budget=profile.default_budget,
        spice_tolerance=profile.spice_tolerance,
        memory_enabled=profile.memory_enabled,
    )


def register_user(db: Session, req: RegisterRequest, is_admin: bool = False) -> AuthResponse:
    existing = db.query(User).filter(User.email == req.email.lower()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )
    user = User(
        email=req.email.lower(),
        password_hash=hash_password(req.password),
        full_name=req.full_name.strip(),
        is_eval_user=False,
        is_admin=is_admin,
    )
    db.add(user)
    db.flush()

    lat, lng, _ = resolve_city_coords(req.city, req.lat, req.lng)
    profile = UserProfile(
        user_id=user.id,
        address_line=req.address_line.strip(),
        city=req.city.strip(),
        lat=lat,
        lng=lng,
        diet=req.diet,
        default_budget=req.default_budget,
        spice_tolerance=req.spice_tolerance,
        memory_enabled=True,
    )
    db.add(profile)
    for allergen in _normalize_allergens(req.allergens):
        db.add(UserAllergen(user_id=user.id, allergen=allergen, severity="strict"))

    token, jti, exp = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval_user=False,
        is_admin=is_admin,
    )
    db.add(AuthToken(jti=jti, user_id=user.id, is_revoked=False, expires_at=exp))
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_register",
            resource_type="user",
            resource_id=user.id,
            outcome="success",
            details_json={"city": profile.city, "diet": profile.diet},
        )
    )
    db.commit()
    return AuthResponse(token=token, profile=build_profile_response(user, db))


def login_user(db: Session, req: LoginRequest) -> AuthResponse:
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or user.is_eval_user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token, jti, exp = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval_user=user.is_eval_user,
        is_admin=user.is_admin,
    )
    db.add(AuthToken(jti=jti, user_id=user.id, is_revoked=False, expires_at=exp))
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_login",
            resource_type="user",
            resource_id=user.id,
            outcome="success",
            details_json={},
        )
    )
    db.commit()
    return AuthResponse(token=token, profile=build_profile_response(user, db))


def logout_token(db: Session, jti: str, user_id: str) -> None:
    token_row = db.get(AuthToken, jti)
    if token_row and token_row.user_id == user_id:
        token_row.is_revoked = True
        db.add(
            AuditLog(
                actor_user_id=user_id,
                action="user_logout",
                resource_type="auth_token",
                resource_id=jti,
                outcome="success",
                details_json={},
            )
        )
        db.commit()


def rotate_token(db: Session, user: User, old_jti: str) -> AuthResponse:
    """Issue a fresh session token and revoke the previous jti to mitigate session fixation."""
    old_row = db.get(AuthToken, old_jti)
    if old_row and old_row.user_id == user.id:
        old_row.is_revoked = True

    new_token, new_jti, exp = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval_user=user.is_eval_user,
        is_admin=user.is_admin,
    )
    db.add(AuthToken(jti=new_jti, user_id=user.id, is_revoked=False, expires_at=exp))
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="token_rotated",
            resource_type="auth_token",
            resource_id=new_jti,
            outcome="success",
            details_json={"revoked_jti": old_jti},
        )
    )
    db.commit()
    return AuthResponse(token=new_token, profile=build_profile_response(user, db))


def create_eval_user_token(db: Session, req: EvalTokenRequest) -> str:
    unique_suffix = uuid.uuid4().hex[:12]
    email = f"eval_{unique_suffix}@eval.twiggy.local"
    # Eval accounts cannot log in via password; skip 250ms+ bcrypt-12 hashing on ephemeral eval tokens
    user = User(
        email=email,
        password_hash=f"!eval_token_only:{uuid.uuid4().hex}",
        full_name=f"Eval User {unique_suffix[:6]}",
        is_eval_user=True,
        is_admin=False,
    )
    db.add(user)
    db.flush()

    city = req.city.strip()
    profile = UserProfile(
        user_id=user.id,
        address_line=f"{city} Central Evaluation Zone",
        city=city,
        lat=None,
        lng=None,
        diet=req.diet,
        default_budget=req.budget,
        spice_tolerance=3,
        memory_enabled=True,
    )
    db.add(profile)
    for allergen in _normalize_allergens(req.allergens):
        db.add(UserAllergen(user_id=user.id, allergen=allergen, severity="strict"))

    token, jti, exp = create_access_token(
        user_id=user.id,
        email=email,
        is_eval_user=True,
        is_admin=False,
    )
    db.add(AuthToken(jti=jti, user_id=user.id, is_revoked=False, expires_at=exp))
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="eval_token_issued",
            resource_type="user",
            resource_id=user.id,
            outcome="success",
            details_json={"diet": req.diet, "city": city, "budget": req.budget},
        )
    )
    db.commit()
    return token


def update_user_profile(db: Session, user: User, req: ProfileUpdateRequest) -> ProfileResponse:
    profile = db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)

    if req.full_name is not None:
        user.full_name = req.full_name.strip()
    if req.address_line is not None:
        profile.address_line = req.address_line.strip()
    if req.city is not None:
        profile.city = req.city.strip()
        if req.lat is None and req.lng is None:
            lat, lng, _ = resolve_city_coords(profile.city, None, None)
            profile.lat = lat
            profile.lng = lng
    if req.lat is not None:
        profile.lat = req.lat
    if req.lng is not None:
        profile.lng = req.lng
    if req.diet is not None:
        profile.diet = req.diet
    if req.default_budget is not None:
        profile.default_budget = req.default_budget
    if req.spice_tolerance is not None:
        profile.spice_tolerance = req.spice_tolerance
    if req.memory_enabled is not None:
        profile.memory_enabled = req.memory_enabled

    if req.allergens is not None:
        db.query(UserAllergen).filter(UserAllergen.user_id == user.id).delete()
        for allergen in _normalize_allergens(req.allergens):
            db.add(UserAllergen(user_id=user.id, allergen=allergen, severity="strict"))

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="profile_updated",
            resource_type="user_profile",
            resource_id=user.id,
            outcome="success",
            details_json={"city": profile.city, "diet": profile.diet},
        )
    )
    db.commit()
    return build_profile_response(user, db)

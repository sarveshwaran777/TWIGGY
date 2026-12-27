from __future__ import annotations

from typing import Tuple

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user, get_current_user_with_claims
from app.database import get_db
from app.models.auth import User
from app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.services.auth_service import (
    build_profile_response,
    create_eval_user_token,
    login_user,
    logout_token,
    register_user,
    rotate_token,
    update_user_profile,
)


router = APIRouter(tags=["authentication"])


@router.post("/auth/register", response_model=AuthResponse, status_code=201)
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return register_user(db, req)


@router.post("/auth/login", response_model=AuthResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return login_user(db, req)


@router.post("/auth/refresh", response_model=AuthResponse)
def refresh(
    auth: Tuple[User, dict] = Depends(get_current_user_with_claims),
    db: Session = Depends(get_db),
) -> AuthResponse:
    user, claims = auth
    return rotate_token(db, user, str(claims["jti"]))


@router.post("/auth/logout")
def logout(
    auth: Tuple[User, dict] = Depends(get_current_user_with_claims),
    db: Session = Depends(get_db),
) -> dict:
    user, claims = auth
    logout_token(db, str(claims["jti"]), user.id)
    return {"status": "logged_out"}


@router.post("/eval/token", response_model=EvalTokenResponse)
def eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)) -> EvalTokenResponse:
    token = create_eval_user_token(db, req)
    return EvalTokenResponse(token=token)


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return build_profile_response(user, db)


@router.patch("/profile", response_model=ProfileResponse)
def patch_profile(
    req: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return update_user_profile(db, user, req)

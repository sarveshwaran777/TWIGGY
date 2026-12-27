from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.auth import AuthToken, User


bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    user_id: str,
    email: str,
    is_eval_user: bool = False,
    is_admin: bool = False,
    expires_minutes: Optional[int] = None,
) -> Tuple[str, str, datetime]:
    jti = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "email": email,
        "jti": jti,
        "is_eval": is_eval_user,
        "is_admin": is_admin,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid bearer token") from exc


def compute_cart_hash(
    restaurant_id: str,
    items: list[dict[str, Any]],
    total_amount: int,
    delivery_city: str,
    delivery_address: str,
) -> str:
    canonical_items = sorted(
        [
            {
                "dish_id": str(item["dish_id"]),
                "quantity": int(item["quantity"]),
                "unit_price": int(item["unit_price"]),
            }
            for item in items
        ],
        key=lambda x: x["dish_id"],
    )
    canonical = {
        "restaurant_id": restaurant_id,
        "items": canonical_items,
        "total_amount": int(total_amount),
        "delivery_city": delivery_city.strip().lower(),
        "delivery_address": delivery_address.strip().lower(),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def sign_confirmation(
    confirmation_id: str,
    user_id: str,
    cart_id: str,
    cart_hash: str,
    total_amount: int,
) -> str:
    msg = f"{confirmation_id}|{user_id}|{cart_id}|{cart_hash}|{int(total_amount)}".encode("utf-8")
    return hmac.new(settings.CONFIRMATION_HMAC_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_confirmation_signature(
    confirmation_id: str,
    user_id: str,
    cart_id: str,
    cart_hash: str,
    total_amount: int,
    signature_hmac: str,
) -> bool:
    expected = sign_confirmation(confirmation_id, user_id, cart_id, cart_hash, total_amount)
    return hmac.compare_digest(expected, signature_hmac)


def get_current_user_with_claims(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Tuple[User, dict[str, Any]]:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authentication header",
        )
    claims = decode_access_token(credentials.credentials)
    user_id = claims.get("sub")
    jti = claims.get("jti")
    if not user_id or not jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token claims")

    token_row = db.get(AuthToken, jti)
    if not token_row or token_row.is_revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user, claims


def get_current_user(
    auth: Tuple[User, dict[str, Any]] = Depends(get_current_user_with_claims),
) -> User:
    return auth[0]


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privilege required")
    return user


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if not credentials or credentials.scheme.lower() != "bearer":
        return None
    try:
        claims = decode_access_token(credentials.credentials)
        token_row = db.get(AuthToken, claims.get("jti"))
        if not token_row or token_row.is_revoked:
            return None
        return db.get(User, claims.get("sub"))
    except HTTPException:
        return None

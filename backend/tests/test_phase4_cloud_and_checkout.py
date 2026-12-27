from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import SessionLocal
from app.main import app
from app.schemas.auth import LoginRequest
from app.services.auth_service import login_user


def test_database_url_normalization_for_cloud_providers():
    s1 = Settings(DATABASE_URL="postgres://u:p@db.internal:5432/twiggy")
    assert s1.DATABASE_URL == "postgresql+psycopg://u:p@db.internal:5432/twiggy"

    s2 = Settings(DATABASE_URL="postgresql://u:p@db.internal:5432/twiggy")
    assert s2.DATABASE_URL == "postgresql+psycopg://u:p@db.internal:5432/twiggy"

    s3 = Settings(DATABASE_URL="postgresql+psycopg://u:p@db.internal:5432/twiggy")
    assert s3.DATABASE_URL == "postgresql+psycopg://u:p@db.internal:5432/twiggy"

    s4 = Settings(DATABASE_URL="sqlite:///./local.db")
    assert s4.is_sqlite is True


def test_runtime_secret_validation_fail_closed():
    unsafe = Settings(APP_ENV="staging")
    with pytest.raises(RuntimeError, match="Unsafe default or short secret"):
        unsafe.validate_runtime_secrets()

    short = Settings(
        APP_ENV="production",
        JWT_SECRET="short",
        CONFIRMATION_HMAC_SECRET="x" * 40,
        LOCAL_WEBHOOK_SECRET="y" * 40,
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        short.validate_runtime_secrets()

    valid = Settings(
        APP_ENV="production",
        JWT_SECRET="prod-jwt-secret-entropy-0123456789abcdef",
        CONFIRMATION_HMAC_SECRET="prod-hmac-secret-entropy-0123456789abcdef",
        LOCAL_WEBHOOK_SECRET="prod-webhook-secret-entropy-0123456789ab",
    )
    valid.validate_runtime_secrets()


def test_eval_user_cannot_authenticate_via_password_login():
    with TestClient(app) as client:
        eval_res = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        assert eval_res.status_code == 200
        token = eval_res.json()["token"]

        prof = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {token}"})
        assert prof.status_code == 200
        eval_email = prof.json()["email"]
        assert eval_email.endswith("@eval.twiggy.local")

        # Ephemeral eval accounts must never accept password login attempts (HTTP 422 on .local / empty password
        # and service-layer HTTP 401 defense-in-depth on user.is_eval_user)
        for attempt_pw in ["", "password123", "!eval_token_only:fake"]:
            login_res = client.post(
                "/api/v1/auth/login",
                json={"email": eval_email, "password": attempt_pw},
            )
            assert login_res.status_code in (401, 422)

        db = SessionLocal()
        try:
            with pytest.raises(HTTPException) as exc_info:
                login_user(db, LoginRequest.model_construct(email=eval_email, password="!eval_token_only:fake"))
            assert exc_info.value.status_code == 401
        finally:
            db.close()

        # Normal registered accounts continue using bcrypt rounds=12 password login
        reg_email = f"phase4_reg_{uuid.uuid4().hex[:8]}@example.com"
        pw = "StrongPass#2026"
        reg_res = client.post(
            "/api/v1/auth/register",
            json={"email": reg_email, "password": pw, "full_name": "Phase4 Check", "city": "Bengaluru", "diet": "veg"},
        )
        assert reg_res.status_code in (200, 201)
        ok_login = client.post("/api/v1/auth/login", json={"email": reg_email, "password": pw})
        assert ok_login.status_code == 200
        assert ok_login.json()["token"]

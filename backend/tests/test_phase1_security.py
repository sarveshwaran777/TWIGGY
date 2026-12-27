from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.rate_limit import rate_limiter
from app.main import app


def test_security_headers_and_correlation_id():
    with TestClient(app) as client:
        res = client.get("/api/health", headers={"X-Correlation-ID": "corr_test_12345"})
        assert res.status_code == 200
        assert res.headers["x-correlation-id"] == "corr_test_12345"
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"


def test_production_secret_guard_fails_closed():
    old_env = settings.APP_ENV
    try:
        settings.APP_ENV = "production"
        with pytest.raises(RuntimeError, match="Unsafe default"):
            settings.validate_runtime_secrets()
    finally:
        settings.APP_ENV = old_env


def test_rate_limiter_enforces_429():
    rate_limiter.reset()
    old_limit = settings.RATE_LIMIT_PER_MINUTE
    try:
        settings.RATE_LIMIT_PER_MINUTE = 3
        with TestClient(app) as client:
            for _ in range(3):
                r = client.get("/api/restaurants?limit=1")
                assert r.status_code == 200
            r4 = client.get("/api/restaurants?limit=1")
            assert r4.status_code == 429
            assert "Retry-After" in r4.headers
    finally:
        settings.RATE_LIMIT_PER_MINUTE = old_limit
        rate_limiter.reset()


def test_v1_api_parity_health_probes_and_token_rotation():
    rate_limiter.reset()
    with TestClient(app) as client:
        assert client.get("/api/health/live").status_code == 200
        assert client.get("/api/v1/health/live").status_code == 200
        assert client.get("/api/health/ready").status_code == 200
        assert client.get("/api/v1/restaurants?limit=2").status_code == 200

        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]

        ref = client.post("/api/v1/auth/refresh", headers={"Authorization": f"Bearer {tok}"})
        assert ref.status_code == 200
        new_tok = ref.json()["token"]
        assert new_tok != tok

        # Old token must be revoked after rotation
        old_check = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {tok}"})
        assert old_check.status_code == 401
        new_check = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {new_tok}"})
        assert new_check.status_code == 200

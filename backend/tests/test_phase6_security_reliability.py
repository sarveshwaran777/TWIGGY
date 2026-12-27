from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.rate_limit import rate_limiter
from app.database import SessionLocal
from app.logging_config import JsonFormatter
from app.main import app
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Order
from app.seed.importer import run_seed


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    settings.SIMULATOR_ENABLED = False
    rate_limiter.reset()
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()
    yield
    rate_limiter.reset()


def _sign_local_webhook(payload_bytes: bytes, ts: int) -> str:
    msg = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(settings.LOCAL_WEBHOOK_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def test_sqli_and_xss_payload_safety():
    with TestClient(app) as client:
        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # SQL injection payloads handled via parameterized SQLAlchemy
        r_sqli = client.get("/api/v1/restaurants?search=' OR 1=1--", headers=hdr)
        assert r_sqli.status_code == 200
        assert "sqlite" not in r_sqli.text.lower() and "syntax error" not in r_sqli.text.lower()

        d_sqli = client.get("/api/v1/dishes/' UNION SELECT * FROM users--", headers=hdr)
        assert d_sqli.status_code == 404

        rec_sqli = client.post(
            "/api/v1/intelligence/recommend",
            headers=hdr,
            json={"query": "'; DROP TABLE restaurants; --", "city": "Bengaluru", "limit": 5},
        )
        assert rec_sqli.status_code == 200

        # XSS payload returns JSON with nosniff + frame-deny headers
        xss_prof = client.patch(
            "/api/v1/profile",
            headers=hdr,
            json={"address_line": "<script>alert('xss')</script> Indiranagar"},
        )
        assert xss_prof.status_code == 200
        assert xss_prof.headers.get("content-type", "").startswith("application/json")
        assert xss_prof.headers.get("x-content-type-options") == "nosniff"
        assert xss_prof.headers.get("x-frame-options") == "DENY"


def test_bola_cross_user_isolation_extended():
    with TestClient(app) as client:
        tok_a = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
        tok_b = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        client.post("/api/v1/cart/items", headers=hdr_a, json={"dish_id": "D0453", "quantity": 1})
        prev = client.post("/api/v1/orders/preview", headers=hdr_a, json={}).json()
        order_a = client.post("/api/v1/orders", headers=hdr_a, json={"confirmation_id": prev["confirmation_id"], "approved": True}).json()["id"]
        pi_a = client.post("/api/v1/payments/intents", headers=hdr_a, json={"order_id": order_a}).json()["id"]
        sess_a = client.post("/api/v1/genie/chat", headers=hdr_a, json={"message": "Find vegetarian rice"}).json()["session_id"]

        # User B must be blocked (403) from every User A resource
        assert client.get(f"/api/v1/orders/{order_a}", headers=hdr_b).status_code == 403
        assert client.get(f"/api/v1/delivery/orders/{order_a}", headers=hdr_b).status_code == 403
        assert client.get(f"/api/v1/payments/orders/{order_a}", headers=hdr_b).status_code == 403
        assert client.post("/api/v1/payments/intents", headers=hdr_b, json={"order_id": order_a}).status_code == 403
        assert client.post(f"/api/v1/payments/{pi_a}/confirm", headers=hdr_b, json={"simulate_fail": False}).status_code == 403
        assert client.post(f"/api/v1/payments/{pi_a}/refund", headers=hdr_b, json={"reason": "hijack"}).status_code == 403
        assert client.post(f"/api/v1/recovery/{order_a}", headers=hdr_b, json={}).status_code == 403
        assert client.get(f"/api/v1/genie/sessions/{sess_a}", headers=hdr_b).status_code in {403, 404}


def test_rate_limit_spoofed_xff_and_stale_webhook_replay():
    old_limit = settings.RATE_LIMIT_PER_MINUTE
    old_enabled = settings.RATE_LIMIT_ENABLED
    settings.RATE_LIMIT_ENABLED = True
    settings.RATE_LIMIT_PER_MINUTE = 3
    rate_limiter.reset()
    try:
        with TestClient(app) as client:
            tok = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
            statuses = []
            for i in range(4):
                # Spoofing X-Forwarded-For must NOT bypass authenticated Bearer bucket
                r = client.get(
                    "/api/v1/profile",
                    headers={"Authorization": f"Bearer {tok}", "X-Forwarded-For": f"10.0.0.{i + 10}"},
                )
                statuses.append(r.status_code)
            assert statuses == [200, 200, 200, 429]

            # Stale webhook timestamp (>300s) must be rejected with 401 even with valid HMAC signature
            stale_ts = int(time.time()) - 900
            body = json.dumps({"event_id": f"evt_stale_{os.urandom(4).hex()}", "event_type": "payment.captured"}).encode("utf-8")
            stale_sig = _sign_local_webhook(body, stale_ts)
            res = client.post("/api/v1/webhooks/payments/local_sandbox", content=body, headers={"X-Twiggy-Signature": stale_sig})
            assert res.status_code == 401
    finally:
        settings.RATE_LIMIT_PER_MINUTE = old_limit
        settings.RATE_LIMIT_ENABLED = old_enabled
        rate_limiter.reset()


def test_concurrent_place_order_prevents_duplicate_creation():
    with TestClient(app) as client:
        tok = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
        conf_id = client.post("/api/v1/orders/preview", headers=hdr, json={}).json()["confirmation_id"]

    def _submit():
        with TestClient(app) as c:
            return c.post("/api/v1/orders", headers=hdr, json={"confirmation_id": conf_id, "approved": True})

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit)
        f2 = pool.submit(_submit)
        res1, res2 = f1.result(), f2.result()

    codes = sorted([res1.status_code, res2.status_code])
    assert codes[0] == 201 and codes[1] in {409, 422}

    db = SessionLocal()
    try:
        count = db.query(Order).filter(Order.confirmation_id == conf_id).count()
        assert count == 1
    finally:
        db.close()


def test_mid_checkout_restaurant_closure_and_session_rotation():
    with TestClient(app) as client:
        tok = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
        conf_id = client.post("/api/v1/orders/preview", headers=hdr, json={}).json()["confirmation_id"]

        db = SessionLocal()
        try:
            dish = db.get(Dish, "D0453")
            rest = db.get(Restaurant, dish.restaurant_id)
            orig_open = rest.is_open
            rest.is_open = False
            db.commit()
        finally:
            db.close()

        try:
            blocked = client.post("/api/v1/orders", headers=hdr, json={"confirmation_id": conf_id, "approved": True})
            assert blocked.status_code in {409, 422}
        finally:
            db = SessionLocal()
            try:
                dish = db.get(Dish, "D0453")
                rest = db.get(Restaurant, dish.restaurant_id)
                rest.is_open = orig_open
                db.commit()
            finally:
                db.close()

        # Session fixation check: rotate token & revoke prior token immediately
        rot = client.post("/api/v1/auth/refresh", headers=hdr)
        assert rot.status_code == 200
        new_tok = rot.json()["token"]
        assert client.get("/api/v1/profile", headers=hdr).status_code == 401
        assert client.get("/api/v1/profile", headers={"Authorization": f"Bearer {new_tok}"}).status_code == 200


def test_secret_redaction_and_redis_fallback_resilience():
    fmt = JsonFormatter()
    rec = logging.LogRecord(
        name="twiggy.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Authorization: Bearer sk_test_51ABC123 card_number=4111111111111111 cvv=999 whsec_secret123",
        args=(),
        exc_info=None,
    )
    formatted = fmt.format(rec)
    assert "sk_test_51ABC123" not in formatted
    assert "4111111111111111" not in formatted
    assert "999" not in formatted
    assert "whsec_secret123" not in formatted

    # Developer status and analytics never leak sensitive material
    with TestClient(app) as client:
        tok = client.post("/api/v1/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        dev = client.get("/api/v1/developer/status", headers=hdr).text
        ana = client.get("/api/v1/admin/analytics", headers=hdr).text
        for secret_key in ["password_hash", "JWT_SECRET", "CONFIRMATION_HMAC_SECRET", "sk_test_"]:
            assert secret_key not in dev
            assert secret_key not in ana

    # Redis outage fallback: broken REDIS_URL never breaks rate limiter in-memory path
    orig_redis = settings.REDIS_URL
    settings.REDIS_URL = "redis://127.0.0.1:63999/0"
    try:
        allowed, rem, _ = rate_limiter.check("redis_outage_test_key", limit=5, window_seconds=60)
        assert allowed is True and rem == 4
    finally:
        settings.REDIS_URL = orig_redis
        rate_limiter.reset()

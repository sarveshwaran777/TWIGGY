from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.seed.importer import run_seed


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    settings.SIMULATOR_ENABLED = False
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()


def _sign_local_webhook(payload_bytes: bytes, ts: int) -> str:
    msg = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(settings.LOCAL_WEBHOOK_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def test_integration_capabilities_address_validation_and_payment_webhook_lifecycle():
    with TestClient(app) as client:
        caps = client.get("/api/v1/integrations/capabilities")
        assert caps.status_code == 200
        body = caps.json()
        assert body["restaurant"]["external_pos_sync"]["available"] is False
        assert body["delivery"]["external_fleet_api"]["available"] is False
        assert body["payments"]["local_sandbox"]["supports_signed_webhooks"] is True
        assert body["payments"]["stripe_test"]["mode"] == "credentials_required_not_live"

        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 600},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # Address validation
        ok_addr = client.post(
            "/api/v1/delivery/validate-address",
            headers=hdr,
            json={"city": "Bengaluru", "address_line": "Indiranagar 100ft Rd"},
        )
        assert ok_addr.status_code == 200 and ok_addr.json()["eligible"] is True
        bad_addr = client.post(
            "/api/v1/delivery/validate-address",
            headers=hdr,
            json={"city": "Atlantis", "address_line": "Undersea 1"},
        )
        assert bad_addr.status_code == 200 and bad_addr.json()["eligible"] is False

        # Place order with Idempotency-Key
        client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
        prev = client.post("/api/v1/orders/preview", headers=hdr, json={}).json()
        assert prev["tax_amount"] > 0
        assert prev["total_amount"] == prev["subtotal"] + prev["tax_amount"] + prev["delivery_fee"] - prev["discount_amount"]

        idem_hdr = {**hdr, "Idempotency-Key": "idem_order_test_001"}
        o1 = client.post("/api/v1/orders", headers=idem_hdr, json={"confirmation_id": prev["confirmation_id"], "approved": True})
        assert o1.status_code == 201
        o1_dup = client.post("/api/v1/orders", headers=idem_hdr, json={"confirmation_id": prev["confirmation_id"], "approved": True})
        assert o1_dup.status_code == 201
        assert o1_dup.json()["id"] == o1.json()["id"]

        order_id = o1.json()["id"]

        # Delivery tracking created
        dlv = client.get(f"/api/v1/delivery/orders/{order_id}", headers=hdr)
        assert dlv.status_code == 200 and dlv.json()["status"] == "ASSIGNED"

        # Payment intent with Idempotency-Key
        pi_hdr = {**hdr, "Idempotency-Key": "idem_pay_001"}
        pi1 = client.post("/api/v1/payments/intents", headers=pi_hdr, json={"order_id": order_id})
        assert pi1.status_code == 201
        pi2 = client.post("/api/v1/payments/intents", headers=pi_hdr, json={"order_id": order_id})
        assert pi2.json()["id"] == pi1.json()["id"]
        intent_id = pi1.json()["provider_intent_id"]

        # Forged webhook rejected with 401
        evt_id = f"evt_{os.urandom(6).hex()}"
        wh_body = json.dumps({"event_id": evt_id, "event_type": "payment.captured", "provider_intent_id": intent_id}).encode("utf-8")
        forged = client.post("/api/v1/webhooks/payments/local_sandbox", content=wh_body, headers={"X-Twiggy-Signature": "t=123,v1=deadbeef"})
        assert forged.status_code == 401

        # Valid signed webhook captures payment + duplicate webhook ignored
        sig = _sign_local_webhook(wh_body, int(time.time()))
        ok_wh = client.post("/api/v1/webhooks/payments/local_sandbox", content=wh_body, headers={"X-Twiggy-Signature": sig})
        assert ok_wh.status_code == 200 and ok_wh.json()["reconciled"] is True
        dup_wh = client.post("/api/v1/webhooks/payments/local_sandbox", content=wh_body, headers={"X-Twiggy-Signature": sig})
        assert dup_wh.status_code == 200 and dup_wh.json()["status"] == "duplicate_ignored"

        # Cancelling paid order automatically refunds payment
        can = client.post(f"/api/v1/orders/{order_id}/cancel", headers=hdr, json={"reason": "Customer requested"})
        assert can.status_code == 200
        pay_status = client.get(f"/api/v1/payments/orders/{order_id}", headers=hdr).json()
        assert pay_status["payments"][0]["status"] == "REFUNDED"
        assert len(pay_status["refunds"]) == 1

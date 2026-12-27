from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

from fastapi.testclient import TestClient

from app.agents.llm_client import llm_client
from app.config import settings
from app.integrations.payment_provider import RazorpayTestPaymentAdapter, StripeTestPaymentAdapter
from app.main import app


def test_provider_health_and_unconfigured_fail_closed_behavior():
    with TestClient(app) as client:
        ph = client.get("/api/v1/providers/health")
        assert ph.status_code == 200
        body = ph.json()
        assert body["llm"]["deterministic_local"]["mode"] == "active"
        assert body["llm"]["openai"]["mode"] == "credentials_required_not_live"
        assert body["llm"]["gemini"]["mode"] == "credentials_required_not_live"
        assert body["restaurant"]["external_pos_sync"]["available"] is False
        assert body["delivery"]["external_fleet_api"]["available"] is False
        assert body["payments"]["local_sandbox"]["mode"] == "sandbox_test_active"
        assert body["payments"]["stripe_test"]["mode"] == "credentials_required_not_live"
        assert body["payments"]["razorpay_test"]["mode"] == "credentials_required_not_live"

        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # Unconfigured external payment adapters MUST fail gracefully with 503 (never fake success)
        client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
        conf_id = client.post("/api/v1/orders/preview", headers=hdr, json={}).json()["confirmation_id"]
        order_id = client.post(
            "/api/v1/orders", headers=hdr, json={"confirmation_id": conf_id, "approved": True}
        ).json()["id"]

        stripe_res = client.post(
            "/api/v1/payments/intents",
            headers=hdr,
            json={"order_id": order_id, "provider": "stripe_test"},
        )
        assert stripe_res.status_code == 503

        rzp_res = client.post(
            "/api/v1/payments/intents",
            headers=hdr,
            json={"order_id": order_id, "provider": "razorpay_test"},
        )
        assert rzp_res.status_code == 503


def test_stripe_and_razorpay_webhook_signatures_and_llm_fallback():
    old_stripe_wh = settings.STRIPE_WEBHOOK_SECRET
    old_rzp_wh = settings.RAZORPAY_WEBHOOK_SECRET
    old_openai = settings.OPENAI_API_KEY
    try:
        settings.STRIPE_WEBHOOK_SECRET = "whsec_unit_test_stripe_secret"
        settings.RAZORPAY_WEBHOOK_SECRET = "rzp_unit_test_secret"
        payload = json.dumps({"event_id": f"evt_{os.urandom(4).hex()}", "event_type": "payment_intent.succeeded"}).encode("utf-8")

        ts = int(time.time())
        stripe_sig = hmac.new(
            settings.STRIPE_WEBHOOK_SECRET.encode("utf-8"),
            f"{ts}.".encode("utf-8") + payload,
            hashlib.sha256,
        ).hexdigest()
        s_adapter = StripeTestPaymentAdapter()
        assert s_adapter.verify_webhook_signature(payload, f"t={ts},v1={stripe_sig}") is True
        assert s_adapter.verify_webhook_signature(payload, f"t={ts},v1=deadbeef") is False

        rzp_sig = hmac.new(
            settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()
        r_adapter = RazorpayTestPaymentAdapter()
        assert r_adapter.verify_webhook_signature(payload, rzp_sig) is True
        assert r_adapter.verify_webhook_signature(payload, "invalid") is False

        # Missing OpenAI key falls back cleanly without external HTTP calls
        settings.OPENAI_API_KEY = ""
        res = llm_client.generate_text("system", "user", fallback_text="safe fallback")
        assert res["provider"] == "deterministic_local"
        assert res["text"] == "safe fallback"
    finally:
        settings.STRIPE_WEBHOOK_SECRET = old_stripe_wh
        settings.RAZORPAY_WEBHOOK_SECRET = old_rzp_wh
        settings.OPENAI_API_KEY = old_openai

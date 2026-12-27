from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.schemas.auth import RegisterRequest
from app.seed.importer import run_seed
from app.services.auth_service import register_user


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    settings.SIMULATOR_ENABLED = False
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()


def test_phase3_hardened_modules():
    with TestClient(app) as client:
        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # 1. Substitution includes prep_minutes & prep_delta
        sub = client.post(
            "/api/v1/substitutions/search",
            headers=hdr,
            json={"original_dish_id": "D0001", "request_reason": "less spicy"},
        )
        assert sub.status_code == 200
        assert "prep_minutes" in sub.json()["original_dish"]
        assert "prep_delta" in sub.json()["candidates"][0]

        # 2. Optimizer includes transparent GST tax_amount
        opt = client.post("/api/v1/optimizer/solve", headers=hdr, json={"budget": 350})
        assert opt.status_code == 200
        sol = opt.json()["solutions"][0]
        assert sol["net_total"] == sol["subtotal"] + sol["tax_amount"] + sol["delivery_fee"] - sol["discount_amount"]

        # 3. Sensitive preference attribute rejected with 422
        sens = client.patch(
            "/api/v1/preferences",
            headers=hdr,
            json={"upsert_item": {"preference_type": "profile", "preference_key": "religion", "confidence": 0.9}},
        )
        assert sens.status_code == 422

        # 4. Trust feedback, review queue, and admin RBAC
        fb = client.post(
            "/api/v1/trust/feedback",
            headers=hdr,
            json={"restaurant_id": "R007", "rating": 2, "comment": "Menu price mismatch", "price_accuracy_ok": False},
        )
        assert fb.status_code == 201
        tr = client.post("/api/v1/trust/evaluate", headers=hdr, json={"restaurant_id": "R007", "persist": True})
        assert tr.status_code == 200
        reviews = client.get("/api/v1/trust/reviews?status_filter=OPEN", headers=hdr).json()
        r007_case = next(c for c in reviews if c["restaurant_id"] == "R007")

        # Non-admin cannot resolve review
        non_admin_resolve = client.post(
            f"/api/v1/trust/reviews/{r007_case['id']}/resolve",
            headers=hdr,
            json={"status": "RESTRICTED", "resolution_notes": "Flagged"},
        )
        assert non_admin_resolve.status_code == 403

        # Admin can resolve review
        db = SessionLocal()
        try:
            admin_auth = register_user(
                db,
                RegisterRequest(
                    email=f"admin_{os.urandom(4).hex()}@example.com",
                    password="AdminPassword123!",
                    full_name="Trust Reviewer",
                    city="Bengaluru",
                ),
                is_admin=True,
            )
            admin_hdr = {"Authorization": f"Bearer {admin_auth.token}"}
        finally:
            db.close()

        ok_resolve = client.post(
            f"/api/v1/trust/reviews/{r007_case['id']}/resolve",
            headers=admin_hdr,
            json={"status": "RESTRICTED", "resolution_notes": "Confirmed prompt injection & price mismatch"},
        )
        assert ok_resolve.status_code == 200 and ok_resolve.json()["status"] == "RESTRICTED"

        # 5. Recovery includes failure_classification
        client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
        prev = client.post("/api/v1/orders/preview", headers=hdr, json={}).json()
        order = client.post("/api/v1/orders", headers=hdr, json={"confirmation_id": prev["confirmation_id"], "approved": True}).json()
        rec = client.post(
            f"/api/v1/recovery/{order['id']}",
            headers=hdr,
            json={"failure_cause": "Merchant stockout on fried rice"},
        ).json()
        assert rec["failure_classification"] == "MERCHANT_STOCKOUT"
        assert rec["auto_placed"] is False

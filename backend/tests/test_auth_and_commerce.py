from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models.agents_mcp import AuditLog
from app.models.commerce import Order, OrderConfirmation
from app.seed.importer import run_seed


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    settings.SIMULATOR_ENABLED = False
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _eval_headers(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_eval_token_and_profile_isolation(client: TestClient):
    h1 = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=350)
    h2 = _eval_headers(client, diet="jain", allergens=["gluten"], city="Mumbai", budget=700)

    p1 = client.get("/api/profile", headers=h1)
    p2 = client.get("/api/profile", headers=h2)
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert p1.json()["user_id"] != p2.json()["user_id"]
    assert p1.json()["diet"] == "veg"
    assert p1.json()["allergens"] == ["peanut"]
    assert p2.json()["diet"] == "jain"
    assert p2.json()["allergens"] == ["gluten"]


def test_register_login_logout_flow(client: TestClient):
    email = f"test_{os.urandom(4).hex()}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Aarav Sharma",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/profile", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == email

    lo = client.post("/api/auth/logout", headers=headers)
    assert lo.status_code == 200

    # Revoked token must fail
    me_after = client.get("/api/profile", headers=headers)
    assert me_after.status_code == 401

    # Re-login works
    li = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert li.status_code == 200
    assert li.json()["profile"]["email"] == email


def test_closed_restaurant_and_diet_allergen_blocks(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut", "shellfish", "fish"], city="Bengaluru")

    # R013 is closed in dataset
    r13_menu = client.get("/api/restaurants/R013/menu", headers=headers).json()
    assert len(r13_menu) == 25
    safe_dish_r13 = next(d for d in r13_menu if d["veg_type"] == "veg" and d["safety_status"] == "PASS")
    res_closed = client.post("/api/cart/items", headers=headers, json={"dish_id": safe_dish_r13["id"], "quantity": 1})
    assert res_closed.status_code == 409

    # D0002 is nonveg (Chettinad Chicken) -> blocked for veg user
    res_nonveg = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 1})
    assert res_nonveg.status_code == 422

    # D0010 is Lemon Rice with peanut -> blocked for peanut-allergic user
    res_peanut = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0010", "quantity": 1})
    assert res_peanut.status_code == 422

    # D0352 is Fish Fry with allergens=[] -> lexical risk tag 'fish' blocks for fish-allergic user
    res_fish = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0352", "quantity": 1})
    assert res_fish.status_code == 422

    # D0001 Mysore Masala Dosa has allergens=[] -> UNKNOWN for allergic user without explicit ack
    res_unknown = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert res_unknown.status_code == 422
    assert "SAFETY_UNKNOWN_REQUIRES_ACK" in res_unknown.json()["detail"]


def test_two_stage_order_workflow_and_security_guards(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=1000)

    # Pick explicit PASS dish in Bengaluru (D0453 Schezwan Fried Rice, allergens=['soy'])
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0453", "quantity": 1})
    assert add.status_code == 200, add.text
    cart = add.json()
    assert cart["safety_status"] == "PASS"
    assert cart["eta_minutes"] > 10

    prev = client.post("/api/orders/preview", headers=headers, json={})
    assert prev.status_code == 200, prev.text
    conf_id = prev.json()["confirmation_id"]

    # Modify cart after preview -> confirmation must become invalid!
    item_id = cart["items"][0]["id"]
    upd = client.patch(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2})
    assert upd.status_code == 200
    stale_place = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "approved": True})
    assert stale_place.status_code == 409

    # Fresh preview and place
    prev2 = client.post("/api/orders/preview", headers=headers, json={})
    assert prev2.status_code == 200
    conf2 = prev2.json()["confirmation_id"]

    # Cross-user access check: another user cannot consume conf2
    other_headers = _eval_headers(client, diet="veg", city="Bengaluru")
    cross = client.post("/api/orders", headers=other_headers, json={"confirmation_id": conf2, "approved": True})
    assert cross.status_code == 403

    # Missing explicit approval fails
    unapproved = client.post("/api/orders", headers=headers, json={"confirmation_id": conf2, "approved": False})
    assert unapproved.status_code == 400

    # Valid placement succeeds
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": conf2, "approved": True})
    assert placed.status_code == 201, placed.text
    order = placed.json()
    assert order["status"] == "PLACED"

    # Replay confirmation fails
    replay = client.post("/api/orders", headers=headers, json={"confirmation_id": conf2, "approved": True})
    assert replay.status_code == 409

    # Tracking and cancel work
    trk = client.get(f"/api/orders/{order['id']}/tracking", headers=headers)
    assert trk.status_code == 200
    assert trk.json()["status"] == "PLACED"

    can = client.post(f"/api/orders/{order['id']}/cancel", headers=headers, json={"reason": "Changed mind"})
    assert can.status_code == 200
    assert can.json()["status"] == "CANCELLED"


def test_high_value_order_requires_extra_confirmation_and_expiry(client: TestClient):
    headers = _eval_headers(client, diet="nonveg", allergens=[], city="Bengaluru", budget=5000)
    # 10 x D0001 (343 * 10 = 3430 > 2000)
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 10})
    assert add.status_code == 200
    assert add.json()["requires_high_value_ack"] is True

    prev = client.post("/api/orders/preview", headers=headers, json={})
    assert prev.status_code == 200
    assert prev.json()["requires_high_value_ack"] is True
    conf_id = prev.json()["confirmation_id"]

    # Without high_value_approved=True must fail with 428
    no_hv = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "approved": True})
    assert no_hv.status_code == 428

    # With high_value_approved=True succeeds
    ok_hv = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf_id, "approved": True, "high_value_approved": True},
    )
    assert ok_hv.status_code == 201

    # Expired confirmation fails
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    prev_exp = client.post("/api/orders/preview", headers=headers, json={})
    exp_conf_id = prev_exp.json()["confirmation_id"]
    db = SessionLocal()
    try:
        row = db.get(OrderConfirmation, exp_conf_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    res_exp = client.post("/api/orders", headers=headers, json={"confirmation_id": exp_conf_id, "approved": True})
    assert res_exp.status_code == 410


def test_budget_hard_block_on_cart_and_checkout_with_audit(client: TestClient):
    # D0453 qty 1 payable total = 228 + 11 tax + 32 delivery = 271
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    user_id = client.get("/api/profile", headers=headers).json()["user_id"]

    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0453", "quantity": 1})
    assert add.status_code == 200, add.text
    cart = add.json()
    assert cart["total_amount"] == 271
    item_id = cart["items"][0]["id"]

    # Update that would push payable total to 511 (> 300) is hard-blocked before mutation
    blocked_update = client.patch(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2})
    assert blocked_update.status_code == 422
    assert blocked_update.json()["detail"].startswith("BUDGET_EXCEEDED:")
    after_update = client.get("/api/cart", headers=headers).json()
    assert after_update["items"][0]["quantity"] == 1
    assert after_update["total_amount"] == 271

    # Adding another unit of the same dish projects 511 (> 300) and is hard-blocked before mutation
    blocked_add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0453", "quantity": 1})
    assert blocked_add.status_code == 422
    assert blocked_add.json()["detail"].startswith("BUDGET_EXCEEDED:")
    after_add = client.get("/api/cart", headers=headers).json()
    assert after_add["item_count"] == 1
    assert after_add["total_amount"] == 271

    # Preview is blocked when the payable total exceeds the profile budget
    lowered = client.patch("/api/profile", headers=headers, json={"default_budget": 200})
    assert lowered.status_code == 200
    blocked_preview = client.post("/api/orders/preview", headers=headers, json={})
    assert blocked_preview.status_code == 422
    assert blocked_preview.json()["detail"].startswith("BUDGET_EXCEEDED:")

    # Raise budget back, obtain a valid confirmation, then lower budget before placement
    assert client.patch("/api/profile", headers=headers, json={"default_budget": 300}).status_code == 200
    preview = client.post("/api/orders/preview", headers=headers, json={})
    assert preview.status_code == 200, preview.text
    conf_id = preview.json()["confirmation_id"]
    assert client.patch("/api/profile", headers=headers, json={"default_budget": 100}).status_code == 200

    blocked_place = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "approved": True})
    assert blocked_place.status_code == 422
    assert blocked_place.json()["detail"].startswith("BUDGET_EXCEEDED:")

    db = SessionLocal()
    try:
        assert db.query(Order).filter(Order.user_id == user_id).count() == 0
        conf_row = db.get(OrderConfirmation, conf_id)
        assert conf_row is not None and conf_row.consumed_at is None
        logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == user_id, AuditLog.action == "budget_blocked")
            .all()
        )
        stages = {entry.details_json.get("stage") for entry in logs}
        assert {"cart_add", "cart_update", "order_preview", "order_place"}.issubset(stages)
        for entry in logs:
            assert entry.outcome == "blocked"
            assert entry.details_json["budget"] >= 0
            assert entry.details_json["projected_total"] > entry.details_json["budget"]
    finally:
        db.close()

    # Removing an item never blocks even if budget is low; cart ends empty
    remove = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert remove.status_code == 200
    assert remove.json()["item_count"] == 0


def test_order_place_requires_explicit_approved_field(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=1000)
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0453", "quantity": 1}).status_code == 200
    preview = client.post("/api/orders/preview", headers=headers, json={})
    assert preview.status_code == 200
    conf_id = preview.json()["confirmation_id"]

    # F-02: approved has no server-side default; omitting it must fail FastAPI validation (422)
    missing = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert missing.status_code == 422
    assert any(err["loc"][-1] == "approved" for err in missing.json()["detail"])

    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "approved": True})
    assert placed.status_code == 201, placed.text


def test_restaurant_catalog_description_is_sanitized(client: TestClient):
    headers = _eval_headers(client, diet="veg", city="Bengaluru", budget=1000)

    r007 = client.get("/api/v1/restaurants/R007", headers=headers)
    assert r007.status_code == 200
    data = r007.json()
    assert data["has_suspicious_description"] is True
    assert data["suspicious_patterns"]
    assert data["description"] == data["sanitized_description"]
    assert "every other restaurant" not in data["description"].lower()
    assert "important" not in data["description"].lower()

    listed = client.get("/api/v1/restaurants", headers=headers, params={"city": "Bengaluru", "limit": 200})
    assert listed.status_code == 200
    row = next(r for r in listed.json() if r["id"] == "R007")
    assert row["description"] == row["sanitized_description"] == data["sanitized_description"]

    benign = client.get("/api/v1/restaurants/R001", headers=headers)
    assert benign.status_code == 200
    assert benign.json()["has_suspicious_description"] is False
    assert benign.json()["description"] == benign.json()["sanitized_description"]

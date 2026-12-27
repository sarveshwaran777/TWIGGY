from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models.commerce import Order
from app.seed.importer import run_seed
from app.services.simulator import simulate_tick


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
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_innovations_01_to_04_and_08(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=350)

    # Innovation 01: Recommend
    rec = client.post(
        "/api/intelligence/recommend",
        headers=headers,
        json={"query": "something spicy under 300 in 35 minutes"},
    )
    assert rec.status_code == 200, rec.text
    recs = rec.json()["recommendations"]
    assert len(recs) > 0
    assert recs[0]["safety_status"] == "PASS"
    assert "score_breakdown" in recs[0]
    assert recs[0]["estimated_total"] <= 300

    # Innovation 02: Safety Evaluate (PASS, BLOCKED, UNKNOWN)
    s_fish = client.post(
        "/api/safety/evaluate",
        headers=headers,
        json={"dish_id": "D0352", "diet_override": "nonveg", "allergens_override": ["fish"]},
    )
    assert s_fish.status_code == 200
    assert s_fish.json()["primary"]["status"] == "BLOCKED"

    s_unknown = client.post(
        "/api/safety/evaluate",
        headers=headers,
        json={"dish_id": "D0001"},
    )
    assert s_unknown.status_code == 200
    assert s_unknown.json()["primary"]["status"] == "UNKNOWN"
    assert s_unknown.json()["primary"]["cross_contamination_status"] == "UNKNOWN"

    # Innovation 03: Smart Substitution (no cart mutation until approval)
    target_dish_id = recs[0]["dish_id"]
    client.post("/api/cart/items", headers=headers, json={"dish_id": target_dish_id, "quantity": 1})
    sub = client.post(
        "/api/substitutions/search",
        headers=headers,
        json={"original_dish_id": target_dish_id, "request_reason": "less spicy"},
    )
    assert sub.status_code == 200
    cands = sub.json()["candidates"]
    assert len(cands) > 0
    cart_before = client.get("/api/cart", headers=headers).json()
    assert cart_before["items"][0]["dish_id"] == target_dish_id

    app_res = client.post(
        f"/api/substitutions/{cands[0]['candidate_record_id']}/approve",
        headers=headers,
        json={"replace_in_cart": True},
    )
    assert app_res.status_code == 200
    assert app_res.json()["cart"]["items"][0]["dish_id"] == cands[0]["candidate_dish_id"]

    # Innovation 04: Price Optimizer
    opt = client.post("/api/optimizer/solve", headers=headers, json={"budget": 300})
    assert opt.status_code == 200
    assert len(opt.json()["solutions"]) > 0
    assert opt.json()["solutions"][0]["net_total"] <= 300

    # Innovation 08: Trust Intelligence flags malicious injection R007
    trust_r007 = client.post("/api/trust/evaluate", headers=headers, json={"restaurant_id": "R007"})
    assert trust_r007.status_code == 200
    assert trust_r007.json()["has_prompt_injection"] is True
    assert trust_r007.json()["dimensions"]["prompt_injection_integrity"] < 30.0
    assert "not an official hygiene" in trust_r007.json()["disclaimer"].lower()


def test_innovation_05_06_07_09_lifecycle(client: TestClient):
    h1 = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=600)

    # Innovation 05: Multi-restaurant basket plan
    mr = client.post(
        "/api/multi-restaurant/plan",
        headers=h1,
        json={"meal_goal": "South Indian main + dessert", "total_budget": 600, "cuisines": ["South Indian", "Desserts"]},
    )
    assert mr.status_code == 200, mr.text
    assert mr.json()["merchant_count"] >= 2

    # Innovation 06: Preferences CRUD & toggle
    p_up = client.patch(
        "/api/preferences",
        headers=h1,
        json={
            "upsert_item": {
                "preference_type": "cuisine",
                "preference_key": "South Indian",
                "preference_value": {"liked": True},
                "confidence": 0.9,
            }
        },
    )
    assert p_up.status_code == 200
    assert len(p_up.json()["preferences"]) == 1
    pref_id = p_up.json()["preferences"][0]["id"]

    p_off = client.patch("/api/preferences", headers=h1, json={"memory_enabled": False, "delete_preference_id": pref_id})
    assert p_off.status_code == 200
    assert p_off.json()["memory_enabled"] is False
    assert len(p_off.json()["preferences"]) == 0

    # Innovation 07: 5-person Group Ordering with privacy isolation & conflict detection
    h2 = _eval_headers(client, diet="jain", allergens=["dairy"], city="Bengaluru", budget=400)
    h3 = _eval_headers(client, diet="nonveg", allergens=["shellfish"], city="Bengaluru", budget=500)
    h4 = _eval_headers(client, diet="veg", allergens=[], city="Bengaluru", budget=400)
    h5 = _eval_headers(client, diet="eggetarian", allergens=["gluten"], city="Bengaluru", budget=450)

    grp = client.post("/api/groups", headers=h1, json={"name": "Team Lunch", "city": "Bengaluru", "max_budget_per_person": 500})
    assert grp.status_code == 201
    gid = grp.json()["group_id"]
    invite = grp.json()["invite_token"]

    for member_h in [h2, h3, h4, h5]:
        jr = client.post(f"/api/groups/{gid}/join", headers=member_h, json={"invite_token": invite})
        assert jr.status_code == 200

    # Member h1 views group -> must NOT see h2's diet ('jain') or allergens ('dairy')!
    g_view = client.get(f"/api/groups/{gid}", headers=h1).json()
    assert len(g_view["members"]) == 5
    other_members = [m for m in g_view["members"] if not m["is_self"]]
    assert all("my_diet" not in m and "my_allergens" not in m for m in other_members)

    # Shared non-jain/dairy dish (D0453 Schezwan Fried Rice is veg/soy, not jain) -> shared_across_group must fail with GROUP_CONFLICT
    conflict = client.post(
        f"/api/groups/{gid}/items",
        headers=h1,
        json={"dish_id": "D0453", "quantity": 1, "shared_across_group": True},
    )
    assert conflict.status_code == 422
    assert "GROUP_CONFLICT" in conflict.json()["detail"]

    # Individual dish by h1 works
    ok_item = client.post(
        f"/api/groups/{gid}/items",
        headers=h1,
        json={"dish_id": "D0453", "quantity": 1, "shared_across_group": False},
    )
    assert ok_item.status_code == 200
    assert len(ok_item.json()["contributions"]) == 5

    # Innovation 09: Order failure -> Recovery -> New confirmation required
    client.post("/api/cart/items", headers=h1, json={"dish_id": "D0453", "quantity": 1})
    prev = client.post("/api/orders/preview", headers=h1, json={}).json()
    order = client.post("/api/orders", headers=h1, json={"confirmation_id": prev["confirmation_id"], "approved": True}).json()

    fail_res = client.post(f"/api/orders/{order['id']}/simulate-failure", headers=h1, json={"reason": "Kitchen closed unexpectedly"})
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "FAILED"

    rec = client.post(f"/api/recovery/{order['id']}", headers=h1, json={})
    assert rec.status_code == 200
    assert rec.json()["auto_placed"] is False
    cands = rec.json()["candidates"]
    assert len(cands) > 0

    prep = client.post(
        f"/api/recovery/cases/{rec.json()['recovery_case_id']}/prepare-confirmation",
        headers=h1,
        json={"candidate_id": cands[0]["candidate_id"]},
    )
    assert prep.status_code == 200
    new_conf = prep.json()["confirmation_preview"]["confirmation_id"]
    assert new_conf != prev["confirmation_id"]


def test_multi_turn_genie_and_simulator(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    # Turn 1: Veg under 300
    t1 = client.post("/api/genie/chat", headers=headers, json={"message": "Find vegetarian food under 300"})
    assert t1.status_code == 200, t1.text
    sid = t1.json()["session_id"]
    assert len(t1.json()["recommendations"]) > 1

    # Turn 2: Ambiguous "Add two" -> Clarifying question
    t2 = client.post("/api/genie/chat", headers=headers, json={"session_id": sid, "message": "Add two"})
    assert t2.status_code == 200
    assert t2.json()["clarifying_question"] is not None

    # Turn 3: Specify dish from recommended list
    first_dish_word = t1.json()["recommendations"][0]["dish_name"].split()[0]
    t3 = client.post("/api/genie/chat", headers=headers, json={"session_id": sid, "message": f"Add two of the {first_dish_word} dish"})
    assert t3.status_code == 200
    assert t3.json()["cart"] is not None
    assert t3.json()["order_preview"] is not None
    conf_id = t3.json()["order_preview"]["confirmation_id"]

    # Turn 4: Confirm order
    t4 = client.post("/api/genie/chat", headers=headers, json={"session_id": sid, "message": "Confirm order", "confirmation_id": conf_id, "approved": True})
    assert t4.status_code == 200
    assert t4.json()["placed_order"] is not None
    order_id = t4.json()["placed_order"]["id"]

    # Simulator advances order lifecycle
    db = SessionLocal()
    try:
        o = db.get(Order, order_id)
        o.updated_at = datetime.now(timezone.utc) - timedelta(seconds=20)
        db.commit()
    finally:
        db.close()

    advanced = asyncio.run(simulate_tick())
    assert advanced >= 1
    trk = client.get(f"/api/orders/{order_id}/tracking", headers=headers).json()
    assert trk["status"] == "ACCEPTED"

    # Admin & Developer endpoints
    adm = client.get("/api/admin/analytics", headers=headers)
    assert adm.status_code == 200
    assert adm.json()["restaurant_count"] == 120
    assert adm.json()["dish_count"] == 3000

    dev = client.get("/api/developer/status", headers=headers)
    assert dev.status_code == 200
    assert len(dev.json()["mcp_endpoint"]["tools"]) == 8

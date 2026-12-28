from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models.agent import AgentActionProposal
from app.models.catalog import Dish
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
def client(monkeypatch):
    from app.agent.orchestrator import twiggy_agent
    from app.agent.providers.fallback import LocalToolPlannerProvider

    monkeypatch.setattr(twiggy_agent, "_custom_primary", LocalToolPlannerProvider())
    with TestClient(app) as c:
        yield c


def _eval_headers(client: TestClient, diet="veg", allergens=None) -> dict[str, str]:
    tok = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": "Bengaluru", "budget": 5000},
    ).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_human_approval_proposal_confirm_cancel_replay_and_drift(client: TestClient):
    headers = _eval_headers(client, diet="nonveg")

    # Find a safe dish in an open restaurant in Bengaluru
    recs = client.post("/api/v1/intelligence/recommend", headers=headers, json={"query": "veg paneer under 500"}).json()["recommendations"]
    assert recs
    dish_id = recs[0]["dish_id"]

    # Step 1: Agent creates proposal, MUST NOT mutate cart yet
    chat_res = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Add 2 {dish_id} to my cart"},
    )
    assert chat_res.status_code == 200
    data = chat_res.json()
    assert len(data["pending_actions"]) == 1
    prop_id = data["pending_actions"][0]["proposal_id"]

    cart_before = client.get("/api/v1/cart", headers=headers).json()
    assert cart_before["item_count"] == 0

    # Step 2: Explicit confirmation executes atomically
    conf = client.post(f"/api/v1/agent/actions/{prop_id}/confirm", headers=headers)
    assert conf.status_code == 200
    assert conf.json()["status"] == "EXECUTED"
    assert conf.json()["cart"]["item_count"] >= 2

    # Step 3: Replay attack rejected
    replay = client.post(f"/api/v1/agent/actions/{prop_id}/confirm", headers=headers)
    assert replay.status_code == 409

    # Step 4: Cancel flow leaves cart unchanged
    chat2 = client.post("/api/v1/agent/chat", headers=headers, json={"message": f"Add 1 {dish_id} to cart"}).json()
    prop2_id = chat2["pending_actions"][0]["proposal_id"]
    cancel = client.post(f"/api/v1/agent/actions/{prop2_id}/cancel", headers=headers)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    # Step 5: Expired proposal rejected
    chat3 = client.post("/api/v1/agent/chat", headers=headers, json={"message": f"Add 1 {dish_id} to cart"}).json()
    prop3_id = chat3["pending_actions"][0]["proposal_id"]
    db = SessionLocal()
    try:
        row = db.get(AgentActionProposal, prop3_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()
    finally:
        db.close()

    exp_res = client.post(f"/api/v1/agent/actions/{prop3_id}/confirm", headers=headers)
    assert exp_res.status_code == 400

    # Step 6: Price drift invalidates proposal safely
    chat4 = client.post("/api/v1/agent/chat", headers=headers, json={"message": f"Add 1 {dish_id} to cart"}).json()
    prop4_id = chat4["pending_actions"][0]["proposal_id"]
    db = SessionLocal()
    old_price = 0
    try:
        d = db.get(Dish, dish_id)
        old_price = d.price
        d.price = old_price + 40
        db.commit()
    finally:
        db.close()

    try:
        drift = client.post(f"/api/v1/agent/actions/{prop4_id}/confirm", headers=headers)
        assert drift.status_code == 409
    finally:
        db = SessionLocal()
        try:
            d = db.get(Dish, dish_id)
            d.price = old_price
            db.commit()
        finally:
            db.close()

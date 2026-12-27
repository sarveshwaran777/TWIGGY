from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agent.registry import ToolValidationError, tool_registry
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models.auth import User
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


@pytest.mark.asyncio
async def test_allowlisted_tools_and_argument_validation(client: TestClient):
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    me = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {tok}"}).json()

    db = SessionLocal()
    try:
        user = db.get(User, me["user_id"])
        assert user is not None

        # Schema export exposes exact 10 safe tools, never direct place_order / payment
        names = {s["function"]["name"] for s in tool_registry.schemas()}
        assert names == {
            "search_restaurants",
            "search_dishes",
            "get_menu",
            "check_availability",
            "get_cart",
            "recommend_food",
            "request_cart_update",
            "prepare_checkout",
            "track_order",
            "get_group_order",
        }
        assert "place_order" not in names
        assert "execute_sql" not in names

        with pytest.raises(ToolValidationError):
            tool_registry.validate("place_order", {})

        with pytest.raises(ToolValidationError):
            tool_registry.validate("request_cart_update", {"dish_id": "D0001; DROP TABLE", "quantity": -2})

        r_search = await tool_registry.execute("search_restaurants", {"city": "Bengaluru", "limit": 4}, db, user)
        assert r_search["count"] > 0

        r_menu = await tool_registry.execute("get_menu", {"restaurant_id": "R001"}, db, user)
        assert "dishes" in r_menu

        r_rec = await tool_registry.execute("recommend_food", {"query": "veg paneer under 400"}, db, user)
        assert len(r_rec["recommendations"]) > 0
        safe_dish_id = r_rec["recommendations"][0]["dish_id"]

        r_avail = await tool_registry.execute("check_availability", {"dish_id": safe_dish_id}, db, user)
        assert r_avail["available"] is True
        assert r_avail["safety_status"] == "PASS"

        r_cart = await tool_registry.execute("get_cart", {}, db, user)
        assert r_cart["status"] == "ok"
    finally:
        db.close()

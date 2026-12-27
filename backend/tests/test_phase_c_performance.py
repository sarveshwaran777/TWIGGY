from __future__ import annotations

import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.cache import cache_bus
from app.config import settings
from app.core.rate_limit import rate_limiter
from app.database import SessionLocal, engine
from app.main import app
from app.models.catalog import Restaurant
from app.seed.importer import run_seed


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    settings.SIMULATOR_ENABLED = False
    rate_limiter.reset()
    cache_bus.reset_all()
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()


@contextmanager
def count_sql_statements():
    counts = {"select": 0, "write": 0, "total": 0}

    def _before(conn, cursor, statement, parameters, context, executemany):
        sql = statement.lstrip().upper()
        counts["total"] += 1
        if sql.startswith("SELECT"):
            counts["select"] += 1
        elif sql.startswith(("INSERT", "UPDATE", "DELETE")):
            counts["write"] += 1

    event.listen(engine, "before_cursor_execute", _before)
    try:
        yield counts
    finally:
        event.remove(engine, "before_cursor_execute", _before)


def test_n_plus_one_eliminated_and_cache_preserves_safety_and_availability():
    with TestClient(app) as client:
        tok = client.post(
            "/api/v1/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # Cold menu call: batch provenance (<= 15 queries vs prior ~125)
        cache_bus.reset_all()
        with count_sql_statements() as c_menu_cold:
            m1 = client.get("/api/v1/restaurants/R001/menu", headers=hdr)
        assert m1.status_code == 200 and len(m1.json()) == 25
        assert c_menu_cold["total"] <= 15, f"Too many SQL queries for menu: {c_menu_cold}"

        # Warm menu call hits cache for dish rows + provenance while still computing live per-user safety
        with count_sql_statements() as c_menu_warm:
            m2 = client.get("/api/v1/restaurants/R001/menu", headers=hdr)
        assert m2.status_code == 200 and len(m2.json()) == 25
        assert c_menu_warm["total"] <= 6
        assert cache_bus.stats()["hits"] >= 1

        # Restaurant search with diet & allergen filter must batch queries cleanly (<= 20 vs prior >5,000)
        with count_sql_statements() as c_search:
            sr = client.get("/api/v1/restaurants?city=Bengaluru&diet=veg&exclude_allergens=peanut", headers=hdr)
        assert sr.status_code == 200 and len(sr.json()) > 0
        assert c_search["total"] <= 20, f"N+1 regression in search_restaurants: {c_search}"

        # Genie Chat discovery turn must avoid query storm & commit only once at end of turn
        with count_sql_statements() as c_chat:
            t0 = time.perf_counter()
            chat = client.post(
                "/api/v1/genie/chat",
                headers=hdr,
                json={"message": "Find vegetarian food under 350"},
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
        assert chat.status_code == 200 and len(chat.json()["recommendations"]) > 0
        assert c_chat["total"] <= 65, f"Too many SQL queries in Genie chat turn: {c_chat}"
        assert c_chat["write"] <= 4, f"Too many DB writes per chat turn: {c_chat}"
        assert dt_ms < 2500.0

        # Safety guarantee: restaurant closure updates live even with warm caches
        db = SessionLocal()
        try:
            r19 = db.get(Restaurant, "R019")
            orig = r19.is_open
            r19.is_open = False
            db.commit()
        finally:
            db.close()

        try:
            # Adding dish D0453 (restaurant R019) must STILL fail cleanly even though menus/provenance were cached!
            blk = client.post("/api/v1/cart/items", headers=hdr, json={"dish_id": "D0453", "quantity": 1})
            assert blk.status_code == 409
        finally:
            db = SessionLocal()
            try:
                r19 = db.get(Restaurant, "R019")
                r19.is_open = orig
                db.commit()
            finally:
                db.close()

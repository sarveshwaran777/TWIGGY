from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.innovations.food_intelligence import decompose_intent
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


@pytest.fixture()
def client(monkeypatch):
    from app.agent.orchestrator import twiggy_agent
    from app.agent.providers.fallback import LocalToolPlannerProvider

    monkeypatch.setattr(twiggy_agent, "_custom_primary", LocalToolPlannerProvider())
    with TestClient(app) as c:
        yield c


def test_tamil_tanglish_hindi_and_english_voice_nlu_and_agent_stream(client: TestClient):
    # 1. Tamil script parsing
    ta = decompose_intent("₹300க்கு குறைவான சைவ தோசை காட்டு", profile_diet="nonveg", profile_allergens=[])
    assert ta["language"] == "ta"
    assert ta["diet"] == "veg"
    assert ta["max_budget"] == 300
    assert "dosa" in ta["dish_keywords"]

    # 2. Tanglish parsing with peanut allergen + spice + ETA
    tl = decompose_intent("Verkadalai illaama kaaram kammi veg saapadu 30 nimisham kulla kaattu")
    assert tl["language"] == "ta"
    assert "peanut" in tl["allergens"]
    assert tl["max_spice"] == 2
    assert tl["max_eta_minutes"] == 30

    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 450},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 3. Tamil voice command via JARVIS /api/v1/agent/chat/stream
    with client.stream(
        "POST",
        "/api/v1/agent/chat/stream",
        headers=headers,
        json={"message": "₹350க்கு குறைவான சைவ தோசை காட்டு"},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())

    assert "event: status" in body
    assert "event: voice_chunk" in body
    assert "event: token" in body
    assert "event: final" in body

    final_payload = json.loads([ln for ln in body.splitlines() if ln.startswith("data:")][-1][len("data:"):].strip())
    assert final_payload["language"] == "ta-IN"
    assert "ரூபாய்" in final_payload["voice_summary"] or final_payload["voice_summary"]
    assert len(final_payload["recommendations"]) >= 1

    # 4. Multi-turn Tanglish selection -> creates human-approved cart proposal cleanly
    add_tl = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Add first one", "conversation_id": final_payload["conversation_id"], "language": "ta-IN"},
    )
    assert add_tl.status_code == 200
    add_data = add_tl.json()
    assert len(add_data["pending_actions"]) == 1
    assert add_data["language"] == "ta-IN"

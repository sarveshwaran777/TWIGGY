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


def test_bilingual_nlu_hindi_hinglish_and_english_constraints():
    hi = decompose_intent("मुझे 300 रुपये के अंदर कम तीखा शाकाहारी पनीर चाहिए", profile_diet="nonveg", profile_allergens=[], profile_budget=500)
    assert hi["detected_language"] == "hi"
    assert hi["language"] == "hi"
    assert hi["diet"] == "veg"
    assert hi["max_budget"] == 300
    assert hi["max_spice"] == 2
    assert "paneer" in hi["dish_keywords"]

    hinglish = decompose_intent("Mujhe bina moongfali ka jain khana 30 minute mein dikhao", profile_diet="veg", profile_allergens=[], profile_budget=500)
    assert hinglish["detected_language"] == "hi"
    assert hinglish["language"] == "hi"
    assert hinglish["diet"] == "jain"
    assert "peanut" in hinglish["allergens"]
    assert hinglish["max_eta_minutes"] == 30

    en = decompose_intent("Find spicy vegetarian food under 300 arriving in 35 minutes")
    assert en["detected_language"] == "en"
    assert en["language"] == "en"
    assert en["diet"] == "veg"
    assert en["max_budget"] == 300
    assert en["max_eta_minutes"] == 35
    assert en["min_spice"] == 3


def test_fast_responsible_hindi_chat_and_high_value_guardrail(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    res = client.post(
        "/api/v1/genie/chat",
        headers=headers,
        json={"message": "मुझे 350 रुपये के अंदर कम तीखा शाकाहारी खाना चाहिए"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["language"] == "hi"
    assert data["latency_ms"] < 1500
    assert data["llm_meta"]["provider"] == "deterministic_local"
    assert "रुपये" in data["voice_summary"]
    assert "`" not in data["voice_summary"]
    assert "**" not in data["voice_summary"]
    assert data["safety_disclosures"]
    for rec in data["recommendations"]:
        assert rec["veg_type"] in {"veg", "jain"}
        assert rec["safety_status"] == "PASS"

    # High-value >2000 request in Hindi must stay blocked until explicit approval
    hv_res = client.post(
        "/api/v1/genie/chat",
        headers=headers,
        json={"message": "20 प्लेट पनीर ऑर्डर करो", "session_id": data["session_id"]},
    )
    assert hv_res.status_code == 200
    hv = hv_res.json()
    assert hv["language"] == "hi"
    assert hv["placed_order"] is None
    assert hv["requires_high_value_ack"] is True


def test_fast_sse_streaming_endpoint_english_and_hindi(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    # Stream in Hinglish with auto detection
    with client.stream(
        "POST",
        "/api/v1/genie/chat/stream",
        headers=headers,
        json={"message": "Mujhe bina moongfali ka veg khana 35 minute mein dikhao", "preferred_language": "auto"},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())

    assert "event: meta" in body
    assert "event: voice_chunk" in body
    assert "event: final" in body

    final_line = [ln for ln in body.splitlines() if ln.startswith("data:")][-1]
    final_payload = json.loads(final_line[len("data:"):].strip())
    assert final_payload["language"] == "hi"
    assert final_payload["voice_summary"]
    assert final_payload["latency_ms"] < 1500

    # Explicit preferred_language override to Hindi even on short English phrase
    with client.stream(
        "POST",
        "/api/v1/genie/chat/stream",
        headers=headers,
        json={"message": "paneer under 400", "preferred_language": "hi"},
    ) as resp_hi:
        assert resp_hi.status_code == 200
        body_hi = "".join(resp_hi.iter_text())

    final_hi = json.loads([ln for ln in body_hi.splitlines() if ln.startswith("data:")][-1][len("data:"):].strip())
    assert final_hi["language"] == "hi"
    assert "रुपये" in final_hi["voice_summary"]


def test_chatgpt_gemini_conversational_dialogue_tokens_and_ordinals(client: TestClient):
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    # 1. Pure greeting gets warm conversational introduction in user language without fake searches
    greet = client.post("/api/v1/genie/chat", headers=headers, json={"message": "Hi Genie, what can you do?"}).json()
    assert greet["language"] == "en"
    assert "Twiggy Genie" in greet["reply"]
    assert greet["recommendations"] == []

    # 2. Natural sentence with conversational noise words still finds top dishes cleanly and emits streaming token frames
    with client.stream(
        "POST",
        "/api/v1/genie/chat/stream",
        headers=headers,
        json={"message": "Hi Genie, suggest best high rated veg South Indian dinner under 350", "session_id": greet["session_id"]},
    ) as resp:
        assert resp.status_code == 200
        stream_text = "".join(resp.iter_text())

    assert "event: status" in stream_text
    assert "event: requirements" in stream_text
    assert "event: token" in stream_text
    assert "event: final" in stream_text
    final_data = json.loads([ln for ln in stream_text.splitlines() if ln.startswith("data:")][-1][len("data:"):].strip())
    assert final_data["intent"]["is_greeting"] is False
    assert final_data["intent"]["cuisine_preference"] == "South Indian"
    assert "suggest" not in final_data["intent"]["dish_keywords"]
    assert "hungry" not in final_data["intent"]["dish_keywords"]
    assert len(final_data["recommendations"]) >= 1

    # 3. Compare options + Explain option 1 + Select ordinal "add option 1"
    cmp_res = client.post(
        "/api/v1/genie/chat",
        headers=headers,
        json={"message": "Compare top 2", "session_id": greet["session_id"]},
    ).json()
    assert "Summary" in cmp_res["reply"] or "balanced" in cmp_res["reply"].lower()

    exp_res = client.post(
        "/api/v1/genie/chat",
        headers=headers,
        json={"message": "Why did you pick the first one?", "session_id": greet["session_id"]},
    ).json()
    assert "PASS" in exp_res["reply"]

    add_ord = client.post(
        "/api/v1/genie/chat",
        headers=headers,
        json={"message": "Add option 1", "session_id": greet["session_id"]},
    ).json()
    assert add_ord["order_preview"] is not None
    assert add_ord["cart"]["items"][0]["dish_id"] == final_data["recommendations"][0]["dish_id"]

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import TwiggyAgent
from app.agent.providers.base import ProviderUnavailableError
from app.agent.providers.ollama import OllamaProvider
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


def _eval_headers(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500) -> dict[str, str]:
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_agent_health_and_conversation_persistence(client: TestClient, monkeypatch):
    from app.agent.orchestrator import twiggy_agent
    from app.agent.providers.fallback import LocalToolPlannerProvider

    h = client.get("/api/v1/agent/health")
    assert h.status_code == 200
    hdata = h.json()
    assert hdata["model"] == "qwen3:4b"
    assert "ollama" in hdata
    assert "url" not in hdata["ollama"]
    assert "models" not in hdata["ollama"]

    monkeypatch.setattr(twiggy_agent, "_custom_primary", LocalToolPlannerProvider())
    headers = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=400)
    res = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find vegetarian dinner under 300"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["conversation_id"]
    assert body["recommendations"]
    assert any(a["tool"] == "recommend_food" for a in body["actions"])

    conv = client.get(f"/api/v1/agent/conversations/{body['conversation_id']}", headers=headers)
    assert conv.status_code == 200
    assert len(conv.json()["messages"]) == 2

    deleted = client.delete(f"/api/v1/agent/conversations/{body['conversation_id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


@pytest.mark.asyncio
async def test_ollama_provider_tool_calling_and_controlled_fallback(client: TestClient):
    headers = _eval_headers(client)
    me = client.get("/api/v1/profile", headers=headers).json()

    db = SessionLocal()
    try:
        user = db.get(User, me["user_id"])
        assert user is not None

        # 1. Simulate healthy mocked Ollama qwen3:4b tool loop
        class MockHealthyOllama:
            provider_name = "ollama:qwen3:4b"

            def __init__(self):
                self.calls = 0

            async def generate(self, messages, tools):
                self.calls += 1
                if self.calls == 1:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "c1", "function": {"name": "search_restaurants", "arguments": json.dumps({"city": "Bengaluru", "limit": 3})}}
                        ],
                    }
                return {"role": "assistant", "content": "Found verified Bengaluru restaurants for you.", "tool_calls": []}

        ag1 = TwiggyAgent(primary_provider=MockHealthyOllama())
        r1 = await ag1.run(db, user, "Show restaurants in Bengaluru", allow_dev_fallback=False)
        assert r1["provider"] == "ollama:qwen3:4b"
        assert r1["provider_fallback_used"] is False
        assert r1["actions"][0]["tool"] == "search_restaurants"

        # 2. Simulate Ollama unavailable -> triggers fallback cleanly
        class FailingOllama(OllamaProvider):
            async def generate(self, messages, tools):
                raise ProviderUnavailableError("Connection refused on 127.0.0.1:11434")

        class MockOpenAIFallback:
            provider_name = "openai:gpt-4o-mini"

            async def generate(self, messages, tools):
                return {"role": "assistant", "content": "Cloud fallback answer.", "tool_calls": [], "usage": {"estimated_cost_usd": 0.0001}}

        ag2 = TwiggyAgent(primary_provider=FailingOllama(), fallback_provider=MockOpenAIFallback())
        r2 = await ag2.run(db, user, "Hello", allow_dev_fallback=False)
        assert r2["provider"] == "openai:gpt-4o-mini"
        assert r2["provider_fallback_used"] is True
        assert r2["estimated_cost_usd"] == 0.0001
    finally:
        db.close()

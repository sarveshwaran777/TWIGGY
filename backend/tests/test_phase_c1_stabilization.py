from __future__ import annotations

import json
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.orchestrator import twiggy_agent
from app.agent.prompts import build_system_prompt
from app.agent.providers.ollama import OllamaProvider
from app.config import settings
from app.main import app


@pytest.fixture()
def client():
    settings.SIMULATOR_ENABLED = False
    with TestClient(app) as c:
        yield c


@pytest.mark.asyncio
async def test_ollama_provider_retries_when_model_rejects_think_flag():
    calls: List[Dict[str, Any]] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        calls.append(body)
        if "think" in body:
            return httpx.Response(
                400,
                json={"error": '"gemma3:4b" does not support thinking'},
            )
        return httpx.Response(
            200,
            json={
                "model": "gemma3:4b",
                "message": {"role": "assistant", "content": "Try Idli and Dosa in Bengaluru!"},
                "prompt_eval_count": 20,
                "eval_count": 10,
            },
        )

    prov = OllamaProvider(model="gemma3:4b", think=False)
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    prov._get_client = lambda: mock_client  # type: ignore[method-assign]

    res1 = await prov.generate([{"role": "system", "content": "Sys /no_think"}, {"role": "user", "content": "Hi"}], [])
    assert res1["content"] == "Try Idli and Dosa in Bengaluru!"
    assert len(calls) == 2
    assert "think" in calls[0]
    assert "think" not in calls[1]
    assert "/no_think" not in calls[1]["messages"][0]["content"]

    # Subsequent calls remember _supports_think=False and skip unnecessary failed request
    calls.clear()
    stream_ndjson = (
        json.dumps({"message": {"role": "assistant", "content": "Idli with sambar is light, warm, and easily available across Bengaluru veg spots under your ₹500 budget today."}})
        + "\n"
        + json.dumps({"done": True, "eval_count": 22})
        + "\n"
    )
    mock_stream_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: (
                calls.append(json.loads(req.content.decode("utf-8"))) or True
            )
            and httpx.Response(200, content=stream_ndjson.encode("utf-8"))
        )
    )
    prov._get_client = lambda: mock_stream_client  # type: ignore[method-assign]
    chunks = [ev async for ev in prov.stream_generate([{"role": "user", "content": "Light food?"}], [])]
    assert len(calls) == 1
    assert "think" not in calls[0]
    assert any(ev["type"] == "done" and "Idli with sambar" in ev["clean_text"] for ev in chunks)


def test_prompts_isolate_tanglish_hint_to_tamil_locale():
    en_prompt = build_system_prompt(think=False, extra_context="Profile: city=Bengaluru", locale="en-IN", has_tools=False)
    ta_prompt = build_system_prompt(think=False, extra_context="Profile: city=Chennai", locale="ta-IN", has_tools=False)

    assert "pannalam" not in en_prompt
    assert "Never mention external food apps" in en_prompt
    assert "pannalam" in ta_prompt
    assert "clarifying question" in ta_prompt


def test_phase_c1_gateway_selects_chat_model_preserves_isolation_and_safety(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    requested_models: List[str] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}, {"name": "gemma3:4b"}]})
        body = json.loads(req.content.decode("utf-8"))
        requested_models.append(body["model"])
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {"role": "assistant", "content": "Hi! Enjoy masala dosa or pongal in Bengaluru today."},
                "prompt_eval_count": 30,
                "eval_count": 14,
            },
        )

    orig_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(_handler)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: orig_async_client(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}),
    )
    monkeypatch.setattr(twiggy_agent, "_custom_primary", None)
    monkeypatch.setattr(twiggy_agent, "_custom_fallback", None)
    monkeypatch.setattr(agent_settings, "OLLAMA_CHAT_MODEL", "gemma3:4b")
    monkeypatch.setattr(agent_settings, "PHASE_C_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)

    # Clear cached clients on OllamaProvider if any
    tok1 = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}).json()["token"]
    tok2 = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Mumbai", "budget": 600}).json()["token"]
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    h_resp = client.get("/api/v1/agent/health")
    assert h_resp.status_code == 200
    assert h_resp.json()["model"] == "qwen3:4b"
    assert h_resp.json()["chat_model"] == "gemma3:4b"
    assert h_resp.json()["chat_model_available"] is True

    r_chat = client.post("/api/v1/agent/chat", headers=h1, json={"message": "Hello!"})
    assert r_chat.status_code == 200
    data = r_chat.json()
    assert data["model"] == "gemma3:4b"
    assert data["provider"] == "ollama:gemma3:4b"
    assert data["actions"] == []
    assert requested_models == ["gemma3:4b"]

    # Cross-user conversation isolation preserved cleanly
    assert client.get(f"/api/v1/agent/conversations/{data['conversation_id']}", headers=h2).status_code == 404

from __future__ import annotations

import json
import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.base import (
    ModelNotFoundError,
    ProviderResponseError,
    ProviderUnavailableError,
)
from app.agent.providers.ollama import OllamaProvider
from app.agent.providers.response_filter import StreamingThinkFilter, sanitize_customer_response
from app.config import settings
from app.main import app


@pytest.fixture()
def client():
    settings.SIMULATOR_ENABLED = False
    with TestClient(app) as c:
        yield c


@pytest.mark.asyncio
async def test_ollama_connectivity_and_model_availability_checks():
    transport_ok = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={"models": [{"name": "qwen3:4b"}, {"name": "llama3.2:latest"}]},
        )
    )
    provider = OllamaProvider(model="qwen3:4b", base_url="http://localhost:11434", timeout=180.0)
    assert provider.think is False
    assert provider.timeout == 180.0

    # Inject mock transport into AsyncClient for deterministic unit verification
    original_client = httpx.AsyncClient
    try:
        httpx.AsyncClient = lambda **kw: original_client(transport=transport_ok, **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        res = await provider.check_health()
        assert res["ollama_available"] is True
        assert res["model_available"] is True

        missing_provider = OllamaProvider(model="qwen3:32b", base_url="http://localhost:11434")
        res_missing = await missing_provider.check_health()
        assert res_missing["ollama_available"] is True
        assert res_missing["model_available"] is False
    finally:
        httpx.AsyncClient = original_client  # type: ignore[misc]


@pytest.mark.asyncio
async def test_ollama_think_false_payload_keep_alive_limits_and_timeout_errors():
    captured_payloads: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(req.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "thinking": "PRIVATE INTERNAL CHAIN OF THOUGHT SHOULD NEVER SHOW",
                    "content": "Here are 2 vegetarian options under ₹300.",
                },
                "prompt_eval_count": 42,
                "eval_count": 12,
                "total_duration": 1500000000,
                "load_duration": 200000000,
            },
        )

    prov = OllamaProvider(model="qwen3:4b", base_url="http://localhost:11434", timeout=180.0, think=False)
    orig_client = httpx.AsyncClient
    try:
        prov._clients_by_loop.clear()
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        out = await prov.generate([{"role": "system", "content": "Be concise."}, {"role": "user", "content": "Veg food?"}], [])
        assert captured_payloads[0]["think"] is False
        assert captured_payloads[0]["keep_alive"] == agent_settings.OLLAMA_KEEP_ALIVE
        assert captured_payloads[0]["options"]["num_ctx"] == agent_settings.OLLAMA_NUM_CTX
        assert captured_payloads[0]["options"]["num_predict"] == agent_settings.OLLAMA_NUM_PREDICT
        assert "/no_think" in captured_payloads[0]["messages"][0]["content"]
        assert out["content"] == "Here are 2 vegetarian options under ₹300."
        assert "PRIVATE INTERNAL CHAIN OF THOUGHT" not in out["content"]
        assert out["filter_flags"]["had_thinking_field"] is True

        # Timeout test
        def timeout_handler(_req):
            raise httpx.ReadTimeout("Read timed out after 180s")

        prov2 = OllamaProvider(model="qwen3:4b", timeout=180.0)
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(timeout_handler), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        with pytest.raises(ProviderUnavailableError, match="timed out"):
            await prov2.generate([{"role": "user", "content": "Hi"}], [])

        # Connection failure test
        def conn_handler(_req):
            raise httpx.ConnectError("Connection refused")

        prov3 = OllamaProvider(model="qwen3:4b")
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(conn_handler), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        with pytest.raises(ProviderUnavailableError, match="unavailable"):
            await prov3.generate([{"role": "user", "content": "Hi"}], [])

        # Model not found (404) & malformed JSON tests
        prov4 = OllamaProvider(model="qwen3:missing")
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(lambda _r: httpx.Response(404, json={"error": "model not found"})), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        with pytest.raises(ModelNotFoundError):
            await prov4.generate([{"role": "user", "content": "Hi"}], [])

        prov5 = OllamaProvider(model="qwen3:4b")
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"NOT_JSON")), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        with pytest.raises(ProviderResponseError):
            await prov5.generate([{"role": "user", "content": "Hi"}], [])
    finally:
        httpx.AsyncClient = orig_client  # type: ignore[misc]


def test_reasoning_leakage_and_non_destructive_customer_filtering():
    # 1. Legitimate customer phrasing must NEVER be stripped
    legit = "Okay, here are 3 spicy vegetarian dishes from Bengaluru restaurants."
    clean1, flags1 = sanitize_customer_response(legit)
    assert clean1 == legit
    assert flags1["had_monologue_prefix"] is False

    # 2. Live-observed Qwen3 monologue prefix before customer answer drops prefix cleanly, keeps answer
    leaked_mixed = 'Hmm, the user just asked for veg dosa under ₹300. Masala Dosa at Udupi Kitchen costs ₹140.'
    clean2, flags2 = sanitize_customer_response(leaked_mixed)
    assert clean2 == "Masala Dosa at Udupi Kitchen costs ₹140."
    assert flags2["had_monologue_prefix"] is True
    assert flags2["replaced_pure_monologue"] is False

    # 3. Pure leaked internal monologue is safely replaced rather than shown raw
    pure_leak = 'Hmm, the user just asked me to "Say OK in one word." That\'s straightforward. They want a single word response, specifically "OK" itself.'
    clean3, flags3 = sanitize_customer_response(pure_leak)
    assert "the user just asked" not in clean3
    assert flags3["replaced_pure_monologue"] is True

    # 4. XML <think> tags (closed, unpaired </think> from Ollama template, and unclosed) stripped safely
    clean4, flags4 = sanitize_customer_response("<think>Secret planning step</think>I found Idli Vada for ₹90.")
    assert clean4 == "I found Idli Vada for ₹90."
    assert flags4["had_think_tags"] is True

    clean5, flags5 = sanitize_customer_response(
        "We are to say hello. Remember: /no_think\n</think>\n\nWelcome to Twiggy!"
    )
    assert clean5 == "Welcome to Twiggy!"
    assert flags5["had_think_tags"] is True


@pytest.mark.asyncio
async def test_ollama_native_streaming_drops_thinking_and_preserves_tokens():
    ndjson_lines = [
        json.dumps({"message": {"role": "assistant", "thinking": "secret", "content": "<thi"}}),
        json.dumps({"message": {"role": "assistant", "thinking": "more secret", "content": "nk>plan</thi"}}),
        json.dumps({"message": {"role": "assistant", "content": "nk>Masala Dosa "}}),
        json.dumps({"message": {"role": "assistant", "content": "is ₹140."}}),
        json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 6}),
    ]
    raw_stream = ("\n".join(ndjson_lines) + "\n").encode("utf-8")

    prov = OllamaProvider(model="qwen3:4b", think=False)
    orig_client = httpx.AsyncClient
    try:
        httpx.AsyncClient = lambda **kw: orig_client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw_stream)), **{k: v for k, v in kw.items() if k != "transport"})  # type: ignore[misc]
        collected = []
        done_ev = None
        async for ev in prov.stream_generate([{"role": "user", "content": "dosa?"}], []):
            if ev["type"] == "token":
                collected.append(ev["delta"])
            elif ev["type"] == "done":
                done_ev = ev
        joined = "".join(collected)
        assert joined == "Masala Dosa is ₹140."
        assert "secret" not in joined
        assert "plan" not in joined
        assert done_ev is not None and done_ev["saw_think"] is True
    finally:
        httpx.AsyncClient = orig_client  # type: ignore[misc]


def test_disabled_fallback_returns_503_and_preserves_non_ai_routes(client: TestClient, monkeypatch):
    class OfflineOllama:
        provider_name = "ollama:qwen3:4b"

        async def generate(self, _messages, _tools):
            raise ProviderUnavailableError("Ollama daemon offline")

    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(twiggy_agent, "_custom_primary", OfflineOllama())
    monkeypatch.setattr(twiggy_agent, "_custom_fallback", None)

    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # AI chat must NOT silently use LocalToolPlannerProvider when AI_FALLBACK_ENABLED=false
    r_chat = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Find dosa"})
    assert r_chat.status_code == 503
    assert "unavailable" in r_chat.json()["detail"].lower()

    # Streaming route emits controlled error event
    with client.stream("POST", "/api/v1/agent/chat/stream", headers=headers, json={"message": "Find dosa"}) as r_stream:
        assert r_stream.status_code == 200
        body = "".join(r_stream.iter_text())
        assert "event: error" in body

    # Unauthenticated health endpoint must never leak internal URL or model inventory
    r_health = client.get("/api/v1/agent/health")
    assert r_health.status_code == 200
    hjson = r_health.json()
    assert hjson["ai_provider"] == "ollama"
    assert hjson["model_name"] == "qwen3:4b"
    assert "11434" not in json.dumps(hjson)
    assert "models" not in hjson

    # Existing non-AI routes remain 100% functional cleanly
    r_rest = client.get("/api/v1/restaurants?city=Bengaluru&limit=5", headers=headers)
    assert r_rest.status_code == 200
    assert len(r_rest.json()) >= 1

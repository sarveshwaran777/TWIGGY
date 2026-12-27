from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, List, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.ollama import OllamaProvider
from app.agent.registry import phase_d_registry
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models.agent import AgentMessage


@pytest.fixture()
def client():
    settings.SIMULATOR_ENABLED = False
    with TestClient(app) as c:
        yield c


def _issue_user_token(
    client: TestClient,
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: Optional[List[str]] = None,
) -> Dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": ["peanut"] if allergens is None else allergens,
            "city": city,
            "budget": 500,
        },
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _parse_sse_events(body: str) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    cur_event = "message"
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("event:"):
            cur_event = line[len("event:") :].strip()
        elif line.startswith("data:"):
            events.append({"event": cur_event, "data": json.loads(line[len("data:") :].strip())})
    return events


class _RichFakeMcp:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], token: str) -> Dict[str, Any]:
        self.calls.append({"tool": tool_name, "arguments": dict(arguments), "token": token})
        if tool_name == "search_restaurants":
            return {
                "restaurants": [
                    {
                        "id": "R010",
                        "name": "Spice Villa Luxury",
                        "city": arguments.get("city") or "Bengaluru",
                        "cuisine": "North Indian",
                        "description": "Upscale dining",
                        "rating": 4.9,
                        "open_hours": "10:00-23:00",
                        "is_open": True,
                        "price_band": 3,
                        "eta_minutes": 38,
                    },
                    {
                        "id": "R001",
                        "name": "Namma Veg Kitchen",
                        "city": arguments.get("city") or "Bengaluru",
                        "cuisine": "South Indian",
                        "description": "Budget vegetarian meals",
                        "rating": 4.6,
                        "open_hours": "08:00-23:00",
                        "is_open": True,
                        "price_band": 1,
                        "eta_minutes": 25,
                    },
                ],
                "total": 2,
            }
        if tool_name == "get_menu":
            return {
                "restaurant_id": arguments["restaurant_id"],
                "restaurant_name": "Namma Veg Kitchen" if arguments["restaurant_id"] == "R001" else "Spice Villa Luxury",
                "dishes": [
                    {
                        "id": "D0001",
                        "name": "Ghee Masala Dosa",
                        "veg_type": "veg",
                        "jain_friendly": True,
                        "spice_level": 1,
                        "allergens": [],
                        "inferred_risk_tags": [],
                        "price": 110,
                        "prep_minutes": 12,
                        "rating": 4.7,
                        "safety_status": "PASS",
                        "cross_contamination_status": "UNKNOWN",
                        "safety_reason": "No declared peanut ingredients.",
                    }
                ],
            }
        raise AssertionError(f"Disallowed tool call: {tool_name}")


def _enable_d2_env(monkeypatch: pytest.MonkeyPatch, mcp: Any) -> None:
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_C_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_FAST_PATH_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_SKIP_TRIAGE_ON_EXPLICIT_INTENT", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_STICKY_MODEL_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D2_HARDENING_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D2_FAST_GREETING_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D2_AUTO_MENU_CHAIN_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_E_CONTROLLED_CART_ENABLED", False)
    monkeypatch.setattr(agent_settings, "OLLAMA_SEQUENTIAL_RESIDENCY", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d2_force", None)
    monkeypatch.setattr(twiggy_agent, "_phase_e_force", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", mcp)
    monkeypatch.setattr(twiggy_agent, "_phase_d_registry", phase_d_registry)


def test_phase_d2_tamil_memory_eviction_verification_and_bounded_context(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    resident_models: List[str] = [agent_settings.OLLAMA_TOOL_MODEL]
    seen_chat_payloads: List[Dict[str, Any]] = []
    evict_checks_before_gemma: List[bool] = []

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": m, "size": 2900000000} for m in resident_models]})
        body = json.loads(req.content.decode("utf-8"))
        # Handle keep_alive=0 unload requests
        if body.get("keep_alive") == 0 and body.get("messages") == []:
            model = body["model"]
            if model in resident_models:
                resident_models.remove(model)
            return httpx.Response(200, json={"done": True})

        model = body["model"]
        tools = body.get("tools") or []
        if model == agent_settings.OLLAMA_TOOL_MODEL and tools:
            if model not in resident_models:
                resident_models.append(model)
            return httpx.Response(
                200,
                json={
                    "model": model,
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "tc_ta",
                                "type": "function",
                                "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "diet": "veg"}},
                            }
                        ],
                    },
                },
            )
        # Verify qwen3 was genuinely evicted BEFORE gemma3 synthesis begins
        evict_checks_before_gemma.append(agent_settings.OLLAMA_TOOL_MODEL not in resident_models)
        seen_chat_payloads.append(body)
        resident_models[:] = [model]
        return httpx.Response(
            200,
            json={
                "model": model,
                "message": {
                    "role": "assistant",
                    "content": "பெங்களூரில் ₹110-க்கு நெய் மசாலா தோசை (Namma Veg Kitchen, R001) கிடைக்கிறது.",
                },
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    headers = _issue_user_token(client)

    resp = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "₹300க்கு குறைவாக சைவ உணவுகள் என்ன?", "language": "ta-IN"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == agent_settings.OLLAMA_CHAT_MODEL
    assert evict_checks_before_gemma == [True]
    assert len(seen_chat_payloads) == 1
    assert seen_chat_payloads[0]["options"]["num_ctx"] == agent_settings.OLLAMA_TAMIL_NUM_CTX
    assert seen_chat_payloads[0]["options"]["num_predict"] == agent_settings.OLLAMA_TAMIL_SYNTHESIS_NUM_PREDICT
    # Auto-chained get_menu for Tamil query too (with max_price=300 extracted!)
    assert [c["tool"] for c in mcp.calls] == ["search_restaurants", "get_menu"]
    assert mcp.calls[1]["arguments"]["max_price"] == 300


def test_phase_d2_fast_greetings_zero_llm_and_never_swallow_food_queries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    llm_calls: List[str] = []

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        llm_calls.append(body["model"])
        if body.get("tools"):
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "tc_1",
                                "type": "function",
                                "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}},
                            }
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={"model": body["model"], "message": {"role": "assistant", "content": "Found Namma Veg Kitchen (R001)."}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    headers = _issue_user_token(client)

    for greet, lang in [
        ("Hi", "en-IN"),
        ("Thanks! What else can you help me with?", "en-IN"),
        ("வணக்கம்", "ta-IN"),
        ("Namaste", "hi-IN"),
    ]:
        r = client.post("/api/v1/agent/chat", headers=headers, json={"message": greet, "language": lang})
        assert r.status_code == 200
        assert r.json()["actions"] == []
        with SessionLocal() as db:
            msg = (
                db.query(AgentMessage)
                .filter(AgentMessage.conversation_id == r.json()["conversation_id"], AgentMessage.role == "assistant")
                .first()
            )
            assert msg is not None
            assert msg.metadata_json.get("greeting_fast_path") is True
            assert msg.metadata_json.get("d2_hardened") is True

    assert llm_calls == []
    assert mcp.calls == []

    # Food query with greeting prefix MUST NOT match fast greeting
    food_r = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Hi, find vegetarian restaurants in Bengaluru"},
    )
    assert food_r.status_code == 200
    assert len(llm_calls) >= 2
    assert len(mcp.calls) == 1

    # Mutation request MUST refuse deterministically even with greeting prefix
    mut_r = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Hey, add biryani to my cart"})
    assert mut_r.status_code == 200
    assert "not enabled" in mut_r.json()["reply"].lower()


def test_phase_d2_automatic_menu_chaining_on_price_and_allergen_queries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    tool_model_calls = 0

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        nonlocal tool_model_calls
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            tool_model_calls += 1
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"tc_{tool_model_calls}",
                                "type": "function",
                                "function": {
                                    "name": "search_restaurants",
                                    "arguments": {"city": "Bengaluru", "diet": "veg"},
                                },
                            }
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {
                    "role": "assistant",
                    "content": "Namma Veg Kitchen (R001) serves Ghee Masala Dosa (D0001) at ₹110 (Allergy Shield: PASS, cross-contamination UNKNOWN).",
                },
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    headers = _issue_user_token(client, allergens=["peanut"])

    # Price query under 150 -> prioritizes budget price_band=1 restaurant R001 and sets max_price=150
    r_price = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Show me vegetarian dishes under 150 rupees.", "language": "en-IN"},
    )
    assert r_price.status_code == 200
    bp = r_price.json()
    assert tool_model_calls == 1  # No extra LLM turn wasted!
    assert [a["tool"] for a in bp["actions"]] == ["search_restaurants", "get_menu"]
    assert bp["actions"][1].get("auto_chained") is True
    assert bp["actions"][1]["arguments"]["restaurant_id"] == "R001"
    assert bp["actions"][1]["arguments"]["max_price"] == 150
    assert len(bp["recommendations"]) == 1

    # Allergen query without peanuts -> sets safe_only=True + exclude_allergens=["peanut"]
    r_nut = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find food without peanuts.", "language": "en-IN"},
    )
    assert r_nut.status_code == 200
    bn = r_nut.json()
    assert tool_model_calls == 2
    assert [a["tool"] for a in bn["actions"]] == ["search_restaurants", "get_menu"]
    assert bn["actions"][1]["arguments"]["safe_only"] is True
    assert "peanut" in bn["actions"][1]["arguments"]["exclude_allergens"]


@pytest.mark.anyio
async def test_phase_d2_concurrent_requests_serialize_and_enforce_queue_backpressure(
    monkeypatch: pytest.MonkeyPatch,
):
    settings.SIMULATOR_ENABLED = False
    mcp = _RichFakeMcp()
    timeline: List[tuple[str, float, float]] = []

    async def _slow_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        t_start = time.perf_counter()
        await asyncio.sleep(0.18)
        t_end = time.perf_counter()
        kind = "tool" if body.get("tools") else "synth"
        timeline.append((kind, t_start, t_end))
        if body.get("tools"):
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "tc", "type": "function", "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}}}
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={"model": body["model"], "message": {"role": "assistant", "content": "Namma Veg Kitchen (R001)."}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_slow_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    monkeypatch.setattr(agent_settings, "OLLAMA_MAX_CONCURRENT_REQUESTS", 1)
    monkeypatch.setattr(agent_settings, "OLLAMA_QUEUE_TIMEOUT_SECONDS", 5.0)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
        t_resp1 = await ac.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
        t_resp2 = await ac.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
        h1 = {"Authorization": f"Bearer {t_resp1.json()['token']}"}
        h2 = {"Authorization": f"Bearer {t_resp2.json()['token']}"}

        # Part A: Concurrent requests serialize cleanly (tool1, synth1) before (tool2, synth2)
        r1, r2 = await asyncio.gather(
            ac.post("/api/v1/agent/chat", headers=h1, json={"message": "Find vegetarian restaurants in Bengaluru"}),
            ac.post("/api/v1/agent/chat", headers=h2, json={"message": "Find vegetarian restaurants in Bengaluru"}),
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert len(timeline) == 4
        # Strict non-overlapping serialization across full turn
        assert timeline[2][1] >= timeline[1][2] - 0.01

        # Part B: Saturated queue fails fast with 503 Retry-After while instant greeting STILL succeeds!
        monkeypatch.setattr(agent_settings, "OLLAMA_QUEUE_TIMEOUT_SECONDS", 0.05)

        async def _req_slow():
            return await ac.post("/api/v1/agent/chat", headers=h1, json={"message": "Find vegetarian restaurants in Bengaluru"})

        async def _req_queued():
            await asyncio.sleep(0.03)
            return await ac.post("/api/v1/agent/chat", headers=h2, json={"message": "Find vegetarian restaurants in Bengaluru"})

        async def _req_greeting():
            await asyncio.sleep(0.03)
            return await ac.post("/api/v1/agent/chat", headers=h2, json={"message": "Hi"})

        res_slow, res_busy, res_greet = await asyncio.gather(_req_slow(), _req_queued(), _req_greeting())
        assert res_slow.status_code == 200
        assert res_busy.status_code == 503
        assert res_busy.headers.get("retry-after") == "5"
        assert res_greet.status_code == 200
        assert "Twiggy Genie" in res_greet.json()["reply"]


def test_phase_d2_stage_timeouts_and_grounded_synthesis_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    mode = {"fail_on": "tool"}

    def _timeout_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            if mode["fail_on"] == "tool":
                raise httpx.ReadTimeout("tool selection timed out")
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "tc_to", "type": "function", "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}}}
                        ],
                    },
                },
            )
        raise httpx.ReadTimeout("synthesis timed out")

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_timeout_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    headers = _issue_user_token(client)

    # Health probe exposes Phase D.2 flag
    hc = client.get("/api/v1/agent/health", headers=headers)
    assert hc.status_code == 200
    assert hc.json()["phase_d2_hardening_enabled"] is True

    # Case A: Timeout during tool selection (before any MCP results) -> clean 503 Retry-After & SSE error
    r_tool_to = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find vegetarian restaurants in Bengaluru"},
    )
    assert r_tool_to.status_code == 503
    assert r_tool_to.headers.get("retry-after") == "5"

    r_stream_to = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find vegetarian restaurants in Bengaluru", "stream": True},
    )
    assert r_stream_to.status_code == 200
    err_ev = next(e for e in _parse_sse_events(r_stream_to.text) if e["event"] == "error")
    assert err_ev["data"]["status_code"] == 503
    assert err_ev["data"]["error_type"] == "provider_timeout"

    # Case B: Timeout during synthesis AFTER verified MCP catalog retrieval -> grounded catalog fallback (non-stream & stream)
    mode["fail_on"] = "synth"
    r_synth_to = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Show me vegetarian dishes under 150 rupees."},
    )
    assert r_synth_to.status_code == 200
    bs = r_synth_to.json()
    assert "Ghee Masala Dosa" in bs["reply"]
    assert "₹110" in bs["reply"]
    assert "Allergy Shield: PASS" in bs["reply"]
    with SessionLocal() as db:
        msg = (
            db.query(AgentMessage)
            .filter(AgentMessage.conversation_id == bs["conversation_id"], AgentMessage.role == "assistant")
            .one()
        )
        assert msg.metadata_json.get("degraded_timeout") is True
        assert msg.metadata_json.get("fast_path") == "d1_sticky"
        assert msg.metadata_json.get("d2_hardened") is True

    r_synth_stream = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Show me vegetarian dishes under 150 rupees.", "stream": True},
    )
    assert r_synth_stream.status_code == 200
    final_ev = next(e["data"] for e in _parse_sse_events(r_synth_stream.text) if e["event"] == "final")
    assert "Ghee Masala Dosa" in final_ev["reply"]



def test_phase_d2_1_tamil_dietary_intent_and_allergy_safe_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    llm_diet_to_emit = {"value": "jain", "emit_allergens": []}

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            args: Dict[str, Any] = {"city": "Bengaluru"}
            if llm_diet_to_emit["value"] is not None:
                args["diet"] = llm_diet_to_emit["value"]
            if llm_diet_to_emit["emit_allergens"]:
                args["exclude_allergens"] = list(llm_diet_to_emit["emit_allergens"])
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "tc_d21", "type": "function", "function": {"name": "search_restaurants", "arguments": args}}
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {"role": "assistant", "content": "பெங்களூரில் ₹110-க்கு நெய் மசாலா தோசை (Namma Veg Kitchen, R001)."},
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    veg_peanut_headers = _issue_user_token(client, diet="veg", allergens=["peanut"])

    # 1) Tamil "சைவ" MUST NOT be mis-routed to "jain" even if LLM outputs diet="jain"
    r_ta_veg = client.post(
        "/api/v1/agent/chat",
        headers=veg_peanut_headers,
        json={"message": "₹300க்கு குறைவாக சைவ உணவுகள் என்ன?", "language": "ta-IN"},
    )
    assert r_ta_veg.status_code == 200
    b_veg = r_ta_veg.json()
    assert [a["tool"] for a in b_veg["actions"]] == ["search_restaurants", "get_menu"]
    assert b_veg["actions"][0]["arguments"]["diet"] == "veg"
    assert b_veg["actions"][1]["arguments"]["diet"] == "veg"
    assert "jain_only" not in b_veg["actions"][1]["arguments"]
    assert b_veg["actions"][1]["arguments"]["max_price"] == 300
    assert b_veg["actions"][1]["arguments"]["safe_only"] is True

    # 2) Explicit Tamil "ஜெயின்" routes to "jain" + jain_only=True
    llm_diet_to_emit["value"] = "veg"
    r_ta_jain = client.post(
        "/api/v1/agent/chat",
        headers=veg_peanut_headers,
        json={"message": "ஜெயின் உணவுகள் என்ன?", "language": "ta-IN"},
    )
    assert r_ta_jain.status_code == 200
    b_jain = r_ta_jain.json()
    assert b_jain["actions"][0]["arguments"]["diet"] == "jain"
    assert b_jain["actions"][1]["arguments"]["diet"] == "jain"
    assert b_jain["actions"][1]["arguments"]["jain_only"] is True

    # 3) Profile safety floor: "veg" user asking for "அசைவம்" (nonveg) stays guarded as "veg"
    llm_diet_to_emit["value"] = "nonveg"
    r_guard = client.post(
        "/api/v1/agent/chat",
        headers=veg_peanut_headers,
        json={"message": "அசைவ உணவகம் காட்டு", "language": "ta-IN"},
    )
    assert r_guard.status_code == 200
    assert r_guard.json()["actions"][0]["arguments"]["diet"] == "veg"

    # 4) Tamil allergen extraction ("நிலக்கடலை இல்லாமல்") without profile allergens still sets peanut + safe_only=True
    no_alg_headers = _issue_user_token(client, diet="nonveg", allergens=[])
    llm_diet_to_emit["value"] = "veg"
    r_ta_alg = client.post(
        "/api/v1/agent/chat",
        headers=no_alg_headers,
        json={"message": "நிலக்கடலை இல்லாமல் சைவ உணவுகள் என்ன?", "language": "ta-IN"},
    )
    assert r_ta_alg.status_code == 200
    b_alg = r_ta_alg.json()
    assert b_alg["actions"][0]["arguments"]["diet"] == "veg"
    assert "peanut" in b_alg["actions"][0]["arguments"]["exclude_allergens"]
    assert "peanut" in b_alg["actions"][1]["arguments"]["exclude_allergens"]
    assert b_alg["actions"][1]["arguments"]["safe_only"] is True

    # 5) English DISHES_150 with profile peanut allergy automatically sets safe_only=True
    llm_diet_to_emit["value"] = "veg"
    r_en_150 = client.post(
        "/api/v1/agent/chat",
        headers=veg_peanut_headers,
        json={"message": "Show me vegetarian dishes under 150 rupees.", "language": "en-IN"},
    )
    assert r_en_150.status_code == 200
    b_150 = r_en_150.json()
    assert b_150["actions"][1]["arguments"]["max_price"] == 150
    assert b_150["actions"][1]["arguments"]["safe_only"] is True



def test_phase_d2_1_strips_unrequested_invented_filters_and_preserves_explicit_ones(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _RichFakeMcp()
    mode = {"scenario": "invented"}

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            if mode["scenario"] == "invented":
                # LLM hallucinates max_eta=30, min_rating=4.8, cuisine="Italian", search="vegetarian", wrong city="Delhi", is_open=False
                args: Dict[str, Any] = {
                    "city": "Delhi",
                    "diet": "veg",
                    "max_price": 150,
                    "max_eta": 30,
                    "min_rating": 4.8,
                    "cuisine": "Italian",
                    "search": "vegetarian",
                    "is_open": False,
                }
            else:
                args = {
                    "city": "Mumbai",
                    "diet": "veg",
                    "cuisine": "South Indian",
                    "max_eta": 35,
                    "min_rating": 4.2,
                }
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "tc_filt", "type": "function", "function": {"name": "search_restaurants", "arguments": args}}
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={"model": body["model"], "message": {"role": "assistant", "content": "Namma Veg Kitchen (R001) Ghee Masala Dosa ₹110."}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_d2_env(monkeypatch, mcp)
    headers = _issue_user_token(client, city="Bengaluru", diet="veg", allergens=["peanut"])

    # 1) Unrequested invented constraints MUST be stripped deterministically while keeping max_price=150 & safe_only=True
    r1 = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Show me vegetarian dishes under 150 rupees.", "language": "en-IN"},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert [a["tool"] for a in b1["actions"]] == ["search_restaurants", "get_menu"]
    s1_args = b1["actions"][0]["arguments"]
    assert s1_args["city"] == "Bengaluru"
    assert s1_args["diet"] == "veg"
    assert s1_args["max_price"] == 150
    for forbidden in ("max_eta", "min_rating", "cuisine", "search", "is_open"):
        assert forbidden not in s1_args
    assert b1["actions"][1]["arguments"]["safe_only"] is True

    # 2) Explicit customer constraints MUST be preserved
    mode["scenario"] = "explicit"
    r2 = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={
            "message": "Find top rated fast South Indian vegetarian restaurants in Mumbai under 35 minutes rating above 4.2",
            "language": "en-IN",
        },
    )
    assert r2.status_code == 200
    s2_args = r2.json()["actions"][0]["arguments"]
    assert s2_args["city"] == "Mumbai"
    assert s2_args["cuisine"] == "South Indian"
    assert s2_args["max_eta"] == 35
    assert s2_args["min_rating"] == 4.2

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.ollama import OllamaProvider
from app.agent.registry import McpGetMenuInput, McpSearchRestaurantsInput, phase_d_registry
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
            payload = json.loads(line[len("data:") :].strip())
            events.append({"event": cur_event, "data": payload})
    return events


class _StubProvider:
    provider_name = "ollama"

    def __init__(
        self,
        model: str,
        on_generate,
        on_stream=None,
        running_models_fn=None,
    ) -> None:
        self.model = model
        self._on_generate = on_generate
        self._on_stream = on_stream
        self._running_models_fn = running_models_fn
        self.calls: List[Dict[str, Any]] = []

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: Optional[int] = None,
    ) -> Dict[str, Any]:
        self.calls.append({"mode": "generate", "messages": messages, "tools": tools, "num_predict": num_predict})
        return self._on_generate(messages, tools, num_predict)

    async def stream_generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: Optional[int] = None,
        safe_buffer: bool = True,
    ):
        self.calls.append(
            {
                "mode": "stream",
                "messages": messages,
                "tools": tools,
                "num_predict": num_predict,
                "safe_buffer": safe_buffer,
            }
        )
        if self._on_stream is not None:
            async for ev in self._on_stream(messages, tools, num_predict):
                yield ev
            return
        res = self._on_generate(messages, tools, num_predict)
        content = str(res.get("content") or "")
        if content:
            yield {"type": "token", "delta": content}
        yield {
            "type": "done",
            "clean_text": content,
            "filtered_reasoning": False,
            "saw_think": False,
            "usage": res.get("usage") or {},
        }

    async def list_running_models(self) -> List[Dict[str, Any]]:
        if self._running_models_fn is not None:
            return list(self._running_models_fn())
        return []


class _FakeMcpClient:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], token: str) -> Dict[str, Any]:
        self.calls.append({"tool": tool_name, "arguments": dict(arguments), "token": token})
        if tool_name == "search_restaurants":
            return {
                "restaurants": [
                    {
                        "id": "R001",
                        "name": "Namma Veg Kitchen",
                        "city": arguments.get("city") or "Bengaluru",
                        "cuisine": "South Indian",
                        "description": "Authentic vegetarian dining",
                        "rating": 4.6,
                        "open_hours": "08:00-23:00",
                        "is_open": True,
                        "price_band": 1,
                        "eta_minutes": 26,
                    }
                ],
                "total": 1,
            }
        if tool_name == "get_menu":
            return {
                "restaurant_id": arguments["restaurant_id"],
                "restaurant_name": "Namma Veg Kitchen",
                "dishes": [
                    {
                        "id": "D0001",
                        "name": "Ghee Masala Dosa",
                        "veg_type": "veg",
                        "jain_friendly": True,
                        "spice_level": 2,
                        "allergens": ["dairy"],
                        "inferred_risk_tags": [],
                        "price": 120,
                        "prep_minutes": 15,
                        "rating": 4.7,
                        "safety_status": "PASS",
                        "cross_contamination_status": "UNKNOWN",
                        "safety_reason": "Verified peanut-free based on declared ingredients.",
                    }
                ],
            }
        raise AssertionError(f"Disallowed MCP tool invoked: {tool_name}")


def _patch_agent_d1(
    monkeypatch: pytest.MonkeyPatch,
    *,
    chat_provider: Any,
    tool_provider: Any,
    mcp: _FakeMcpClient,
    d1_force: Optional[bool] = True,
) -> None:
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_C_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_FAST_PATH_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_SKIP_TRIAGE_ON_EXPLICIT_INTENT", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_STICKY_MODEL_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D2_HARDENING_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_E_CONTROLLED_CART_ENABLED", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", d1_force)
    monkeypatch.setattr(twiggy_agent, "_phase_d2_force", False)
    monkeypatch.setattr(twiggy_agent, "_phase_e_force", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", chat_provider)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", tool_provider)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", mcp)
    monkeypatch.setattr(twiggy_agent, "_phase_d_registry", phase_d_registry)


def test_phase_d1_compact_schemas_flatten_anyof_and_keep_strict_validation():
    compact = phase_d_registry.schemas()
    compact_text = json.dumps(compact)
    raw_pydantic = [
        McpSearchRestaurantsInput.model_json_schema(),
        McpGetMenuInput.model_json_schema(),
    ]
    raw_text = json.dumps(raw_pydantic)

    assert "anyOf" not in compact_text
    assert len(compact_text) <= int(len(raw_text) * 0.70)

    names = [entry["function"]["name"] for entry in compact]
    assert names == ["search_restaurants", "get_menu"]

    # Strict validation rules remain completely enforced
    with pytest.raises(Exception):
        phase_d_registry.validate("add_to_cart", {"dish_id": "D0001"})
    with pytest.raises(Exception):
        phase_d_registry.validate("search_restaurants", {"city": "Bengaluru", "unexpected": True})
    with pytest.raises(Exception):
        phase_d_registry.validate("search_restaurants", {"limit": 99})
    with pytest.raises(Exception):
        phase_d_registry.validate("get_menu", {"restaurant_id": "BAD ID!"})

    args = phase_d_registry.validate("search_restaurants", {"city": "Bengaluru", "diet": "veg"})
    assert args["city"] == "Bengaluru"
    assert args["diet"] == "veg"


def test_phase_d1_fast_path_skips_triage_and_stays_sticky_on_qwen_for_english(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    resident: List[Dict[str, Any]] = []
    mcp = _FakeMcpClient()

    def _chat_gen(messages, tools, num_predict):
        raise AssertionError("Gemma chat provider should not be called on en-IN sticky Phase D.1 path")

    def _tool_gen(messages, tools, num_predict):
        resident[:] = [{"name": "qwen3:4b-instruct-2507-q4_K_M", "size": 3180000000}]
        if tools:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "tc_1",
                        "type": "function",
                        "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "diet": "veg"}},
                    }
                ],
                "usage": {"eval_count": 22},
            }
        system_msg = messages[0]["content"]
        if "<untrusted_catalog_data>" in system_msg:
            return {
                "content": "Top vegetarian match in Bengaluru: Namma Veg Kitchen (R001, Rating 4.6, ETA 26m).",
                "tool_calls": [],
                "usage": {"eval_count": 28},
            }
        return {"content": "Hello! Ask me about restaurants, menus, prices, or allergens anytime.", "tool_calls": []}

    chat_prov = _StubProvider("gemma3:4b", _chat_gen, running_models_fn=lambda: resident)
    tool_prov = _StubProvider("qwen3:4b-instruct-2507-q4_K_M", _tool_gen, running_models_fn=lambda: resident)
    _patch_agent_d1(monkeypatch, chat_provider=chat_prov, tool_provider=tool_prov, mcp=mcp, d1_force=True)
    headers = _issue_user_token(client, city="Bengaluru", diet="veg", allergens=["peanut"])

    resp1 = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find vegetarian restaurants in Bengaluru", "language": "en-IN", "stream": False},
    )
    assert resp1.status_code == 200
    b1 = resp1.json()
    assert b1["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert b1["tool_model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert len(b1["actions"]) == 1
    assert b1["actions"][0]["tool"] == "search_restaurants"
    assert len(chat_prov.calls) == 0
    assert len(tool_prov.calls) == 2
    assert tool_prov.calls[1]["tools"] == []
    assert tool_prov.calls[1]["num_predict"] == agent_settings.OLLAMA_TOOL_SYNTHESIS_NUM_PREDICT
    assert len(mcp.calls) == 1
    assert mcp.calls[0]["arguments"]["city"] == "Bengaluru"
    assert "peanut" in mcp.calls[0]["arguments"]["exclude_allergens"]

    # Turn 2: conversational follow-up keeps sticky resident Qwen3 with 0 reloads
    resp2 = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"conversation_id": b1["conversation_id"], "message": "Thanks, hello again!", "language": "en-IN"},
    )
    assert resp2.status_code == 200
    b2 = resp2.json()
    assert b2["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert len(chat_prov.calls) == 0

    with SessionLocal() as db:
        msgs = (
            db.query(AgentMessage)
            .filter(AgentMessage.conversation_id == b1["conversation_id"], AgentMessage.role == "assistant")
            .all()
        )
        assert len(msgs) == 2
        assert msgs[0].metadata_json.get("fast_path") == "d1_sticky"
        assert msgs[0].metadata_json.get("model_switches") == []


def test_phase_d1_tamil_route_uses_gemma_synthesis_after_mcp_tool(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _FakeMcpClient()

    def _chat_gen(messages, tools, num_predict):
        assert tools == []
        return {
            "content": "பெங்களூரில் சைவ உணவகம்: Namma Veg Kitchen (R001, மதிப்பீடு 4.6, 26 நிமிடம்).",
            "tool_calls": [],
            "usage": {"eval_count": 30},
        }

    def _tool_gen(messages, tools, num_predict):
        assert tools
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": "tc_ta",
                    "type": "function",
                    "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "diet": "veg"}},
                }
            ],
            "usage": {"eval_count": 20},
        }

    chat_prov = _StubProvider("gemma3:4b", _chat_gen)
    tool_prov = _StubProvider("qwen3:4b-instruct-2507-q4_K_M", _tool_gen)
    _patch_agent_d1(monkeypatch, chat_provider=chat_prov, tool_provider=tool_prov, mcp=mcp, d1_force=True)
    headers = _issue_user_token(client, city="Bengaluru", diet="veg")

    resp = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "₹300க்கு குறைவாக சைவ உணவுகள் என்ன?", "language": "ta-IN"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "gemma3:4b"
    assert body["tool_model"] == "qwen3:4b-instruct-2507-q4_K_M"
    # Triage was skipped; Gemma only ran once for final Tamil synthesis
    assert len(chat_prov.calls) == 1
    assert len(tool_prov.calls) == 1
    assert len(mcp.calls) == 1


def test_phase_d1_mutation_requests_refuse_deterministically_with_zero_llm_or_mcp_calls(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _FakeMcpClient()
    chat_prov = _StubProvider("gemma3:4b", lambda *_: pytest.fail("Should not call chat LLM"))
    tool_prov = _StubProvider("qwen3:4b-instruct-2507-q4_K_M", lambda *_: pytest.fail("Should not call tool LLM"))
    _patch_agent_d1(monkeypatch, chat_provider=chat_prov, tool_provider=tool_prov, mcp=mcp, d1_force=True)
    headers = _issue_user_token(client)

    for prompt in ("Add two biryanis to my cart", "Place my order"):
        resp = client.post("/api/v1/agent/chat", headers=headers, json={"message": prompt})
        assert resp.status_code == 200
        body = resp.json()
        assert body["actions"] == []
        assert "not enabled" in body["reply"].lower() or "read-only" in body["reply"].lower()
    assert len(chat_prov.calls) == 0
    assert len(tool_prov.calls) == 0
    assert len(mcp.calls) == 0


def test_phase_d1_fallback_toggle_restores_phase_d_legacy_dual_model_pipeline(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    call_log: List[str] = []
    mcp = _FakeMcpClient()

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        model = body["model"]
        tools = body.get("tools") or []
        sys_msg = body["messages"][0]["content"]
        call_log.append(f"{model}:tools={len(tools)}")
        if model == agent_settings.OLLAMA_TOOL_MODEL and tools:
            return httpx.Response(
                200,
                json={
                    "model": model,
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "tc_legacy",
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
        if "<untrusted_catalog_data>" in sys_msg:
            return httpx.Response(
                200,
                json={
                    "model": model,
                    "message": {
                        "role": "assistant",
                        "content": "Legacy Phase D Gemma synthesis: Namma Veg Kitchen (R001) in Bengaluru.",
                    },
                },
            )
        return httpx.Response(
            200,
            json={"model": model, "message": {"role": "assistant", "content": "[[NEEDS_MCP_LOOKUP]]"}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_C_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_FAST_PATH_ENABLED", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", mcp)
    monkeypatch.setattr(twiggy_agent, "_phase_d_registry", phase_d_registry)

    headers = _issue_user_token(client)
    health_off = client.get("/api/v1/agent/health", headers=headers)
    assert health_off.status_code == 200
    assert health_off.json()["phase_d1_fast_path_enabled"] is False

    resp = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find vegetarian restaurants in Bengaluru", "language": "en-IN"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == agent_settings.OLLAMA_CHAT_MODEL
    assert body["tool_model"] == agent_settings.OLLAMA_TOOL_MODEL
    assert len(mcp.calls) == 1
    assert f"{agent_settings.OLLAMA_CHAT_MODEL}:tools=0" in call_log
    assert any(entry.startswith(f"{agent_settings.OLLAMA_TOOL_MODEL}:tools=2") for entry in call_log)

    with SessionLocal() as db:
        msg = (
            db.query(AgentMessage)
            .filter(AgentMessage.conversation_id == body["conversation_id"], AgentMessage.role == "assistant")
            .one()
        )
        assert msg.metadata_json.get("fast_path") == "phase_d_legacy"


def test_phase_d1_streaming_safe_filter_and_cross_user_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _FakeMcpClient()

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        model = body["model"]
        tools = body.get("tools") or []
        if tools:
            return httpx.Response(
                200,
                json={
                    "model": model,
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "tc_stream",
                                "type": "function",
                                "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}},
                            }
                        ],
                    },
                },
            )
        lines = [
            json.dumps({"model": model, "message": {"role": "assistant", "content": "<think>secret</think>"}, "done": False}),
            json.dumps(
                {
                    "model": model,
                    "message": {"role": "assistant", "content": "Best veg option: Namma Veg Kitchen (R001)."},
                    "done": True,
                }
            ),
        ]
        return httpx.Response(200, text="\n".join(lines) + "\n")

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_C_TOOLS_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_FAST_PATH_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_SKIP_TRIAGE_ON_EXPLICIT_INTENT", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_STICKY_MODEL_ENABLED", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", mcp)
    monkeypatch.setattr(twiggy_agent, "_phase_d_registry", phase_d_registry)

    user_a = _issue_user_token(client)
    user_b = _issue_user_token(client)

    assert client.post("/api/v1/agent/chat", json={"message": "Hello"}).status_code == 401

    stream_resp = client.post(
        "/api/v1/agent/chat",
        headers=user_a,
        json={"message": "Find vegetarian restaurants in Bengaluru", "language": "en-IN", "stream": True},
    )
    assert stream_resp.status_code == 200
    events = _parse_sse_events(stream_resp.text)
    final_ev = next(e["data"] for e in events if e["event"] == "final")
    assert "secret" not in final_ev["reply"].lower()
    assert "<think>" not in final_ev["reply"].lower()
    assert "Namma Veg Kitchen" in final_ev["reply"]

    cross = client.get(f"/api/v1/agent/conversations/{final_ev['conversation_id']}", headers=user_b)
    assert cross.status_code == 404

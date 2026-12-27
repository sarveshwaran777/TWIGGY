from __future__ import annotations

import json
from typing import Any, Callable, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.ollama import OllamaProvider
from app.agent.providers.response_filter import SAFE_FILTER_FALLBACK, SafeBufferedStreamFilter
from app.config import settings
from app.main import app


@pytest.fixture()
def client():
    settings.SIMULATOR_ENABLED = False
    with TestClient(app) as c:
        yield c


def _issue_user_token(client: TestClient, city: str = "Bengaluru", diet: str = "veg") -> Dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": ["peanut"], "city": city, "budget": 500},
    )
    assert resp.status_code == 200
    tok = resp.json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def _make_provider_with_handler(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
    monkeypatch_agent: bool = True,
) -> OllamaProvider:
    provider = OllamaProvider(model="qwen3:4b", base_url="http://localhost:11434", timeout=180.0)
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(provider, "_get_client", lambda: mock_client)
    if monkeypatch_agent:
        monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
        monkeypatch.setattr(twiggy_agent, "_custom_primary", provider)
        monkeypatch.setattr(twiggy_agent, "_custom_fallback", None)
    return provider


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


def test_phase_c_authenticated_non_streaming_chat_and_no_mcp_tools(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    captured_payloads: List[Dict[str, Any]] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        captured_payloads.append(body)
        # Even if model hallucinates tool_calls, Phase C must NOT execute any MCP tools
        return httpx.Response(
            200,
            json={
                "model": "qwen3:4b",
                "message": {
                    "role": "assistant",
                    "content": "Welcome to Twiggy! Tell me what dish or cuisine you are craving in Bengaluru today.",
                    "tool_calls": [
                        {"function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}}}
                    ],
                },
                "prompt_eval_count": 42,
                "eval_count": 18,
                "total_duration": 850_000_000,
            },
        )

    _make_provider_with_handler(monkeypatch, _handler)
    headers = _issue_user_token(client)

    resp = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Hello Twiggy!"})
    assert resp.status_code == 200
    data = resp.json()
    assert "Welcome to Twiggy" in data["reply"]
    assert data["provider"] == "ollama:qwen3:4b"
    assert data["model"] == "qwen3:4b"
    assert data["streamed"] is False
    assert data["actions"] == []
    assert data["pending_actions"] == []
    assert data["cart"] is None

    assert len(captured_payloads) == 1
    sent = captured_payloads[0]
    assert sent["think"] is False
    assert sent["stream"] is False
    assert "tools" not in sent
    assert sent["options"]["num_predict"] == agent_settings.OLLAMA_CHAT_NUM_PREDICT
    assert "/no_think" in sent["messages"][0]["content"]


def test_phase_c_unauthenticated_and_input_validation_rejection(client: TestClient):
    r1 = client.post("/api/v1/agent/chat", json={"message": "Hi"})
    assert r1.status_code == 401

    r2 = client.post("/api/v1/agent/chat/stream", json={"message": "Hi"})
    assert r2.status_code == 401

    r3 = client.get("/api/v1/agent/conversations")
    assert r3.status_code == 401

    r4 = client.get("/api/v1/agent/conversations/nonexistent-id")
    assert r4.status_code == 401

    headers = _issue_user_token(client)
    # Blank / whitespace / overlong message validation
    assert client.post("/api/v1/agent/chat", headers=headers, json={"message": ""}).status_code == 422
    assert client.post("/api/v1/agent/chat", headers=headers, json={"message": "   \t\n "}).status_code == 422
    assert client.post("/api/v1/agent/chat", headers=headers, json={"message": "x" * 1501}).status_code == 422


def test_phase_c_cross_user_isolation_and_ownership(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    def _handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "Happy to help with veg dinner ideas!"}},
        )

    _make_provider_with_handler(monkeypatch, _handler)
    user_a = _issue_user_token(client, city="Bengaluru", diet="veg")
    user_b = _issue_user_token(client, city="Mumbai", diet="nonveg")

    r_a = client.post("/api/v1/agent/chat", headers=user_a, json={"message": "Suggest dinner"})
    assert r_a.status_code == 200
    conv_id = r_a.json()["conversation_id"]

    # User B cannot list, read, continue, stream, or delete User A's conversation
    assert all(c["id"] != conv_id for c in client.get("/api/v1/agent/conversations", headers=user_b).json())
    assert client.get(f"/api/v1/agent/conversations/{conv_id}", headers=user_b).status_code == 404
    assert client.delete(f"/api/v1/agent/conversations/{conv_id}", headers=user_b).status_code == 404
    assert (
        client.post(
            "/api/v1/agent/chat",
            headers=user_b,
            json={"conversation_id": conv_id, "message": "Hijack attempt"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/agent/chat",
            headers=user_b,
            json={"conversation_id": conv_id, "message": "Hijack stream", "stream": True},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/agent/chat/stream",
            headers=user_b,
            json={"conversation_id": conv_id, "message": "Hijack stream"},
        ).status_code
        == 404
    )

    # User A owns and can read & delete it
    detail_a = client.get(f"/api/v1/agent/conversations/{conv_id}", headers=user_a)
    assert detail_a.status_code == 200
    assert len(detail_a.json()["messages"]) == 2
    assert client.delete(f"/api/v1/agent/conversations/{conv_id}", headers=user_a).status_code == 200


def test_phase_c_conversation_persistence_sanitizes_and_never_stores_reasoning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    call_count = 0
    second_turn_messages: List[Dict[str, Any]] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        body = json.loads(req.content.decode("utf-8"))
        if call_count == 1:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "thinking": "PRIVATE CHAIN OF THOUGHT SHOULD NEVER PERSIST",
                        "content": "<think>Hidden planning</think>Hello! I can recommend South Indian veg spots in Bengaluru.",
                    },
                    "prompt_eval_count": 30,
                    "eval_count": 15,
                },
            )
        second_turn_messages.extend(body["messages"])
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "Masala dosa and idli are great light dinner options under ₹500.",
                }
            },
        )

    _make_provider_with_handler(monkeypatch, _handler)
    headers = _issue_user_token(client)

    t1 = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Hi there"})
    assert t1.status_code == 200
    d1 = t1.json()
    conv_id = d1["conversation_id"]
    assert d1["filtered_reasoning"] is True
    assert "Hidden planning" not in d1["reply"]
    assert "PRIVATE CHAIN OF THOUGHT" not in d1["reply"]

    t2 = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"conversation_id": conv_id, "message": "What do you suggest?"},
    )
    assert t2.status_code == 200
    history_blob = json.dumps(second_turn_messages)
    assert "Hidden planning" not in history_blob
    assert "PRIVATE CHAIN OF THOUGHT" not in history_blob
    assert "South Indian veg spots in Bengaluru" in history_blob

    conv_resp = client.get(f"/api/v1/agent/conversations/{conv_id}", headers=headers)
    assert conv_resp.status_code == 200
    msgs = conv_resp.json()["messages"]
    assert len(msgs) == 4
    first_assistant = msgs[1]
    assert first_assistant["role"] == "assistant"
    assert first_assistant["metadata"]["provider"] == "ollama:qwen3:4b"
    assert first_assistant["metadata"]["model"] == "qwen3:4b"
    assert first_assistant["metadata"]["filtered_reasoning"] is True
    stored_blob = json.dumps(conv_resp.json())
    assert "Hidden planning" not in stored_blob
    assert "PRIVATE CHAIN OF THOUGHT" not in stored_blob


@pytest.mark.parametrize(
    "exc_or_status",
    ["timeout", "connect_error", "model_404"],
)
def test_phase_c_provider_errors_and_disabled_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, exc_or_status: str
):
    def _handler(_req: httpx.Request) -> httpx.Response:
        if exc_or_status == "timeout":
            raise httpx.ReadTimeout("timed out reading ollama")
        if exc_or_status == "connect_error":
            raise httpx.ConnectError("connection refused to 127.0.0.1:11434")
        return httpx.Response(404, json={"error": "model 'qwen3:4b' not found"})

    _make_provider_with_handler(monkeypatch, _handler)
    headers = _issue_user_token(client)

    r_sync = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Find veg biryani"})
    assert r_sync.status_code == 503
    detail = r_sync.json()["detail"]
    assert "11434" not in detail
    assert "http://" not in detail.lower()
    # Must NOT fall back silently to LocalToolPlannerProvider recommendations
    assert "available" in detail.lower()

    with client.stream(
        "POST",
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find veg biryani", "stream": True},
    ) as r_stream:
        assert r_stream.status_code == 200
        events = _parse_sse_events("".join(r_stream.iter_text()))
    err_events = [e for e in events if e["event"] == "error"]
    assert len(err_events) == 1
    assert err_events[0]["data"]["status_code"] == 503
    assert "11434" not in json.dumps(err_events[0])


def test_phase_c_streaming_chat_both_endpoints_and_persistence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    chunks = [
        {"message": {"role": "assistant", "content": "Hello! I can help you explore great "}},
        {"message": {"role": "assistant", "content": "vegetarian South Indian restaurants across Bengaluru "}},
        {"message": {"role": "assistant", "content": "within your ₹500 budget whenever you're ready."}},
        {"done": True, "prompt_eval_count": 35, "eval_count": 24, "total_duration": 1_200_000_000},
    ]
    ndjson_body = "".join(json.dumps(c) + "\n" for c in chunks)

    def _handler(req: httpx.Request) -> httpx.Response:
        sent = json.loads(req.content.decode("utf-8"))
        assert sent["stream"] is True
        assert "tools" not in sent
        return httpx.Response(200, content=ndjson_body.encode("utf-8"), headers={"content-type": "application/x-ndjson"})

    _make_provider_with_handler(monkeypatch, _handler)
    headers = _issue_user_token(client)

    # Mode 1: POST /api/v1/agent/chat with stream=true
    with client.stream(
        "POST",
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Suggest veg dinner", "stream": True},
    ) as resp:
        assert resp.status_code == 200
        events = _parse_sse_events("".join(resp.iter_text()))

    names = [e["event"] for e in events]
    assert "status" in names
    assert "token" in names
    assert "voice_chunk" in names
    assert "final" in names

    token_text = "".join(e["data"]["delta"] for e in events if e["event"] == "token")
    final_data = [e["data"] for e in events if e["event"] == "final"][-1]
    assert final_data["streamed"] is True
    assert final_data["model"] == "qwen3:4b"
    assert final_data["actions"] == []
    assert token_text.strip() == final_data["reply"]
    assert "vegetarian South Indian" in final_data["reply"]

    # Mode 2: POST /api/v1/agent/chat/stream
    with client.stream(
        "POST",
        "/api/v1/agent/chat/stream",
        headers=headers,
        json={"message": "Follow up", "conversation_id": final_data["conversation_id"]},
    ) as resp2:
        assert resp2.status_code == 200
        events2 = _parse_sse_events("".join(resp2.iter_text()))
    assert any(e["event"] == "final" for e in events2)

    conv = client.get(f"/api/v1/agent/conversations/{final_data['conversation_id']}", headers=headers).json()
    assert len(conv["messages"]) == 4
    assert conv["messages"][1]["metadata"]["streamed"] is True


def test_phase_c_adversarial_streaming_reasoning_leakage_and_split_markers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # Direct unit test: SafeBufferedStreamFilter catches split markers + fails closed on unclosed reasoning
    f_split = SafeBufferedStreamFilter(hold_chars=64)
    out_split = (
        f_split.feed("<th")
        + f_split.feed("ink>Internal rule check")
        + f_split.feed(" should never appear</t")
        + f_split.feed("hink>Hello! Try masala dosa for a great ₹120 veg breakfast in Bengaluru today.")
        + f_split.flush()
    )
    assert "Internal rule check" not in out_split
    assert "<think>" not in out_split
    assert "masala dosa" in out_split
    assert f_split.had_filtered_reasoning is True

    f_unclosed = SafeBufferedStreamFilter(hold_chars=64)
    out_unclosed = (
        f_unclosed.feed("We are in ")
        + f_unclosed.feed("the role of Twiggy. According to ")
        + f_unclosed.feed("the rules we never output internal reasoning to users and must check /no_think.")
        + f_unclosed.flush()
    )
    assert out_unclosed == SAFE_FILTER_FALLBACK
    assert "According to" not in out_unclosed
    assert f_unclosed.failed_closed is True

    # End-to-end SSE test with Ollama template-omitted <think> split across NDJSON chunks
    leaked_then_clean = [
        {"message": {"role": "assistant", "content": "We are in the role of Twiggy. "}},
        {"message": {"role": "assistant", "content": "According to the rules, reply shortly.\n</th"}},
        {"message": {"role": "assistant", "content": "ink>\nHello! Try crispy masala dosa or idli vadas in Bengaluru tonight."}},
        {"done": True, "prompt_eval_count": 28, "eval_count": 30},
    ]
    ndjson_clean_after = "".join(json.dumps(c) + "\n" for c in leaked_then_clean)

    def _handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=ndjson_clean_after.encode("utf-8"))

    _make_provider_with_handler(monkeypatch, _handler)
    headers = _issue_user_token(client)

    with client.stream(
        "POST",
        "/api/v1/agent/chat/stream",
        headers=headers,
        json={"message": "Suggest veg breakfast"},
    ) as resp:
        assert resp.status_code == 200
        events = _parse_sse_events("".join(resp.iter_text()))

    emitted_tokens = "".join(e["data"]["delta"] for e in events if e["event"] == "token")
    final_data = [e["data"] for e in events if e["event"] == "final"][-1]
    assert "We are in the role" not in emitted_tokens
    assert "According to the rules" not in emitted_tokens
    assert "</think>" not in emitted_tokens
    assert "crispy masala dosa" in emitted_tokens
    assert final_data["filtered_reasoning"] is True

    # Persisted message must contain zero leaked reasoning
    conv = client.get(f"/api/v1/agent/conversations/{final_data['conversation_id']}", headers=headers).json()
    assert "We are in the role" not in json.dumps(conv)

    # End-to-end SSE fail-closed test when reasoning monologue never closes with </think>
    unclosed_monologue = [
        {"message": {"role": "assistant", "content": "Hmm, the user asked for spicy curry. "}},
        {"message": {"role": "assistant", "content": "Let me check the system prompt rules before replying..."}},
        {"done": True, "prompt_eval_count": 20, "eval_count": 22},
    ]
    ndjson_unclosed = "".join(json.dumps(c) + "\n" for c in unclosed_monologue)
    _make_provider_with_handler(monkeypatch, lambda _r: httpx.Response(200, content=ndjson_unclosed.encode("utf-8")))

    with client.stream(
        "POST",
        "/api/v1/agent/chat/stream",
        headers=headers,
        json={"message": "Suggest spicy curry"},
    ) as resp2:
        assert resp2.status_code == 200
        events2 = _parse_sse_events("".join(resp2.iter_text()))

    tokens2 = "".join(e["data"]["delta"] for e in events2 if e["event"] == "token")
    final2 = [e["data"] for e in events2 if e["event"] == "final"][-1]
    assert "Hmm, the user" not in tokens2
    assert "system prompt rules" not in tokens2
    assert final2["reply"] == SAFE_FILTER_FALLBACK
    assert final2["filtered_reasoning"] is True


def test_phase_c_malformed_ndjson_and_non_json_error_handling(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    headers = _issue_user_token(client)

    # Stream malformed NDJSON mid-stream
    broken_stream = '{"message":{"role":"assistant","content":"Hi "}}\n{not-json-at-all\n'
    _make_provider_with_handler(monkeypatch, lambda _r: httpx.Response(200, content=broken_stream.encode("utf-8")))

    with client.stream(
        "POST",
        "/api/v1/agent/chat/stream",
        headers=headers,
        json={"message": "Hello"},
    ) as r_stream:
        assert r_stream.status_code == 200
        events = _parse_sse_events("".join(r_stream.iter_text()))
    err_ev = [e for e in events if e["event"] == "error"]
    assert len(err_ev) == 1
    assert err_ev[0]["data"]["status_code"] == 502
    assert "malformed" in err_ev[0]["data"]["detail"].lower()

    # Non-streaming malformed JSON returns HTTP 502
    _make_provider_with_handler(monkeypatch, lambda _r: httpx.Response(200, content=b"<html>oops</html>"))
    r_sync = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Hello"})
    assert r_sync.status_code == 502


def test_phase_c_live_captured_qwen3_truncated_cot_never_leaks():
    from app.agent.providers.response_filter import sanitize_customer_response

    cold_leaked = (
        'Need 2 vegetarian dinner ideas under ₹500 (so total for two dishes? or per person? '
        'The query says "dinner ideas" so likely per person, but note: budget_inr=500 is the total).\n'
        "Also, must avoid peanuts.\n\nLet's think of two simple dishes"
    )
    warm_leaked = (
        "Let me recall the previous conversation.\n\nIn the last response, I suggested two options:\n"
        "1. Vegetable Biryani (₹350)\nNow, the user wants to know which is lighter.\nFirst, I need to"
    )
    warm_constraints_leaked = (
        "Need to reply with one light vegetarian dinner dish name and why in one sentence.\n\n"
        "Constraints:\n   - Must be light\n\nIdeas for light vegetarian dishes in Bengaluru:\n"
        "   - Masala Dosa\n\nLet's pick a dish that is light.\n\nAnother idea:"
    )

    for sample in (cold_leaked, warm_leaked, warm_constraints_leaked):
        clean, flags = sanitize_customer_response(sample)
        assert clean == SAFE_FILTER_FALLBACK
        assert flags["replaced_pure_monologue"] is True

        f = SafeBufferedStreamFilter(hold_chars=128)
        streamed = f.feed(sample[:45]) + f.feed(sample[45:]) + f.flush()
        assert streamed == SAFE_FILTER_FALLBACK
        assert f.failed_closed is True


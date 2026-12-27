from __future__ import annotations

import base64
import json
import sys
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import TwiggyAgentSettings, agent_settings
from app.agent.mcp_client import McpStreamableHttpClient
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.base import (
    ModelNotFoundError,
    ProviderBusyError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.agent.providers.gemini import GeminiProvider
from app.agent.registry import phase_d_registry
from app.config import settings
from app.database import SessionLocal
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
    settings.SIMULATOR_ENABLED = False
    with TestClient(app) as c:
        yield c


def _register_and_auth(client: TestClient, email: str, city: str = "Bengaluru", diet: str = "veg", allergens=None) -> dict[str, str]:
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


def test_agent_config_effective_provider_auto_and_explicit():
    s_default = TwiggyAgentSettings(AI_PROVIDER="ollama", GEMINI_API_KEY="")
    assert s_default.effective_ai_provider() == "ollama"

    s_auto_gemini = TwiggyAgentSettings(AI_PROVIDER="auto", GEMINI_API_KEY="test-placeholder-key")
    assert s_auto_gemini.effective_ai_provider() == "gemini"

    s_auto_ollama = TwiggyAgentSettings(AI_PROVIDER="auto", GEMINI_API_KEY="", OPENAI_API_KEY="")
    assert s_auto_ollama.effective_ai_provider() == "ollama"

    s_explicit = TwiggyAgentSettings(AI_PROVIDER="gemini", GEMINI_API_KEY="")
    assert s_explicit.effective_ai_provider() == "gemini"

    p = GeminiProvider(model="gemini-3.1-flash-lite-preview", api_key="AQ.TestClientVersionCheck1")
    client_v1beta = p._get_client(timeout_ms=5000)
    assert client_v1beta._api_client._http_options.api_version == "v1beta"


@pytest.mark.anyio
async def test_gemini_provider_fail_closed_and_thought_signature_roundtrip():
    empty_provider = GeminiProvider(model="gemini-3.1-flash-lite-preview", api_key="")
    with pytest.raises(ProviderUnavailableError, match="GEMINI_API_KEY is not configured"):
        await empty_provider.generate([{"role": "user", "content": "Hi"}], [])

    provider = GeminiProvider(model="gemini-3.1-flash-lite-preview", api_key="AQ.fake-secret-value-123456")
    captured_calls = []

    class FakeAioModels:
        async def get(self, model: str):
            return SimpleNamespace(name=f"models/{model}")

        async def generate_content(self, model: str, contents, config):
            captured_calls.append({"model": model, "contents": contents, "config": config})
            if len(captured_calls) == 1:
                return SimpleNamespace(
                    candidates=[
                        SimpleNamespace(
                            content=SimpleNamespace(
                                parts=[
                                    SimpleNamespace(thought=True, text="internal reasoning must not leak"),
                                    SimpleNamespace(
                                        thought=False,
                                        text=None,
                                        function_call=SimpleNamespace(
                                            name="search_restaurants",
                                            args={"city": "Bengaluru", "diet": "veg"},
                                        ),
                                        thought_signature=b"sig-bytes-1",
                                    ),
                                ]
                            )
                        )
                    ],
                    usage_metadata=SimpleNamespace(prompt_token_count=40, candidates_token_count=12),
                )
            return SimpleNamespace(
                candidates=[
                    SimpleNamespace(
                        content=SimpleNamespace(
                            parts=[
                                SimpleNamespace(thought=True, text="hidden draft"),
                                SimpleNamespace(thought=False, text="<think>secret</think>Found Udupi House in Bengaluru."),
                            ]
                        )
                    )
                ],
                usage_metadata=SimpleNamespace(prompt_token_count=55, candidates_token_count=18),
            )

        async def generate_content_stream(self, model: str, contents, config):
            async def _gen():
                yield SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(thought=True, text="drop")]))],
                    usage_metadata=None,
                )
                yield SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(thought=False, text="Hello from ")]))],
                    usage_metadata=None,
                )
                yield SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(thought=False, text="Gemini streaming!")]))],
                    usage_metadata=SimpleNamespace(prompt_token_count=20, candidates_token_count=6),
                )

            return _gen()

    fake_client = SimpleNamespace(aio=SimpleNamespace(models=FakeAioModels()))
    provider._client_cache[int(provider.timeout * 1000)] = fake_client
    provider._client_cache[3000] = fake_client

    hc = await provider.check_health()
    assert hc["gemini_available"] is True
    assert hc["model_available"] is True

    tools = phase_d_registry.schemas()
    res1 = await provider.generate(
        [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Find veg restaurants in Bengaluru"},
        ],
        tools,
    )
    assert "internal reasoning" not in res1["content"]
    assert len(res1["tool_calls"]) == 1
    assert res1["tool_calls"][0]["function"]["name"] == "search_restaurants"
    assert res1["tool_calls"][0]["thought_signature"] == base64.b64encode(b"sig-bytes-1").decode("ascii")

    res2 = await provider.generate(
        [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Find veg restaurants in Bengaluru"},
            {"role": "assistant", "content": "", "tool_calls": res1["tool_calls"]},
            {"role": "tool", "tool_name": "search_restaurants", "content": json.dumps({"restaurants": [{"id": "R001"}]})},
        ],
        tools,
    )
    assert res2["content"] == "Found Udupi House in Bengaluru."
    assert "secret" not in res2["content"]
    # Ensure thought_signature bytes were restored on the replayed model turn
    second_contents = captured_calls[1]["contents"]
    assert second_contents[1].role == "model"
    assert second_contents[1].parts[0].thought_signature == b"sig-bytes-1"

    events = [ev async for ev in provider.stream_generate([{"role": "user", "content": "Hi"}], [])]
    deltas = "".join(ev["delta"] for ev in events if ev["type"] == "token")
    assert deltas == "Hello from Gemini streaming!"
    assert "drop" not in deltas
    done_ev = [ev for ev in events if ev["type"] == "done"][-1]
    assert done_ev["filtered_reasoning"] is True


def test_gemini_error_mapping_and_secret_redaction():
    p = GeminiProvider(model="gemini-3.1-flash-lite-preview", api_key="AQ.TestRedaction00001")
    err_404 = p._map_exception(SimpleNamespace(code=404, __str__=lambda s: "model missing AQ.TestRedaction00001"), 15.0)
    assert isinstance(err_404, ModelNotFoundError)
    assert "AQ.TestRedaction" not in str(err_404)

    class _LeakExc(RuntimeError):
        code = 429

    err_429 = p._map_exception(_LeakExc("RESOURCE_EXHAUSTED for AQ.TestRedaction00001"), 15.0)
    assert isinstance(err_429, ProviderBusyError)
    assert "AQ.TestRedaction" not in str(err_429)

    class _TimeoutExc(RuntimeError):
        code = 504

    err_504 = p._map_exception(_TimeoutExc("DEADLINE_EXCEEDED"), 15.0)
    assert isinstance(err_504, ProviderTimeoutError)


def test_agent_health_and_phase_e_stream_with_gemini(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(agent_settings, "GEMINI_API_KEY", "AIzaFakeTestKey987654321")
    monkeypatch.setattr(agent_settings, "GEMINI_MODEL", "gemini-3.1-flash-lite-preview")
    monkeypatch.setattr(agent_settings, "GEMINI_TOOL_MODEL", "")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D1_FAST_PATH_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_D2_HARDENING_ENABLED", True)
    monkeypatch.setattr(agent_settings, "PHASE_E_CONTROLLED_CART_ENABLED", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d2_force", None)
    monkeypatch.setattr(twiggy_agent, "_phase_e_force", None)

    async def _fake_check_health(self):
        return {"gemini_available": True, "model_available": True, "configured": True, "latency_ms": 12.0}

    async def _fake_generate(self, messages, tools, num_predict=None, timeout_override=None):
        if tools:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "diet": "veg"}},
                        "thought_signature": base64.b64encode(b"sig-1").decode("ascii"),
                    }
                ],
                "filter_flags": {},
                "usage": {"prompt_eval_count": 30, "eval_count": 10, "estimated_cost_usd": 0.00001},
            }
        return {
            "role": "assistant",
            "content": "Here is Green Oasis in Bengaluru from verified catalog data.",
            "tool_calls": [],
            "filter_flags": {},
            "usage": {"prompt_eval_count": 60, "eval_count": 14, "estimated_cost_usd": 0.00001},
        }

    async def _fake_stream_generate(self, messages, tools, num_predict=None, safe_buffer=True, hold_chars=128, timeout_override=None):
        yield {"type": "token", "delta": "Here is Green Oasis "}
        yield {"type": "token", "delta": "in Bengaluru!"}
        yield {
            "type": "done",
            "usage": {"prompt_eval_count": 60, "eval_count": 10, "estimated_cost_usd": 0.00001},
            "saw_think": False,
            "filtered_reasoning": False,
            "failed_closed": False,
            "clean_text": "Here is Green Oasis in Bengaluru!",
        }

    monkeypatch.setattr(GeminiProvider, "check_health", _fake_check_health)
    monkeypatch.setattr(GeminiProvider, "generate", _fake_generate)
    monkeypatch.setattr(GeminiProvider, "stream_generate", _fake_stream_generate)

    def _mcp_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "service": "twiggy-genie-mcp-server"})
        body = json.loads(request.content.decode("utf-8"))
        method = body.get("method")
        if method == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"), "result": {"protocolVersion": "2024-11-05"}}, headers={"mcp-session-id": "s-gem-1"})
        if method == "tools/call":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body.get("id"),
                    "result": {
                        "structuredContent": {
                            "restaurants": [
                                {
                                    "id": "R001",
                                    "name": "Green Oasis",
                                    "city": "Bengaluru",
                                    "cuisine": "South Indian",
                                    "rating": 4.5,
                                    "eta_minutes": 24,
                                    "is_open": True,
                                }
                            ]
                        }
                    },
                },
            )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"), "result": {}})

    fake_mcp = McpStreamableHttpClient(mcp_url="http://127.0.0.1:8080/mcp", transport=httpx.MockTransport(_mcp_handler))
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", fake_mcp)
    with patch("app.routers.agent.mcp_client", fake_mcp):
        h = client.get("/api/v1/agent/health")
        assert h.status_code == 200
        hdata = h.json()
        assert hdata["status"] == "ok"
        assert hdata["ai_provider"] == "gemini"
        assert hdata["model"] == "gemini-3.1-flash-lite-preview"
        assert hdata["gemini_available"] is True
        assert "AIza" not in json.dumps(hdata)

        headers = _register_and_auth(client, "gem_e2e@twiggy.test")
        chat = client.post(
            "/api/v1/agent/chat",
            headers=headers,
            json={"message": "Find veg restaurants in Bengaluru", "stream": False},
        )
        assert chat.status_code == 200
        cdata = chat.json()
        assert "gemini" in cdata["provider"]
        assert "Green Oasis" in cdata["reply"]
        assert cdata["actions"][0]["tool"] == "search_restaurants"

        stream_resp = client.post(
            "/api/v1/agent/chat/stream",
            headers=headers,
            json={"message": "Show veg restaurants in Bengaluru", "stream": True},
        )
        assert stream_resp.status_code == 200
        assert "Here is Green Oasis in Bengaluru!" in stream_resp.text

        refusal = client.post(
            "/api/v1/agent/chat",
            headers=headers,
            json={"message": "Place my order now and pay", "stream": False},
        )
        assert refusal.status_code == 200
        assert "disabled until phase f" in refusal.json()["reply"].lower()


def test_agent_gemini_without_key_fails_closed_503(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(agent_settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", False)
    headers = _register_and_auth(client, "gem_nokey@twiggy.test")
    resp = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find veg restaurants in Bengaluru", "stream": False},
    )
    assert resp.status_code == 503
    assert "gemini_api_key" in resp.json()["detail"].lower()


@pytest.mark.anyio
async def test_deployment_loopback_guard_remote_ollama_auth_and_startup_health(monkeypatch: pytest.MonkeyPatch):
    from app.agent.health import collect_agent_health, run_startup_ai_health_check
    from app.agent.providers.ollama import OllamaProvider
    from app.agent.providers.openai import OpenAIResponsesProvider

    local_cfg = TwiggyAgentSettings(AI_PROVIDER="ollama", OLLAMA_BASE_URL="http://127.0.0.1:11434")
    assert local_cfg.is_ollama_loopback() is True
    assert local_cfg.is_production_ollama_loopback("development") is False
    assert local_cfg.is_production_ollama_loopback("production") is True

    remote_cfg = TwiggyAgentSettings(AI_PROVIDER="ollama", OLLAMA_BASE_URL="https://ollama.internal.example.com")
    assert remote_cfg.is_ollama_loopback() is False
    assert remote_cfg.is_production_ollama_loopback("production") is False

    rem_provider = OllamaProvider(base_url="https://ollama.internal.example.com", api_key="ollama-bearer-xyz")
    assert rem_provider._auth_headers() == {"Authorization": "Bearer ollama-bearer-xyz"}
    loc_provider = OllamaProvider(base_url="http://127.0.0.1:11434", api_key="")
    assert loc_provider._auth_headers() == {}

    openai_unconf = OpenAIResponsesProvider(api_key="")
    ohc = await openai_unconf.check_health()
    assert ohc["configured"] is False and ohc["model_available"] is False

    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "OLLAMA_BASE_URL", "http://127.0.0.1:11434")

    async def _down_health(self):
        return {"ollama_available": False, "model_available": False, "latency_ms": 2.0}

    monkeypatch.setattr(OllamaProvider, "check_health", _down_health)
    startup_report = await run_startup_ai_health_check(app_env="production")
    assert startup_report["status"] == "degraded"
    assert startup_report["misconfigured_loopback"] is True

    hc = await collect_agent_health(include_mcp=False, app_env="production")
    assert hc["misconfigured_loopback"] is True
    assert "loopback" in hc["config_warning"].lower()


def test_app_health_and_loopback_chat_503_in_production(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from app.agent.providers.ollama import OllamaProvider

    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert "ai_provider" in body
    assert "ai_startup" in body

    ready = client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert "ai_status" in ready.json()

    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(agent_settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setattr(agent_settings, "AI_FALLBACK_ENABLED", False)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", False)

    async def _conn_fail(self, *args, **kwargs):
        raise ProviderUnavailableError("Ollama service unavailable: ConnectError")

    monkeypatch.setattr(OllamaProvider, "generate", _conn_fail)
    headers = _register_and_auth(client, "loopback_prod@twiggy.test")
    chat = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Find veg restaurants in Bengaluru", "stream": False},
    )
    assert chat.status_code == 503
    assert "loopback" in chat.json()["detail"].lower()

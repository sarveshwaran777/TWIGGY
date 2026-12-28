from __future__ import annotations

import os
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.mcp_client import McpUnavailableError, mcp_client
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.gemini import GeminiProvider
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
    with TestClient(app) as c:
        yield c


def test_register_defaults_to_all_diet_and_switches_via_post_login_filter(client: TestClient):
    email = f"nodiet_{os.urandom(4).hex()}@example.com"
    # Registering without any 'diet' field succeeds cleanly with 'all' (no dietary lock before login)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Kavya Nair",
            "city": "Bengaluru",
            "address_line": "Indiranagar 100ft Road",
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert reg.json()["profile"]["diet"] == "all"

    # With diet='all', both veg (D0001) and nonveg (D0002) dishes in R001 pass diet check
    menu_all = client.get("/api/v1/restaurants/R001/menu", headers=headers).json()
    d0001 = next(d for d in menu_all if d["id"] == "D0001")
    d0002 = next(d for d in menu_all if d["id"] == "D0002")
    assert d0001["safety_status"] == "PASS"
    assert d0002["veg_type"] == "nonveg"
    assert d0002["safety_status"] == "PASS"

    # Search restaurants by dish name ('biryani') matches restaurants serving Biryani dishes
    search_biryani = client.get("/api/v1/restaurants", headers=headers, params={"search": "biryani", "limit": 120})
    assert search_biryani.status_code == 200
    assert len(search_biryani.json()) >= 5

    # After login, switch filter to 'veg' via PATCH /api/v1/profile -> D0002 becomes BLOCKED immediately
    sw_veg = client.patch("/api/v1/profile", headers=headers, json={"diet": "veg"})
    assert sw_veg.status_code == 200
    assert sw_veg.json()["diet"] == "veg"
    menu_veg = client.get("/api/v1/restaurants/R001/menu", headers=headers).json()
    assert next(d for d in menu_veg if d["id"] == "D0002")["safety_status"] == "BLOCKED"
    assert next(d for d in menu_veg if d["id"] == "D0001")["safety_status"] == "PASS"

    # Switch post-login filter to 'jain' -> D0001 (non-Jain) becomes BLOCKED, D0003 (Jain) stays PASS
    sw_jain = client.patch("/api/v1/profile", headers=headers, json={"diet": "jain"})
    assert sw_jain.status_code == 200
    menu_jain = client.get("/api/v1/restaurants/R001/menu", headers=headers).json()
    assert next(d for d in menu_jain if d["id"] == "D0001")["safety_status"] == "BLOCKED"
    assert next(d for d in menu_jain if d["id"] == "D0003")["safety_status"] == "PASS"


def test_chat_uses_seeded_dataset_directly_with_all_diet_even_when_mcp_offline(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    email = f"chatds_{os.urandom(4).hex()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Rohan Menon",
            "city": "Bengaluru",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}

    class FakeAioModels:
        async def generate_content(self, model: str, contents, config):
            # Trigger tool call on first pass; verify dataset_dish_matches arrives on synthesis pass
            txt = " ".join(
                getattr(p, "text", "") or ""
                for c in contents
                for p in (getattr(c, "parts", None) or [])
            )
            if "GROUNDING & SAFETY RULES" in (getattr(config, "system_instruction", "") or ""):
                assert "dataset_dish_matches" in txt or "Chaat Hub 1" in txt
                return SimpleNamespace(
                    candidates=[
                        SimpleNamespace(
                            content=SimpleNamespace(
                                parts=[
                                    SimpleNamespace(
                                        thought=False,
                                        text="From the seeded Bengaluru dataset, Chaat Hub 1 (R001) serves Mysore Masala Dosa (D0001, ₹343) and Chettinad Chicken (D0002, ₹286).",
                                    )
                                ]
                            )
                        )
                    ],
                    usage_metadata=SimpleNamespace(prompt_token_count=30, candidates_token_count=20),
                )
            return SimpleNamespace(
                candidates=[
                    SimpleNamespace(
                        content=SimpleNamespace(
                            parts=[
                                SimpleNamespace(
                                    thought=False,
                                    text=None,
                                    function_call=SimpleNamespace(
                                        name="search_restaurants",
                                        args={"city": "Bengaluru", "search": "biryani", "diet": "veg"},
                                    ),
                                )
                            ]
                        )
                    )
                ],
                usage_metadata=SimpleNamespace(prompt_token_count=20, candidates_token_count=10),
            )

    monkeypatch.setattr(agent_settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(agent_settings, "GEMINI_API_KEY", "AIzaFakeDatasetWorkflowKey123")
    monkeypatch.setattr(agent_settings, "PHASE_D_READ_ONLY_TOOLS_ENABLED", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(
        GeminiProvider,
        "_get_client",
        lambda self, timeout_ms: SimpleNamespace(aio=SimpleNamespace(models=FakeAioModels())),
    )

    # Simulate remote MCP temporarily unreachable -> real runtime falls back cleanly to verified seeded DB
    async def _down_mcp(*args, **kwargs):
        raise McpUnavailableError("MCP down during cold sleep")

    monkeypatch.setattr(mcp_client, "call_tool", _down_mcp)

    res = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": "Show me biryani options in Bengaluru under 500"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["actions"]
    assert body["actions"][0]["via"] == "db_verified"
    # Even though LLM tried diet='veg', user's post-login diet is 'all' -> diet filter stripped cleanly
    assert "diet" not in body["actions"][0]["arguments"]
    assert body["recommendations"]
    assert any(r["dish_id"].startswith("D") and r["restaurant_id"].startswith("R") for r in body["recommendations"])

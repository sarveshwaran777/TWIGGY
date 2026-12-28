from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.agent.config import agent_settings
from app.agent.mcp_client import McpStreamableHttpClient
from app.agent.orchestrator import twiggy_agent
from app.agent.providers.ollama import OllamaProvider
from app.agent.registry import ToolValidationError, phase_d_registry, phase_e_registry
from app.agent.services.approvals import create_cart_proposal
from app.config import settings
from app.database import SessionLocal
from app.innovations.allergy_shield import evaluate_dish_safety
from app.main import app
from app.models.agent import AgentActionProposal
from app.models.agents_mcp import AuditLog
from app.models.auth import User
from app.models.catalog import Dish, DishSafetyMetadata, Restaurant
from app.models.commerce import Cart, CartItem, Order
from app.seed.importer import run_seed
from app.services.cart_service import build_cart_response, get_or_create_active_cart


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
MCP_DIR = REPO_ROOT / "mcp-server"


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


def _issue_user_token(
    client: TestClient,
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: Optional[List[str]] = None,
    budget: int = 5000,
) -> Dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": ["peanut"] if allergens is None else allergens,
            "city": city,
            "budget": budget,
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


class _PhaseEMcpAdapter:
    """In-process MCP stub forwarding read-only search/menu/view_cart against live DB state via ASGITransport."""

    def __init__(self, _client: TestClient) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], token: str) -> Dict[str, Any]:
        self.calls.append({"tool": tool_name, "arguments": dict(arguments)})
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            if tool_name == "search_restaurants":
                params = {k: (",".join(v) if isinstance(v, list) else v) for k, v in arguments.items() if v is not None}
                r = await ac.get("/api/v1/restaurants", headers=headers, params=params)
                assert r.status_code == 200
                return {"restaurants": r.json(), "total": len(r.json())}
            if tool_name == "get_menu":
                rid = arguments["restaurant_id"]
                params = {
                    k: (",".join(v) if isinstance(v, list) else v)
                    for k, v in arguments.items()
                    if k != "restaurant_id" and v is not None
                }
                r = await ac.get(f"/api/v1/restaurants/{rid}/menu", headers=headers, params=params)
                assert r.status_code == 200
                return {"restaurant_id": rid, "dishes": r.json()}
            if tool_name == "view_cart":
                r = await ac.get("/api/v1/cart", headers=headers)
                assert r.status_code == 200
                return r.json()
        raise AssertionError(f"Phase E backend MUST NEVER call '{tool_name}' directly via MCP without confirmation")


def _enable_phase_e(monkeypatch: pytest.MonkeyPatch, mcp: Any) -> None:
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
    monkeypatch.setattr(agent_settings, "PHASE_E_CONTROLLED_CART_ENABLED", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d1_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d2_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_e_force", True)
    monkeypatch.setattr(twiggy_agent, "_phase_d_chat_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_tool_provider", None)
    monkeypatch.setattr(twiggy_agent, "_phase_d_mcp_client", mcp)
    monkeypatch.setattr(twiggy_agent, "_phase_d_registry", phase_d_registry)


def _pick_sample_dishes() -> Dict[str, Any]:
    with SessionLocal() as db:
        open_ids = [
            r.id
            for r in db.query(Restaurant)
            .filter(Restaurant.is_open == True, Restaurant.city == "Bengaluru")  # noqa: E712
            .order_by(Restaurant.rating.desc())
            .all()
        ]
        assert open_ids
        candidates = (
            db.query(Dish)
            .filter(Dish.restaurant_id.in_(open_ids), Dish.veg_type == "veg")
            .limit(200)
            .all()
        )
        pass_dish = next(
            (
                d
                for d in candidates
                if evaluate_dish_safety(db, d, user_diet="veg", user_allergens=["peanut"])["status"] == "PASS"
            ),
            None,
        )
        assert pass_dish is not None

        nonveg_dish = db.query(Dish).filter(Dish.veg_type == "nonveg").first()
        assert nonveg_dish is not None

        closed_rest = db.query(Restaurant).filter(Restaurant.is_open == False).first()  # noqa: E712
        closed_dish = db.query(Dish).filter(Dish.restaurant_id == closed_rest.id).first() if closed_rest else None

        return {
            "pass_dish_id": pass_dish.id,
            "pass_dish_name": pass_dish.name,
            "pass_dish_price": pass_dish.price,
            "pass_rest_id": pass_dish.restaurant_id,
            "nonveg_dish_id": nonveg_dish.id,
            "closed_dish_id": closed_dish.id if closed_dish else None,
        }


def test_phase_e_registry_authoritative_allowlist_blocks_orders_payments_and_raw_mutations():
    tool_names = [s["function"]["name"] for s in phase_e_registry.schemas()]
    assert tool_names == ["search_restaurants", "get_menu", "view_cart", "propose_cart_change"]

    # Phase D strictly 2-tool read-only registry stays untouched
    assert [s["function"]["name"] for s in phase_d_registry.schemas()] == ["search_restaurants", "get_menu"]

    # Orders, payments, checkout, and direct unconfirmed cart writes MUST be rejected deterministically
    for blocked in (
        "add_to_cart",
        "preview_order",
        "place_order",
        "cancel_order",
        "track_order",
        "prepare_checkout",
        "charge_payment",
    ):
        with pytest.raises(ToolValidationError):
            phase_e_registry.validate(blocked, {})

    with pytest.raises(ToolValidationError):
        phase_e_registry.validate("propose_cart_change", {"action": "add_to_cart", "quantity": 0})
    with pytest.raises(ToolValidationError):
        phase_e_registry.validate("propose_cart_change", {"action": "add_to_cart", "quantity": 99})
    with pytest.raises(ToolValidationError):
        phase_e_registry.validate("propose_cart_change", {"action": "place_order"})
    with pytest.raises(ToolValidationError):
        phase_e_registry.validate("view_cart", {"unexpected": True})


def test_phase_e_controlled_cart_lifecycle_add_view_update_remove_confirm_and_audits(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    samples = _pick_sample_dishes()
    mcp = _PhaseEMcpAdapter(client)
    planned_calls: List[tuple[str, Dict[str, Any]]] = []

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            tname, targs = planned_calls.pop(0)
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"id": "tc_e", "type": "function", "function": {"name": tname, "arguments": targs}}],
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {
                    "role": "assistant",
                    "content": "Pending confirmation summary prepared; please Confirm or Cancel before any cart change occurs.",
                },
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)
    headers = _issue_user_token(client, city="Bengaluru", diet="veg", allergens=["peanut"])

    # Health check reflects Phase E controlled cart flag cleanly
    hc = client.get("/api/v1/agent/health", headers=headers)
    assert hc.status_code == 200
    assert hc.json()["phase_e_controlled_cart_enabled"] is True
    assert hc.json()["mcp"]["controlled_cart_tools"] == ["propose_cart_change"]

    # Step 1: Propose add_to_cart (qty=2) -> MUST NOT mutate cart until confirmed
    planned_calls.append(
        ("propose_cart_change", {"action": "add_to_cart", "dish_id": samples["pass_dish_id"], "quantity": 2})
    )
    r_add = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Add 2 {samples['pass_dish_id']} to my cart", "language": "en-IN"},
    )
    assert r_add.status_code == 200
    b_add = r_add.json()
    assert len(b_add["pending_actions"]) == 1
    prop_add = b_add["pending_actions"][0]
    assert prop_add["action"] == "add_to_cart"
    assert prop_add["status"] == "PENDING"
    assert prop_add["preview_summary"]["quantity"] == 2
    assert prop_add["preview_summary"]["unit_price"] == samples["pass_dish_price"]
    assert prop_add["preview_summary"]["estimated_line_total"] == samples["pass_dish_price"] * 2
    assert prop_add["preview_summary"]["safety_status"] == "PASS"

    # Cart still empty before customer confirmation
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 0

    # Confirm Step 1 -> adds 2 items cleanly
    c1 = client.post(f"/api/v1/agent/actions/{prop_add['proposal_id']}/confirm", headers=headers)
    assert c1.status_code == 200
    assert c1.json()["status"] == "EXECUTED"
    assert c1.json()["cart"]["item_count"] == 2
    cart_item_id = c1.json()["cart"]["items"][0]["id"]

    # Step 2: view_cart executed read-only via MCP
    planned_calls.append(("view_cart", {}))
    r_view = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"conversation_id": b_add["conversation_id"], "message": "Show my cart", "language": "en-IN"},
    )
    assert r_view.status_code == 200
    b_view = r_view.json()
    assert b_view["cart"]["item_count"] == 2
    assert b_view["cart"]["cross_contamination_status"] == "UNKNOWN"
    assert any(c["tool"] == "view_cart" for c in mcp.calls)

    # Step 3: Propose update quantity to 4 even if LLM emits hallucinated CI001/D001 placeholder IDs
    planned_calls.append(
        (
            "propose_cart_change",
            {
                "action": "update_cart_item",
                "cart_item_id": "CI001",
                "dish_id": "D001",
                "dish_name": samples["pass_dish_name"],
                "quantity": 4,
            },
        )
    )
    r_upd = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={
            "conversation_id": b_add["conversation_id"],
            "message": f"Update {samples['pass_dish_name']} quantity to 4 in my cart",
            "language": "en-IN",
        },
    )
    assert r_upd.status_code == 200
    prop_upd = r_upd.json()["pending_actions"][0]
    assert prop_upd["action"] == "update_cart_item"
    assert prop_upd["preview_summary"]["old_quantity"] == 2
    assert prop_upd["preview_summary"]["new_quantity"] == 4
    # Before confirmation, quantity remains 2
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 2

    c2 = client.post(f"/api/v1/agent/actions/{prop_upd['proposal_id']}/confirm", headers=headers)
    assert c2.status_code == 200
    assert c2.json()["cart"]["item_count"] == 4

    # Step 4: Propose remove -> Cancel leaves qty=4 -> fresh remove + Confirm clears cart!
    planned_calls.append(("propose_cart_change", {"action": "remove_cart_item", "dish_name": samples["pass_dish_name"]}))
    r_rem_cancel = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"conversation_id": b_add["conversation_id"], "message": "Remove it from my cart", "language": "en-IN"},
    )
    prop_rem1 = r_rem_cancel.json()["pending_actions"][0]
    res_cancel = client.post(f"/api/v1/agent/actions/{prop_rem1['proposal_id']}/cancel", headers=headers)
    assert res_cancel.status_code == 200
    assert res_cancel.json()["status"] == "CANCELLED"
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 4

    planned_calls.append(("propose_cart_change", {"action": "remove_cart_item", "cart_item_id": cart_item_id}))
    r_rem = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"conversation_id": b_add["conversation_id"], "message": "Remove from my cart", "language": "en-IN"},
    )
    prop_rem2 = r_rem.json()["pending_actions"][0]
    c3 = client.post(f"/api/v1/agent/actions/{prop_rem2['proposal_id']}/confirm", headers=headers)
    assert c3.status_code == 200
    assert c3.json()["cart"]["item_count"] == 0

    with SessionLocal() as db:
        actions_logged = {row.action for row in db.query(AuditLog).all()}
        assert {"agent_proposal_created", "agent_proposal_confirmed", "agent_proposal_cancelled", "cart_add_item", "cart_update_item", "cart_remove_item"} <= actions_logged


def test_phase_e_allergy_shield_closed_restaurant_price_drift_and_ownership_guards(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    samples = _pick_sample_dishes()
    mcp = _PhaseEMcpAdapter(client)
    planned_dish = {"id": samples["nonveg_dish_id"]}

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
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
                                "id": "tc_blk",
                                "type": "function",
                                "function": {
                                    "name": "propose_cart_change",
                                    "arguments": {"action": "add_to_cart", "dish_id": planned_dish["id"], "quantity": 1},
                                },
                            }
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={"model": body["model"], "message": {"role": "assistant", "content": "Safety check prevented adding this dish to your cart."}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)
    user_a = _issue_user_token(client, diet="veg", allergens=["peanut"])
    user_b = _issue_user_token(client, diet="nonveg", allergens=[])

    # 1. Dietary BLOCKED dish (nonveg dish for veg user) -> proposal creation rejected, 0 pending_actions
    r_nv = client.post(
        "/api/v1/agent/chat",
        headers=user_a,
        json={"message": f"Add {samples['nonveg_dish_id']} to my cart", "language": "en-IN"},
    )
    assert r_nv.status_code == 200
    assert r_nv.json()["pending_actions"] == []
    assert r_nv.json()["actions"][0]["status"] == "blocked_safety"

    # 2. Allergy Shield UNKNOWN dish (no ingredients, empty allergens[]) -> strictly rejected for allergic user (PASS-only!)
    with SessionLocal() as db:
        open_veg = db.get(Dish, samples["pass_dish_id"])
        meta = db.get(DishSafetyMetadata, open_veg.id)
        orig_ing_flag = meta.ingredient_evidence_available
        orig_algs = list(open_veg.allergens or [])
        open_veg.allergens = []
        meta.ingredient_evidence_available = False
        db.commit()

    try:
        planned_dish["id"] = samples["pass_dish_id"]
        r_unk = client.post(
            "/api/v1/agent/chat",
            headers=user_a,
            json={"message": f"Add {samples['pass_dish_id']} to my cart", "language": "en-IN"},
        )
        assert r_unk.status_code == 200
        assert r_unk.json()["pending_actions"] == []
        assert r_unk.json()["actions"][0]["status"] == "blocked_safety"
    finally:
        with SessionLocal() as db:
            d = db.get(Dish, samples["pass_dish_id"])
            m = db.get(DishSafetyMetadata, samples["pass_dish_id"])
            d.allergens = orig_algs
            m.ingredient_evidence_available = orig_ing_flag
            db.commit()

    # 3. Closed restaurant dish -> rejected (409), zero proposal
    if samples["closed_dish_id"]:
        planned_dish["id"] = samples["closed_dish_id"]
        r_closed = client.post(
            "/api/v1/agent/chat",
            headers=user_b,
            json={"message": f"Add {samples['closed_dish_id']} to my cart", "language": "en-IN"},
        )
        assert r_closed.status_code == 200
        assert r_closed.json()["pending_actions"] == []
        assert r_closed.json()["actions"][0]["status"] == "rejected"

    # 4. Cross-user ownership: User B CANNOT confirm User A's proposal OR propose updating User A's cart item
    planned_dish["id"] = samples["pass_dish_id"]
    r_ok = client.post(
        "/api/v1/agent/chat",
        headers=user_a,
        json={"message": f"Add {samples['pass_dish_id']} to my cart", "language": "en-IN"},
    )
    prop_a = r_ok.json()["pending_actions"][0]
    assert client.post(f"/api/v1/agent/actions/{prop_a['proposal_id']}/confirm", headers=user_b).status_code == 403

    # Confirm User A's proposal, then verify price drift & closure on update_cart_item proposal!
    assert client.post(f"/api/v1/agent/actions/{prop_a['proposal_id']}/confirm", headers=user_a).status_code == 200
    a_item_id = client.get("/api/v1/cart", headers=user_a).json()["items"][0]["id"]

    with SessionLocal() as db:
        u_b_row = db.query(User).filter(User.id == client.get("/api/v1/profile", headers=user_b).json()["user_id"]).one()
        u_a_row = db.query(User).filter(User.id == client.get("/api/v1/profile", headers=user_a).json()["user_id"]).one()
        with pytest.raises(Exception):
            create_cart_proposal(db, u_b_row, "update_cart_item", {"cart_item_id": a_item_id, "quantity": 5})

        prop_upd = create_cart_proposal(db, u_a_row, "update_cart_item", {"cart_item_id": a_item_id, "quantity": 3})
        d = db.get(Dish, samples["pass_dish_id"])
        orig_p = d.price
        d.price = orig_p + 25
        db.commit()

    try:
        drift_resp = client.post(f"/api/v1/agent/actions/{prop_upd['proposal_id']}/confirm", headers=user_a)
        assert drift_resp.status_code == 409
    finally:
        with SessionLocal() as db:
            d = db.get(Dish, samples["pass_dish_id"])
            d.price = orig_p
            db.commit()

    assert client.get("/api/v1/cart", headers=user_a).json()["item_count"] == 1


def test_phase_e_strictly_blocks_orders_and_payments_and_streams_pending_actions(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    samples = _pick_sample_dishes()
    mcp = _PhaseEMcpAdapter(client)
    call_mode = {"tool": "place_order"}
    llm_calls = {"tools": 0, "plain": 0}

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            llm_calls["tools"] += 1
            if call_mode["tool"] == "propose_cart_change":
                return httpx.Response(
                    200,
                    json={
                        "model": body["model"],
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "tc_stream_e",
                                    "type": "function",
                                    "function": {
                                        "name": "propose_cart_change",
                                        "arguments": {"action": "add_to_cart", "dish_id": samples["pass_dish_id"], "quantity": 1},
                                    },
                                }
                            ],
                        },
                    },
                )
            # Even if LLM attempts place_order / preview_order / add_to_cart directly, backend MUST reject it
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"id": "tc_bad", "type": "function", "function": {"name": call_mode["tool"], "arguments": {}}}],
                    },
                },
            )
        llm_calls["plain"] += 1
        return httpx.Response(
            200,
            json={"model": body["model"], "message": {"role": "assistant", "content": "Please review and confirm your pending cart proposal."}},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)
    headers = _issue_user_token(client, diet="veg", allergens=["peanut"])
    uid = client.get("/api/v1/profile", headers=headers).json()["user_id"]

    # 1. Deterministic backend-only checkout flow: zero LLM/MCP calls, never mutates until explicit approval
    r_preview_empty = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Preview my order."})
    assert r_preview_empty.status_code == 200
    pe = r_preview_empty.json()
    assert "empty" in pe["reply"].lower()
    assert pe["checkout_preview"] is None
    assert pe["pending_actions"] == []
    assert pe["actions"][0]["tool"] == "order_preview"
    assert pe["actions"][0]["status"] == "empty_cart"

    add_item = client.post("/api/v1/cart/items", headers=headers, json={"dish_id": samples["pass_dish_id"], "quantity": 1})
    assert add_item.status_code == 200, add_item.text
    expected_total = add_item.json()["total_amount"]
    assert expected_total <= 5000

    r_preview = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Preview my order."})
    assert r_preview.status_code == 200
    pv = r_preview.json()
    assert pv["checkout_preview"] is not None
    assert pv["checkout_preview"]["confirmation_id"].startswith("cnf_")
    assert pv["checkout_preview"]["total_amount"] == expected_total
    assert pv["pending_actions"] == []
    assert pv["actions"][0]["tool"] == "order_preview"
    assert pv["actions"][0]["status"] == "ok"
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 1

    r_place = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Place my order."})
    assert r_place.status_code == 200
    pl = r_place.json()
    assert len(pl["pending_actions"]) == 1
    checkout_prop = pl["pending_actions"][0]
    assert checkout_prop["action"] == "place_order"
    assert checkout_prop["status"] == "PENDING"
    assert checkout_prop["preview_summary"]["total_amount"] == expected_total
    assert pl["checkout_preview"]["total_amount"] == expected_total
    assert pl["actions"][0]["tool"] == "propose_checkout"
    assert pl["actions"][0]["status"] == "confirmation_required"
    # Still not placed before explicit approval
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 1
    with SessionLocal() as db:
        assert db.query(Order).filter(Order.user_id == uid).count() == 0

    # Cancel and payment collection remain disabled deterministically
    for blocked_prompt in ("Cancel my order.", "Pay now with UPI."):
        r = client.post("/api/v1/agent/chat", headers=headers, json={"message": blocked_prompt})
        assert r.status_code == 200
        assert "phase f" in r.json()["reply"].lower() or "disabled" in r.json()["reply"].lower()
        assert r.json()["actions"] == []
        assert r.json()["pending_actions"] == []

    # Deterministic checkout must not have touched the LLM or MCP at all
    assert llm_calls == {"tools": 0, "plain": 0}
    assert mcp.calls == []

    # Explicit confirmation executes the backend place_order action exactly once
    conf = client.post(f"/api/v1/agent/actions/{checkout_prop['proposal_id']}/confirm", headers=headers)
    assert conf.status_code == 200, conf.text
    conf_data = conf.json()
    assert conf_data["status"] == "EXECUTED"
    order_id = conf_data["result"]["order_id"]
    assert client.get(f"/api/v1/orders/{order_id}", headers=headers).status_code == 200
    assert client.post(f"/api/v1/agent/actions/{checkout_prop['proposal_id']}/confirm", headers=headers).status_code == 409
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 0
    with SessionLocal() as db:
        assert db.query(Order).filter(Order.user_id == uid).count() == 1

    # 2. Authoritative backend rejection even if LLM tries calling place_order / add_to_cart directly
    for forbidden_tool in ("place_order", "preview_order", "cancel_order", "add_to_cart"):
        call_mode["tool"] = forbidden_tool
        r_tool = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Find veg dishes in Bengaluru"})
        assert r_tool.status_code == 200
        assert any(a["status"] == "rejected" for a in r_tool.json()["actions"])
    assert mcp.calls == []

    # 3. Streaming SSE delivers pending_actions without modifying cart
    call_mode["tool"] = "propose_cart_change"
    r_sse = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Add 1 {samples['pass_dish_id']} to my cart", "stream": True},
    )
    assert r_sse.status_code == 200
    events = _parse_sse_events(r_sse.text)
    final_ev = next(e["data"] for e in events if e["event"] == "final")
    assert len(final_ev["pending_actions"]) == 1
    assert final_ev["pending_actions"][0]["action"] == "add_to_cart"
    assert client.get("/api/v1/cart", headers=headers).json()["item_count"] == 0
    assert mcp.calls == []



@pytest.mark.asyncio
async def test_phase_e_real_multiprocess_mcp_view_cart_and_confirmation_sync():
    samples = _pick_sample_dishes()

    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    def _wait_ok(url: str, timeout_s: float = 20.0) -> None:
        deadline = time.perf_counter() + timeout_s
        with httpx.Client(trust_env=False, timeout=1.5) as hc:
            while time.perf_counter() < deadline:
                try:
                    if hc.get(url).status_code == 200:
                        return
                except Exception:
                    pass
                time.sleep(0.2)
        raise RuntimeError(f"Service did not start in time: {url}")

    b_port = _free_port()
    m_port = _free_port()
    backend_url = f"http://127.0.0.1:{b_port}"
    mcp_base = f"http://127.0.0.1:{m_port}"

    b_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(b_port)],
        cwd=str(BACKEND_DIR),
        env={**dict(os.environ), "SIMULATOR_ENABLED": "false", "MCP_SERVER_URL": f"{mcp_base}/mcp"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    m_proc = subprocess.Popen(
        ["node", "dist/index.js"],
        cwd=str(MCP_DIR),
        env={**dict(os.environ), "PORT": str(m_port), "MCP_HOST": "127.0.0.1", "BACKEND_URL": backend_url},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    real_mcp = McpStreamableHttpClient(mcp_url=f"{mcp_base}/mcp", client_name="phase-e-real-mcp")
    try:
        _wait_ok(f"{backend_url}/api/health", 25.0)
        _wait_ok(f"{mcp_base}/health", 15.0)

        with httpx.Client(trust_env=False, timeout=15.0) as hc:
            tok_a = hc.post(
                f"{backend_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 5000},
            ).json()["token"]
            tok_b = hc.post(
                f"{backend_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 5000},
            ).json()["token"]
            uid_a = hc.get(f"{backend_url}/api/v1/profile", headers={"Authorization": f"Bearer {tok_a}"}).json()["user_id"]

        # Create + confirm add_to_cart proposal for User A cleanly against DB, then read via REAL TS MCP view_cart!
        with SessionLocal() as db:
            u_a = db.get(User, uid_a)
            assert u_a is not None
            prop = create_cart_proposal(
                db, u_a, "add_to_cart", {"dish_id": samples["pass_dish_id"], "quantity": 2}
            )

        with httpx.Client(trust_env=False, timeout=10.0) as hc:
            conf = hc.post(
                f"{backend_url}/api/v1/agent/actions/{prop['proposal_id']}/confirm",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert conf.status_code == 200

        # Real TypeScript MCP view_cart for User A shows 2x dish; User B remains isolated (0 items)
        vc_a = await phase_e_registry.execute("view_cart", {}, auth_token=tok_a, client=real_mcp)
        vc_b = await phase_e_registry.execute("view_cart", {}, auth_token=tok_b, client=real_mcp)
        assert vc_a["cart"]["item_count"] == 2
        assert vc_a["cart"]["items"][0]["dish_id"] == samples["pass_dish_id"]
        assert vc_b["cart"]["item_count"] == 0

        # Verify safe_only=True via real MCP returns strictly PASS dishes
        gm = await phase_e_registry.execute(
            "get_menu",
            {"restaurant_id": samples["pass_rest_id"], "diet": "veg", "exclude_allergens": ["peanut"], "safe_only": True},
            auth_token=tok_a,
            client=real_mcp,
        )
        assert all(d["safety_status"] == "PASS" for d in gm["dishes"])
    finally:
        await real_mcp.aclose()
        m_proc.terminate()
        b_proc.terminate()
        for p in (m_proc, b_proc):
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()



def test_phase_e_view_cart_then_remove_chaining_and_no_fabrication_guard(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    samples = _pick_sample_dishes()
    mcp = _PhaseEMcpAdapter(client)
    call_sequence: List[Any] = []

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        if body.get("tools"):
            next_call = call_sequence.pop(0)
            if next_call is None:
                return httpx.Response(200, json={"model": body["model"], "message": {"role": "assistant", "content": ""}})
            tname, targs = next_call
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"id": f"tc_{tname}", "type": "function", "function": {"name": tname, "arguments": targs}}],
                    },
                },
            )
        # Simulate synthesis hallucinating removal when no proposal ran vs truthful summary
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {"role": "assistant", "content": "I have processed the removal from your cart."},
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)
    headers = _issue_user_token(client, diet="veg", allergens=["peanut"])

    # Seed 1 item via proposal + confirm
    uid = client.get("/api/v1/profile", headers=headers).json()["user_id"]
    with SessionLocal() as db:
        u = db.get(User, uid)
        prop = create_cart_proposal(db, u, "add_to_cart", {"dish_id": samples["pass_dish_id"], "quantity": 1})
    assert client.post(f"/api/v1/agent/actions/{prop['proposal_id']}/confirm", headers=headers).status_code == 200

    # Case A: Model checks view_cart on turn 1, then calls propose_cart_change on turn 2 -> MUST NOT stop prematurely!
    call_sequence.extend(
        [
            ("view_cart", {}),
            ("propose_cart_change", {"action": "remove_cart_item", "dish_name": samples["pass_dish_name"]}),
        ]
    )
    r_chain = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Remove {samples['pass_dish_name']} from my cart.", "language": "en-IN"},
    )
    assert r_chain.status_code == 200
    b_chain = r_chain.json()
    assert [a["tool"] for a in b_chain["actions"]] == ["view_cart", "propose_cart_change"]
    assert len(b_chain["pending_actions"]) == 1
    assert b_chain["pending_actions"][0]["action"] == "remove_cart_item"

    # Case B: Anti-fabrication guard blocks hallucinated "I have processed the removal" when retry also yields no proposal
    call_sequence.extend([("view_cart", {}), None, None])
    r_nofab = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Remove {samples['pass_dish_name']} from my cart.", "language": "en-IN"},
    )
    assert r_nofab.status_code == 200
    b_nofab = r_nofab.json()
    assert b_nofab["pending_actions"] == []
    assert "i have processed the removal" not in b_nofab["reply"].lower()
    assert "no cart change proposal was executed" in b_nofab["reply"].lower()

    # Case C: Retry nudge recovers when Turn 2 omits tool call after view_cart, and Turn 3 emits propose_cart_change
    call_sequence.extend(
        [
            ("view_cart", {}),
            None,
            ("propose_cart_change", {"action": "remove_cart_item", "dish_name": samples["pass_dish_name"]}),
        ]
    )
    r_retry = client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json={"message": f"Remove {samples['pass_dish_name']} from my cart.", "language": "en-IN"},
    )
    assert r_retry.status_code == 200
    b_retry = r_retry.json()
    assert [a["tool"] for a in b_retry["actions"]] == ["view_cart", "propose_cart_change"]
    assert len(b_retry["pending_actions"]) == 1
    assert b_retry["pending_actions"][0]["action"] == "remove_cart_item"


def test_phase_e_budget_blocks_proposals_confirm_and_checkout_with_audit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    samples = _pick_sample_dishes()
    dish_id = samples["pass_dish_id"]
    mcp = _PhaseEMcpAdapter(client)
    llm_calls = {"count": 0}

    def _mock_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        body = json.loads(req.content.decode("utf-8"))
        llm_calls["count"] += 1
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
                                "id": "tc_budget",
                                "type": "function",
                                "function": {
                                    "name": "propose_cart_change",
                                    "arguments": {"action": "add_to_cart", "dish_id": dish_id, "quantity": 1},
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
                "message": {"role": "assistant", "content": "The requested cart change was blocked by your budget."},
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)

    # 1. Low budget: proposal creation is rejected BEFORE any DB mutation (blocked_budget + audit)
    low_headers = _issue_user_token(client, budget=50)
    low_uid = client.get("/api/v1/profile", headers=low_headers).json()["user_id"]
    r_low = client.post(
        "/api/v1/agent/chat",
        headers=low_headers,
        json={"message": f"Add 1 {dish_id} to my cart", "language": "en-IN"},
    )
    assert r_low.status_code == 200
    b_low = r_low.json()
    assert b_low["pending_actions"] == []
    assert b_low["actions"][0]["status"] == "blocked_budget"
    assert "BUDGET_EXCEEDED" in b_low["actions"][0]["detail"]
    assert client.get("/api/v1/cart", headers=low_headers).json()["item_count"] == 0
    with SessionLocal() as db:
        low_logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == low_uid, AuditLog.action == "agent_proposal_budget_blocked")
            .all()
        )
        assert len(low_logs) == 1
        assert low_logs[0].outcome == "blocked"
        assert low_logs[0].details_json["stage"] == "proposal_add_to_cart"
        assert low_logs[0].details_json["budget"] == 50
        assert low_logs[0].details_json["projected_total"] > 50

    # 2. Update proposal creation is budget-checked before mutation
    upd_headers = _issue_user_token(client, budget=5000)
    upd_uid = client.get("/api/v1/profile", headers=upd_headers).json()["user_id"]
    assert client.post("/api/v1/cart/items", headers=upd_headers, json={"dish_id": dish_id, "quantity": 1}).status_code == 200
    upd_item = client.get("/api/v1/cart", headers=upd_headers).json()["items"][0]["id"]
    assert client.patch("/api/v1/profile", headers=upd_headers, json={"default_budget": 400}).status_code == 200
    with SessionLocal() as db:
        u_upd = db.get(User, upd_uid)
        with pytest.raises(HTTPException) as exc_info:
            create_cart_proposal(db, u_upd, "update_cart_item", {"cart_item_id": upd_item, "quantity": 2})
        assert exc_info.value.status_code == 422
        assert str(exc_info.value.detail).startswith("BUDGET_EXCEEDED:")
        upd_logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == upd_uid, AuditLog.action == "agent_proposal_budget_blocked")
            .all()
        )
        assert len(upd_logs) == 1
        assert upd_logs[0].details_json["stage"] == "proposal_update_cart_item"
    assert client.get("/api/v1/cart", headers=upd_headers).json()["items"][0]["quantity"] == 1

    # 3. Confirm-time budget block: proposal created while affordable, budget lowered before confirm
    conf_headers = _issue_user_token(client, budget=5000)
    conf_uid = client.get("/api/v1/profile", headers=conf_headers).json()["user_id"]
    with SessionLocal() as db:
        u_conf = db.get(User, conf_uid)
        prop_conf = create_cart_proposal(db, u_conf, "add_to_cart", {"dish_id": dish_id, "quantity": 1})
    assert client.patch("/api/v1/profile", headers=conf_headers, json={"default_budget": 50}).status_code == 200
    r_confirm = client.post(f"/api/v1/agent/actions/{prop_conf['proposal_id']}/confirm", headers=conf_headers)
    assert r_confirm.status_code == 422
    assert r_confirm.json()["detail"].startswith("BUDGET_EXCEEDED:")
    assert client.get("/api/v1/cart", headers=conf_headers).json()["item_count"] == 0
    with SessionLocal() as db:
        prop_row = db.get(AgentActionProposal, prop_conf["proposal_id"])
        assert prop_row.status == "FAILED"
        conf_logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == conf_uid, AuditLog.action == "agent_proposal_budget_blocked")
            .all()
        )
        assert len(conf_logs) == 1
        assert conf_logs[0].details_json["stage"] == "proposal_confirm_add_to_cart"

    # 4. Deterministic checkout preview/place hard-blocks on budget with zero LLM/MCP calls
    chk_headers = _issue_user_token(client, budget=5000)
    chk_uid = client.get("/api/v1/profile", headers=chk_headers).json()["user_id"]
    add = client.post("/api/v1/cart/items", headers=chk_headers, json={"dish_id": dish_id, "quantity": 1})
    assert add.status_code == 200, add.text
    expected_total = add.json()["total_amount"]
    assert client.patch("/api/v1/profile", headers=chk_headers, json={"default_budget": 100}).status_code == 200
    llm_before = dict(llm_calls)
    mcp_before = list(mcp.calls)

    for prompt, label in (("Preview my order.", "order_preview"), ("Place my order.", "place_order_proposal")):
        r_chk = client.post("/api/v1/agent/chat", headers=chk_headers, json={"message": prompt})
        assert r_chk.status_code == 200
        b_chk = r_chk.json()
        assert "BUDGET_EXCEEDED" in b_chk["reply"]
        assert b_chk["checkout_preview"] is None
        assert b_chk["pending_actions"] == []
        assert b_chk["actions"][0]["tool"] == label
        assert b_chk["actions"][0]["status"] == "blocked_budget"
        assert "BUDGET_EXCEEDED" in b_chk["actions"][0]["detail"]
    assert llm_calls == llm_before
    assert mcp.calls == mcp_before
    with SessionLocal() as db:
        chk_logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == chk_uid, AuditLog.action == "budget_blocked")
            .all()
        )
        assert {entry.details_json["stage"] for entry in chk_logs} == {"order_preview"}
        assert len(chk_logs) == 2  # preview + fresh preview before the place proposal
        assert all(entry.outcome == "blocked" for entry in chk_logs)

    # 5. Place proposal: cancel leaves existing cart untouched; confirm blocked if budget dropped after proposal
    assert client.patch("/api/v1/profile", headers=chk_headers, json={"default_budget": 5000}).status_code == 200
    r_place = client.post("/api/v1/agent/chat", headers=chk_headers, json={"message": "Place my order."})
    assert r_place.status_code == 200
    place_prop = r_place.json()["pending_actions"][0]
    assert place_prop["action"] == "place_order"
    assert place_prop["preview_summary"]["total_amount"] == expected_total

    r_cancel = client.post(f"/api/v1/agent/actions/{place_prop['proposal_id']}/cancel", headers=chk_headers)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    assert r_cancel.json()["cart"]["item_count"] == 1
    with SessionLocal() as db:
        assert db.query(Order).filter(Order.user_id == chk_uid).count() == 0

    r_place2 = client.post("/api/v1/agent/chat", headers=chk_headers, json={"message": "Place my order."})
    place_prop2 = r_place2.json()["pending_actions"][0]
    assert client.patch("/api/v1/profile", headers=chk_headers, json={"default_budget": 100}).status_code == 200
    r_conf_blocked = client.post(f"/api/v1/agent/actions/{place_prop2['proposal_id']}/confirm", headers=chk_headers)
    assert r_conf_blocked.status_code == 422
    assert r_conf_blocked.json()["detail"].startswith("BUDGET_EXCEEDED:")
    assert client.get("/api/v1/cart", headers=chk_headers).json()["item_count"] == 1
    with SessionLocal() as db:
        row = db.get(AgentActionProposal, place_prop2["proposal_id"])
        assert row.status == "FAILED"
        assert db.query(Order).filter(Order.user_id == chk_uid).count() == 0
        place_logs = (
            db.query(AuditLog)
            .filter(AuditLog.actor_user_id == chk_uid, AuditLog.action == "budget_blocked")
            .all()
        )
        assert "order_place" in {entry.details_json["stage"] for entry in place_logs}
    assert llm_calls == llm_before
    assert mcp.calls == mcp_before


def test_phase_e_checkout_high_value_requires_explicit_proposal_confirmation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    mcp = _PhaseEMcpAdapter(client)
    llm_calls = {"count": 0}

    def _unexpected_transport(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        llm_calls["count"] += 1
        raise AssertionError("Deterministic checkout must not call the LLM")

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_unexpected_transport))
    monkeypatch.setattr(OllamaProvider, "_get_client", lambda self: mock_http)
    _enable_phase_e(monkeypatch, mcp)

    headers = _issue_user_token(client, diet="veg", allergens=[], budget=5000)
    uid = client.get("/api/v1/profile", headers=headers).json()["user_id"]
    # 10 x D0001 Mysore Masala Dosa = 3430 > 2000 high-value threshold, within 5000 budget
    add = client.post("/api/v1/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 10})
    assert add.status_code == 200, add.text
    expected_total = add.json()["total_amount"]
    assert add.json()["requires_high_value_ack"] is True

    r_preview = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Preview my order."})
    assert r_preview.status_code == 200
    pv = r_preview.json()
    assert pv["checkout_preview"]["requires_high_value_ack"] is True
    assert pv["checkout_preview"]["total_amount"] == expected_total
    assert pv["pending_actions"] == []
    with SessionLocal() as db:
        assert db.query(Order).filter(Order.user_id == uid).count() == 0

    r_place = client.post("/api/v1/agent/chat", headers=headers, json={"message": "Place my order."})
    assert r_place.status_code == 200
    pl = r_place.json()
    prop = pl["pending_actions"][0]
    assert prop["action"] == "place_order"
    assert prop["preview_summary"]["requires_high_value_ack"] is True
    assert prop["preview_summary"]["high_value_threshold"] == settings.HIGH_VALUE_ORDER_THRESHOLD
    with SessionLocal() as db:
        assert db.query(Order).filter(Order.user_id == uid).count() == 0

    conf = client.post(f"/api/v1/agent/actions/{prop['proposal_id']}/confirm", headers=headers)
    assert conf.status_code == 200, conf.text
    body = conf.json()
    assert body["status"] == "EXECUTED"
    order_id = body["result"]["order_id"]
    with SessionLocal() as db:
        orders = db.query(Order).filter(Order.user_id == uid).all()
        assert len(orders) == 1
        assert orders[0].id == order_id
        assert orders[0].total_amount == expected_total
        assert orders[0].total_amount > settings.HIGH_VALUE_ORDER_THRESHOLD
    assert llm_calls["count"] == 0
    assert mcp.calls == []

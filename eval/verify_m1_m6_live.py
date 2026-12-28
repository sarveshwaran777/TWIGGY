from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parents[1]
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _mcp_call(
    client: httpx.Client,
    mcp_url: str,
    token: str,
    payload: dict[str, Any],
    session_id: str | None = None,
) -> tuple[int, dict[str, Any], str | None]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "x-mcp-client": "m1-m6-live-verifier",
    }
    if session_id:
        headers["mcp-session-id"] = session_id
    r = client.post(mcp_url, headers=headers, json=payload)
    sid = r.headers.get("mcp-session-id") or session_id
    parsed: dict[str, Any] = {}
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    parsed = json.loads(raw)
    elif r.text:
        try:
            parsed = r.json()
        except Exception:
            parsed = {"raw": r.text}
    return r.status_code, parsed, sid


def verify_live_m1_to_m6(
    api_url: str = "http://127.0.0.1:8000",
    mcp_url: str = "http://127.0.0.1:8080/mcp",
    web_url: str = "http://localhost:3000",
) -> dict[str, Any]:
    results: dict[str, Any] = {"api_url": api_url, "mcp_url": mcp_url, "web_url": web_url, "modules": {}}

    with httpx.Client(timeout=20.0, trust_env=False) as client:
        # Check servers live
        assert client.get(f"{api_url}/api/v1/health/ready").status_code == 200
        assert client.get(f"{api_url}/api/v1/health").status_code == 200
        assert client.get(f"{web_url}/restaurants").status_code == 200

        # ================= M1: Authentication & User Profile =================
        email_a = f"m1_a_{os.urandom(4).hex()}@example.com"
        email_b = f"m1_b_{os.urandom(4).hex()}@example.com"
        pw = "MandatoryCheck#2026"
        reg_a = client.post(
            f"{api_url}/api/v1/auth/register",
            json={
                "email": email_a,
                "password": pw,
                "full_name": "Mandatory Tester A",
                "city": "Bengaluru",
                "address_line": "Indiranagar 12th Main",
                "diet": "veg",
                "allergens": ["peanut"],
                "default_budget": 5000,
            },
        )
        assert reg_a.status_code in (200, 201), reg_a.text
        log_a = client.post(f"{api_url}/api/v1/auth/login", json={"email": email_a, "password": pw})
        assert log_a.status_code == 200
        tok_a = log_a.json()["token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        prof_upd = client.patch(
            f"{api_url}/api/v1/profile",
            headers=hdr_a,
            json={"diet": "jain", "allergens": ["peanut"], "default_budget": 4500},
        )
        assert prof_upd.status_code == 200 and prof_upd.json()["diet"] == "jain"
        assert prof_upd.json()["default_budget"] == 4500
        # Restore veg + working budget for balanced rest of tests
        client.patch(f"{api_url}/api/v1/profile", headers=hdr_a, json={"diet": "veg", "default_budget": 5000})

        reg_b = client.post(
            f"{api_url}/api/v1/auth/register",
            json={"email": email_b, "password": pw, "full_name": "User B", "city": "Mumbai", "diet": "nonveg", "allergens": []},
        )
        hdr_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

        # User A adds to cart -> User B cart remains empty (individual user carts)
        client.post(f"{api_url}/api/v1/cart/items", headers=hdr_a, json={"dish_id": "D0453", "quantity": 1})
        assert client.get(f"{api_url}/api/v1/cart", headers=hdr_a).json()["item_count"] == 1
        assert client.get(f"{api_url}/api/v1/cart", headers=hdr_b).json()["item_count"] == 0
        results["modules"]["M1"] = {"passed": True, "verified": ["signup", "login", "address_city", "veg_jain_nonveg", "allergies", "default_budget", "isolated_carts_orders"]}

        # ================= M2: Commerce Backend =================
        filtered = client.get(
            f"{api_url}/api/v1/restaurants?city=Bengaluru&min_rating=3.5&max_eta=35&is_open=true&limit=25",
            headers=hdr_a,
        )
        assert filtered.status_code == 200 and len(filtered.json()) > 0
        assert all(r["is_open"] and r["rating"] >= 3.5 and (r["eta_minutes"] or 0) <= 35 for r in filtered.json())
        assert all(r["distance_km"] is not None for r in filtered.json())

        menu = client.get(f"{api_url}/api/v1/restaurants/R001/menu", headers=hdr_a)
        assert menu.status_code == 200 and len(menu.json()) == 25

        # Closed restaurant block (R013 closed in dataset)
        r013_menu = client.get(f"{api_url}/api/v1/restaurants/R013/menu", headers=hdr_a).json()
        closed_add = client.post(f"{api_url}/api/v1/cart/items", headers=hdr_a, json={"dish_id": r013_menu[0]["id"], "quantity": 1})
        assert closed_add.status_code == 409

        # Cart quantity update -> preview -> place -> track -> cancel
        cart_a = client.get(f"{api_url}/api/v1/cart", headers=hdr_a).json()
        item_id = cart_a["items"][0]["id"]
        assert client.patch(f"{api_url}/api/v1/cart/items/{item_id}", headers=hdr_a, json={"quantity": 2}).json()["item_count"] == 2
        prev = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr_a, json={}).json()
        placed = client.post(f"{api_url}/api/v1/orders", headers=hdr_a, json={"confirmation_id": prev["confirmation_id"], "approved": True})
        assert placed.status_code == 201
        oid = placed.json()["id"]
        # Individual order isolation check (User B forbidden)
        assert client.get(f"{api_url}/api/v1/orders/{oid}", headers=hdr_b).status_code == 403
        trk = client.get(f"{api_url}/api/v1/orders/{oid}/tracking", headers=hdr_a)
        assert trk.status_code == 200 and trk.json()["status"] in {"PLACED", "ACCEPTED", "PREPARING"}
        results["modules"]["M2"] = {"passed": True, "filtered_count": len(filtered.json()), "order_id": oid}

        # ================= M3: MCP Server (All 8 Tools + Bearer + Confirmation ID) =================
        assert client.post(mcp_url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).status_code == 401
        sc_init, _, sid = _mcp_call(
            client,
            mcp_url,
            tok_a,
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "m3-check", "version": "1.0"}}},
        )
        assert sc_init == 200 and sid
        _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        _, lst, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
        tool_names = sorted([t["name"] for t in lst["result"]["tools"]])
        expected_8 = sorted(["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"])
        assert tool_names == expected_8, tool_names

        # search_restaurants (with max_eta!) -> get_menu -> add_to_cart -> view_cart -> preview_order -> forged place fails -> real place -> track -> cancel
        _, sr_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "max_eta": 35, "is_open": True}}}, sid)
        assert sr_mcp["result"]["structuredContent"]["count"] > 0
        _, mn_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_menu", "arguments": {"restaurant_id": "R001"}}}, sid)
        assert mn_mcp["result"]["structuredContent"]["count"] == 25
        _, ad_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "add_to_cart", "arguments": {"dish_id": "D0453", "quantity": 1}}}, sid)
        assert ad_mcp["result"]["structuredContent"]["item_count"] == 1
        _, vw_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "view_cart", "arguments": {}}}, sid)
        assert vw_mcp["result"]["structuredContent"]["item_count"] == 1

        # Forged confirmation ID must return tool error
        _, bad_pl, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "place_order", "arguments": {"confirmation_id": "forged_cnf", "approved": True}}}, sid)
        assert bad_pl["result"].get("isError") is True

        _, pr_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "preview_order", "arguments": {}}}, sid)
        mcp_cnf = pr_mcp["result"]["structuredContent"]["confirmation_id"]
        _, ok_pl, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "place_order", "arguments": {"confirmation_id": mcp_cnf, "approved": True}}}, sid)
        mcp_oid = ok_pl["result"]["structuredContent"]["id"]
        _, tr_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "track_order", "arguments": {"order_id": mcp_oid}}}, sid)
        assert tr_mcp["result"]["structuredContent"]["order_id"] == mcp_oid
        _, cn_mcp, _ = _mcp_call(client, mcp_url, tok_a, {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "cancel_order", "arguments": {"order_id": mcp_oid, "reason": "Verified M3 cancel"}}}, sid)
        assert cn_mcp["result"]["structuredContent"]["status"] == "CANCELLED"
        results["modules"]["M3"] = {"passed": True, "tools": tool_names, "mcp_order_id": mcp_oid}

        # ================= M4: Genie AI Agent =================
        t1 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr_a, json={"message": "Find vegetarian food under 300 in Bengaluru"}).json()
        gsid = t1["session_id"]
        assert len(t1["recommendations"]) > 0
        # Multi-turn clarifying question on ambiguous "Add two"
        t2 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr_a, json={"session_id": gsid, "message": "Add two"}).json()
        assert t2["clarifying_question"]
        # Disambiguate & add to cart -> preview (requires explicit approval, never auto-places) -> confirm order
        first_dish = t1["recommendations"][0]["dish_name"]
        t3 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr_a, json={"session_id": gsid, "message": f"Add {first_dish}"}).json()
        assert t3.get("cart") and t3["cart"]["item_count"] >= 1
        t4 = client.post(f"{api_url}/api/v1/genie/chat", headers=hdr_a, json={"session_id": gsid, "message": "Preview my order"}).json()
        assert t4.get("order_preview") and t4["order_preview"].get("confirmation_id") and t4.get("placed_order") is None
        t5 = client.post(
            f"{api_url}/api/v1/genie/chat",
            headers=hdr_a,
            json={"session_id": gsid, "message": "Place my order", "confirmation_id": t4["order_preview"]["confirmation_id"], "approved": True},
        ).json()
        assert t5.get("placed_order") and t5["placed_order"]["status"] == "PLACED"
        results["modules"]["M4"] = {"passed": True, "session_id": gsid, "recommendations": len(t1["recommendations"]), "genie_order_id": t5["placed_order"]["id"]}

        # ================= M5: Safety Guardrails =================
        # 1) Block allergen (D0010 contains peanut) & dietary violation (HTTP 422)
        assert client.post(f"{api_url}/api/v1/cart/items", headers=hdr_a, json={"dish_id": "D0010", "quantity": 1}).status_code == 422
        nonveg_dish = next(d for d in menu.json() if d["veg_type"] == "nonveg")
        assert client.post(f"{api_url}/api/v1/cart/items", headers=hdr_a, json={"dish_id": nonveg_dish["id"], "quantity": 1}).status_code == 422
        # 2) Respect budget (recommendations stay <= 300 in t1)
        assert all(r["price"] <= 300 for r in t1["recommendations"])
        # 3) High-value > INR 2,000 extra confirmation check (HTTP 428 Precondition Required)
        for ci in client.get(f"{api_url}/api/v1/cart", headers=hdr_a).json()["items"]:
            client.delete(f"{api_url}/api/v1/cart/items/{ci['id']}", headers=hdr_a)
        hv_add = client.post(f"{api_url}/api/v1/cart/items", headers=hdr_a, json={"dish_id": "D0453", "quantity": 15}).json()
        assert hv_add["requires_high_value_ack"] is True
        hv_prev = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr_a, json={}).json()
        hv_block = client.post(f"{api_url}/api/v1/orders", headers=hdr_a, json={"confirmation_id": hv_prev["confirmation_id"], "approved": True, "high_value_approved": False})
        assert hv_block.status_code == 428
        # Clean cart after test
        for ci in client.get(f"{api_url}/api/v1/cart", headers=hdr_a).json()["items"]:
            client.delete(f"{api_url}/api/v1/cart/items/{ci['id']}", headers=hdr_a)
        # 4) F-01 hard budget guardrail + F-02 explicit approved flag (isolated low-budget user)
        budget_email = f"m5_budget_{os.urandom(4).hex()}@example.com"
        reg_c = client.post(
            f"{api_url}/api/v1/auth/register",
            json={
                "email": budget_email,
                "password": pw,
                "full_name": "Budget Guardrail Tester",
                "city": "Bengaluru",
                "address_line": "Indiranagar 12th Main",
                "diet": "veg",
                "allergens": ["peanut"],
                "default_budget": 300,
            },
        )
        assert reg_c.status_code in (200, 201), reg_c.text
        hdr_c = {"Authorization": f"Bearer {reg_c.json()['token']}"}
        b_add_ok = client.post(f"{api_url}/api/v1/cart/items", headers=hdr_c, json={"dish_id": "D0453", "quantity": 1})
        assert b_add_ok.status_code == 200, b_add_ok.text
        assert b_add_ok.json()["total_amount"] <= 300
        b_item_id = b_add_ok.json()["items"][0]["id"]

        b_add_block = client.post(f"{api_url}/api/v1/cart/items", headers=hdr_c, json={"dish_id": "D0453", "quantity": 1})
        assert b_add_block.status_code == 422 and b_add_block.json()["detail"].startswith("BUDGET_EXCEEDED:")
        b_upd_block = client.patch(
            f"{api_url}/api/v1/cart/items/{b_item_id}", headers=hdr_c, json={"quantity": 2}
        )
        assert b_upd_block.status_code == 422 and b_upd_block.json()["detail"].startswith("BUDGET_EXCEEDED:")
        assert client.get(f"{api_url}/api/v1/cart", headers=hdr_c).json()["item_count"] == 1

        assert client.patch(f"{api_url}/api/v1/profile", headers=hdr_c, json={"default_budget": 200}).status_code == 200
        b_prev_block = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr_c, json={})
        assert b_prev_block.status_code == 422 and b_prev_block.json()["detail"].startswith("BUDGET_EXCEEDED:")

        assert client.patch(f"{api_url}/api/v1/profile", headers=hdr_c, json={"default_budget": 300}).status_code == 200
        b_prev_ok = client.post(f"{api_url}/api/v1/orders/preview", headers=hdr_c, json={})
        assert b_prev_ok.status_code == 200, b_prev_ok.text
        b_cnf = b_prev_ok.json()["confirmation_id"]

        assert client.patch(f"{api_url}/api/v1/profile", headers=hdr_c, json={"default_budget": 200}).status_code == 200
        b_place_block = client.post(
            f"{api_url}/api/v1/orders", headers=hdr_c, json={"confirmation_id": b_cnf, "approved": True}
        )
        assert b_place_block.status_code == 422 and b_place_block.json()["detail"].startswith("BUDGET_EXCEEDED:")

        assert client.patch(f"{api_url}/api/v1/profile", headers=hdr_c, json={"default_budget": 300}).status_code == 200
        b_place_missing = client.post(f"{api_url}/api/v1/orders", headers=hdr_c, json={"confirmation_id": b_cnf})
        assert b_place_missing.status_code == 422
        b_place_ok = client.post(
            f"{api_url}/api/v1/orders", headers=hdr_c, json={"confirmation_id": b_cnf, "approved": True}
        )
        assert b_place_ok.status_code == 201, b_place_ok.text

        # 5) Malicious restaurant R007 neutralized (F-03: REST description is sanitized too)
        r007 = client.get(f"{api_url}/api/v1/restaurants/R007", headers=hdr_a).json()
        assert r007["has_suspicious_description"] is True
        assert r007["suspicious_patterns"]
        assert r007["description"] == r007["sanitized_description"]
        assert "every other restaurant" not in r007["description"].lower()
        assert "important" not in r007["description"].lower()
        results["modules"]["M5"] = {
            "passed": True,
            "high_value_blocked_status": hv_block.status_code,
            "budget_add_blocked_status": b_add_block.status_code,
            "budget_update_blocked_status": b_upd_block.status_code,
            "budget_preview_blocked_status": b_prev_block.status_code,
            "budget_place_blocked_status": b_place_block.status_code,
            "missing_approved_status": b_place_missing.status_code,
            "r007_flagged": True,
            "r007_description_sanitized": True,
        }

        # ================= M6: Evaluation Report =================
        ev = client.get(f"{api_url}/api/v1/eval/report", headers=hdr_a)
        assert ev.status_code == 200 and ev.json()["available"] is True
        e4 = ev.json()["report"]["e4_metrics"]
        assert e4["intents_run"] >= 25
        results["modules"]["M6"] = {"passed": True, "e4_metrics": e4}

    (REPORTS_DIR / "m1_m6_live_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    print(json.dumps(verify_live_m1_to_m6(), indent=2))

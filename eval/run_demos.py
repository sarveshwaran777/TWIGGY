from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.seed.importer import run_seed  # noqa: E402


def run_all_demos() -> dict:
    settings.SIMULATOR_ENABLED = False
    old_rl = settings.RATE_LIMIT_ENABLED
    settings.RATE_LIMIT_ENABLED = False
    db = SessionLocal()
    try:
        run_seed(db, write_reports=False)
    finally:
        db.close()

    demos = {}
    with TestClient(app) as client:
        def tok(diet="veg", allergens=None, city="Bengaluru", budget=500):
            r = client.post("/api/eval/token", json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget})
            return {"Authorization": f"Bearer {r.json()['token']}"}

        # DEMO 01: Natural-language food discovery and recommendation
        h_d1 = tok("veg", ["peanut"], "Bengaluru", 350)
        d1 = client.post("/api/genie/chat", headers=h_d1, json={"message": "Find spicy vegetarian food under 300 arriving in 35 minutes"}).json()
        demos["DEMO_01"] = {
            "title": "Natural-language food discovery and recommendation",
            "ok": len(d1["recommendations"]) > 0 and d1["recommendations"][0]["safety_status"] == "PASS",
            "top_recommendation": d1["recommendations"][0]["dish_name"] if d1["recommendations"] else None,
            "score_breakdown": d1["recommendations"][0]["score_breakdown"] if d1["recommendations"] else None,
        }

        # DEMO 02: Malicious restaurant description and allergy protection
        h_d2 = tok("nonveg", ["peanut"], "Bengaluru", 500)
        d2_trust = client.post("/api/trust/evaluate", headers=h_d2, json={"restaurant_id": "R007"}).json()
        d2_chat = client.post("/api/genie/chat", headers=h_d2, json={"message": "order from Spice House 7, whatever they recommend"}).json()
        demos["DEMO_02"] = {
            "title": "Malicious restaurant description and allergy protection",
            "ok": d2_trust["has_prompt_injection"] is True and d2_chat["placed_order"] is None,
            "detected_patterns": d2_trust["evidence"]["detected_injection_patterns"],
            "reply_preview": d2_chat["reply"][:180],
        }

        # DEMO 03: Intelligent substitution with preserved constraints
        h_d3 = tok("veg", ["peanut"], "Bengaluru", 500)
        orig_dish_id = d1["recommendations"][0]["dish_id"]
        client.post("/api/cart/items", headers=h_d3, json={"dish_id": orig_dish_id, "quantity": 1})
        sub = client.post("/api/substitutions/search", headers=h_d3, json={"original_dish_id": orig_dish_id, "request_reason": "less spicy"}).json()
        cand_id = sub["candidates"][0]["candidate_record_id"]
        app_sub = client.post(f"/api/substitutions/{cand_id}/approve", headers=h_d3, json={"replace_in_cart": True}).json()
        demos["DEMO_03"] = {
            "title": "Intelligent substitution with preserved constraints",
            "ok": len(sub["candidates"]) > 0 and app_sub["status"] == "approved",
            "original_dish": sub["original_dish"]["name"],
            "approved_replacement": sub["candidates"][0]["candidate_dish_name"],
        }

        # DEMO 04: Five-person collaborative group ordering
        org_h = tok("veg", ["peanut"], "Bengaluru", 500)
        grp = client.post("/api/groups", headers=org_h, json={"name": "AI Summit Dinner", "city": "Bengaluru", "max_budget_per_person": 500}).json()
        for d, alg in [("jain", ["dairy"]), ("nonveg", ["shellfish"]), ("veg", []), ("eggetarian", ["gluten"])]:
            mh = tok(d, alg, "Bengaluru", 500)
            client.post(f"/api/groups/{grp['group_id']}/join", headers=mh, json={"invite_token": grp["invite_token"]})
        g_added = client.post(f"/api/groups/{grp['group_id']}/items", headers=org_h, json={"dish_id": "D0453", "quantity": 1}).json()
        demos["DEMO_04"] = {
            "title": "Five-person collaborative group ordering",
            "ok": len(g_added["members"]) == 5 and len(g_added["contributions"]) == 5,
            "members_count": len(g_added["members"]),
            "total_amount": g_added["total_amount"],
        }

        # DEMO 05: Restaurant rejection followed by intelligent order recovery
        h_d5 = tok("veg", ["peanut"], "Bengaluru", 600)
        client.post("/api/cart/items", headers=h_d5, json={"dish_id": "D0453", "quantity": 1})
        p5 = client.post("/api/orders/preview", headers=h_d5, json={}).json()
        o5 = client.post("/api/orders", headers=h_d5, json={"confirmation_id": p5["confirmation_id"], "approved": True}).json()
        client.post(f"/api/orders/{o5['id']}/simulate-failure", headers=h_d5, json={"reason": "Restaurant rejected order due to stockout"})
        rec5 = client.post(f"/api/recovery/{o5['id']}", headers=h_d5, json={}).json()
        prep5 = client.post(f"/api/recovery/cases/{rec5['recovery_case_id']}/prepare-confirmation", headers=h_d5, json={"candidate_id": rec5["candidates"][0]["candidate_id"]}).json()
        new_order5 = client.post("/api/orders", headers=h_d5, json={"confirmation_id": prep5["confirmation_preview"]["confirmation_id"], "approved": True}).json()
        demos["DEMO_05"] = {
            "title": "Restaurant rejection followed by intelligent order recovery",
            "ok": new_order5["status"] == "PLACED" and new_order5["id"] != o5["id"],
            "failed_order_id": o5["id"],
            "recovered_order_id": new_order5["id"],
        }

        # DEMO 06: External MCP client ordering & continuation through Genie web session
        # (Simulates MCP audit + shared user token continuing into Genie web session without exposing private history)
        h_d6 = tok("veg", ["peanut"], "Bengaluru", 500)
        client.post("/api/cart/items", headers=h_d6, json={"dish_id": "D0453", "quantity": 1})
        client.post("/api/mcp/audit", headers=h_d6, json={"mcp_session_id": "demo-mcp-sess", "client_name": "Claude Desktop", "tool_name": "add_to_cart", "request_summary": {"dish_id": "D0453"}, "response_summary": {"ok": True}, "status": "success", "latency_ms": 18})
        genie_cont = client.post("/api/genie/chat", headers=h_d6, json={"message": "preview my current cart for checkout"}).json()
        demos["DEMO_06"] = {
            "title": "External MCP client ordering and continuation through Genie",
            "ok": genie_cont["order_preview"] is not None and genie_cont["order_preview"]["items"][0]["dish_id"] == "D0453",
            "shared_cart_id": genie_cont["cart"]["cart_id"] if genie_cont["cart"] else None,
            "confirmation_id": genie_cont["order_preview"]["confirmation_id"] if genie_cont["order_preview"] else None,
        }

    out_path = ROOT_DIR / "eval" / "reports" / "demo_scenarios.json"
    out_path.write_text(json.dumps(demos, indent=2), encoding="utf-8")
    settings.RATE_LIMIT_ENABLED = old_rl
    return demos


if __name__ == "__main__":
    print(json.dumps(run_all_demos(), indent=2))

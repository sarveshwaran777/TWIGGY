from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List

from app.agent.language import extract_tamil_language_signal
from app.innovations.food_intelligence import decompose_intent, detect_language


class LocalToolPlannerProvider:
    """
    Deterministic multi-step tool planner emitted in native Ollama tool_call format.
    Exercises the exact same AgentToolRegistry validation, safety gates, and approval proposals
    when local Ollama/Qwen3 daemon is offline or during local automated testing.
    """

    provider_name = "local_planner_fallback"

    @staticmethod
    def _parse_user_locale(user_msg: str, context_msg: str) -> str:
        if extract_tamil_language_signal(user_msg):
            return "ta-IN"
        det = detect_language(user_msg).get("detected", "en")
        if det == "hi":
            return "hi-IN"
        if "preferred_response_locale=ta-IN" in context_msg:
            return "ta-IN"
        if "preferred_response_locale=hi-IN" in context_msg:
            return "hi-IN"
        return "en-IN"

    async def generate(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> Dict[str, Any]:
        sys_text = "\n".join(m.get("content", "") for m in messages if m.get("role") == "system")
        user_msgs = [m.get("content", "") for m in messages if m.get("role") == "user"]
        last_user = user_msgs[-1] if user_msgs else ""
        locale = self._parse_user_locale(last_user, sys_text)

        # Turn 2+: Consume real tool outputs executed by AgentToolRegistry
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        if tool_msgs:
            last_tool = tool_msgs[-1]
            tname = last_tool.get("tool_name", "")
            try:
                payload = json.loads(last_tool.get("content") or "{}")
            except Exception:
                payload = {}

            if tname in {"recommend_food", "search_dishes"}:
                items = payload.get("recommendations") or payload.get("dishes") or []
                if not items:
                    if locale == "ta-IN":
                        txt = "உங்கள் உணவு கட்டுப்பாடு மற்றும் பட்ஜெட்டுக்கு பாதுகாப்பான உணவு எதுவும் கிடைக்கவில்லை. வேறு விருப்பம் சொல்லுங்கள்."
                    elif locale == "hi-IN":
                        txt = "आपकी डाइट, एलर्जी सुरक्षा और बजट के अंदर कोई सुरक्षित डिश नहीं मिली। कृपया बजट या पसंद बदलकर पूछें।"
                    else:
                        txt = "I couldn't find safe matching dishes under your current dietary, allergen, and budget constraints."
                    return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

                top = items[0]
                if locale == "ta-IN":
                    lines = [
                        f"{i}. **{r.get('dish_name')}** ({r.get('restaurant_name')}) — ₹{r.get('price')} ({r.get('eta_minutes', 25)} நிமிடம், பாதுகாப்பு: {r.get('safety_status')})"
                        for i, r in enumerate(items[:4], 1)
                    ]
                    txt = (
                        f"உங்கள் தேவைகளுக்கு ஏற்ற {len(items)} பாதுகாப்பான உணவுகள்:\n"
                        + "\n".join(lines)
                        + f"\n\nசிறந்த தேர்வு: **{top.get('dish_name')}** (₹{top.get('price')}). கார்ட்டில் சேர்க்க 'சேர்க்கவும்' அல்லது முதல் விருப்பத்தைத் தேர்ந்தெடுக்கவும்."
                    )
                elif locale == "hi-IN":
                    lines = [
                        f"{i}. **{r.get('dish_name')}** ({r.get('restaurant_name')}) — ₹{r.get('price')} ({r.get('eta_minutes', 25)} मिनट, सुरक्षा: {r.get('safety_status')})"
                        for i, r in enumerate(items[:4], 1)
                    ]
                    txt = (
                        f"आपकी शर्तों और एलर्जी सुरक्षा के अनुसार {len(items)} सुरक्षित विकल्प:\n"
                        + "\n".join(lines)
                        + f"\n\nशीर्ष पसंद: **{top.get('dish_name')}** (₹{top.get('price')})।"
                    )
                else:
                    lines = [
                        f"{i}. **{r.get('dish_name')}** at {r.get('restaurant_name')} — ₹{r.get('price')} (ETA {r.get('eta_minutes', 25)} min, Safety: {r.get('safety_status')})"
                        for i, r in enumerate(items[:4], 1)
                    ]
                    txt = (
                        f"Here are {len(items)} Allergy-Shield verified options matching your request:\n"
                        + "\n".join(lines)
                        + "\n\nWould you like me to prepare an add-to-cart proposal for option 1?"
                    )
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "request_cart_update":
                prop = payload.get("proposal") or {}
                prev = prop.get("preview_summary") or {}
                if locale == "ta-IN":
                    txt = (
                        f"**{prev.get('dish_name', 'உணவு')}** ({prev.get('quantity', 1)}x, ₹{prev.get('estimated_line_total', '')}) "
                        "கார்ட்டில் சேர்க்க தயார். உங்கள் உறுதிப்படுத்தலுக்குப் பிறகு கார்ட் மாற்றப்படும்."
                    )
                elif locale == "hi-IN":
                    txt = (
                        f"**{prev.get('dish_name', 'डिश')}** ({prev.get('quantity', 1)}x, ₹{prev.get('estimated_line_total', '')}) "
                        "जोड़ने का प्रस्ताव तैयार है। नीचे Confirm दबाकर स्वीकृति दें।"
                    )
                else:
                    txt = (
                        f"I created a pending proposal to add **{prev.get('quantity', 1)}x {prev.get('dish_name', 'item')}** "
                        f"(₹{prev.get('estimated_line_total', '')}, Safety: {prev.get('safety_status', 'PASS')}). Please confirm or cancel using the approval card."
                    )
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "get_cart":
                cart = payload.get("cart") or {}
                items = cart.get("items") or []
                if not items:
                    txt = (
                        "உங்கள் கார்ட் தற்போது காலியாக உள்ளது."
                        if locale == "ta-IN"
                        else ("आपका कार्ट अभी खाली है।" if locale == "hi-IN" else "Your cart is currently empty.")
                    )
                else:
                    summary = ", ".join(f"{it['quantity']}x {it['dish_name']}" for it in items)
                    txt = (
                        f"கார்ட் ({cart.get('restaurant_name', '')}): {summary}. மொத்தம் ₹{cart.get('total_amount', 0)}."
                        if locale == "ta-IN"
                        else f"Active cart from **{cart.get('restaurant_name', '')}**: {summary}. Total ₹{cart.get('total_amount', 0)} (Safety: {cart.get('safety_status', 'PASS')})."
                    )
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "prepare_checkout":
                prev = payload.get("preview")
                if prev:
                    txt = (
                        f"Checkout preview ready (`{prev['confirmation_id']}`): **{prev['restaurant_name']}**, Total **₹{prev['total_amount']}**, "
                        f"ETA {prev['eta_minutes']} min. Explicit customer checkout confirmation is required before placing the order."
                    )
                else:
                    txt = f"Checkout preview could not be prepared: {payload.get('detail', 'cart unavailable')}."
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "track_order":
                tr = payload.get("tracking")
                if tr:
                    txt = f"Order `{tr['order_id']}` from **{tr['restaurant_name']}** is **{tr['status']}** ({tr['progress_percent']}% complete, ETA {tr['remaining_minutes']} min)."
                else:
                    txt = payload.get("detail", "No active order found to track.")
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "search_restaurants":
                rests = payload.get("restaurants") or []
                lines = [f"- **{r['name']}** ({r['cuisine']}, {r['city']}) · Rating {r['rating']} · ETA {r['eta_minutes']} min" for r in rests[:4]]
                txt = (
                    f"Found {len(rests)} matching restaurant(s):\n" + "\n".join(lines)
                    if rests
                    else "No matching open restaurants found."
                )
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

            if tname == "get_group_order":
                groups = payload.get("groups") or ([payload["group"]] if payload.get("group") else [])
                txt = (
                    f"You have {len(groups)} active Group Genie session(s)."
                    if groups
                    else "You do not have any Group Genie sessions yet."
                )
                return {"role": "assistant", "content": txt, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

        # Turn 1: Inspect intent and select real allowlisted tool calls
        lower = last_user.lower()
        intent = decompose_intent(last_user)

        # Direct Dish ID add request OR ordinal selection from recent recommendations -> triggers approval-gated request_cart_update
        m_dish = re.search(r"\b(D\d{4})\b", last_user, re.IGNORECASE)
        target_dish_id = m_dish.group(1).upper() if m_dish else None
        if not target_dish_id and re.search(r"\b(add|cart|order|podu|select|pick)\b|சேர்|जोड़", lower):
            rec_matches = re.findall(r"(\d+)\.\s*[^\[\n]+\[(D\d{4})\]", sys_text)
            if rec_matches:
                ord_idx = 0
                if re.search(r"\b(second|2nd|option\s*2|number\s*2|rendu|dusra)\b|இரண்டாவது|दूसरा", lower):
                    ord_idx = 1
                elif re.search(r"\b(third|3rd|option\s*3|number\s*3|moonu|teesra)\b|மூன்றாவது|तीसरा", lower):
                    ord_idx = 2
                if 0 <= ord_idx < len(rec_matches):
                    target_dish_id = rec_matches[ord_idx][1]

        if target_dish_id and re.search(r"\b(add|cart|order|podu|select|pick)\b|சேர்|जोड़", lower):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {
                            "name": "request_cart_update",
                            "arguments": {
                                "action": "add_to_cart",
                                "dish_id": target_dish_id,
                                "quantity": intent["quantity"],
                            },
                        },
                    }
                ],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        if re.search(r"\b(cart|view\s+cart|my\s+cart)\b|கார்ட்|कार्ट", lower) and not re.search(r"\badd\b|சேர்", lower):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": {"name": "get_cart", "arguments": {}}}],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        if re.search(r"\b(checkout|preview\s+order|bill)\b|பில்", lower):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": {"name": "prepare_checkout", "arguments": {}}}],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        if re.search(r"\b(track|order\s+status|where\s+is\s+my\s+order)\b|ஆர்டர்\s*எங்கே|ट्रैक", lower):
            m_ord = re.search(r"\b([0-9a-f]{8}-[0-9a-f-]{27})\b", lower)
            args = {"order_id": m_ord.group(1)} if m_ord else {}
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": {"name": "track_order", "arguments": args}}],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        if re.search(r"\b(group\s+order|group\s+genie)\b", lower):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": {"name": "get_group_order", "arguments": {}}}],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        if re.search(r"^(?:hi|hello|hey|vanakkam|namaste|who\s+are\s+you|help)\b|வணக்கம்|नमस्ते", lower) and not (
            intent["dish_keywords"] or intent["max_budget"] or intent["cuisine_preference"]
        ):
            if locale == "ta-IN":
                greet = "வணக்கம்! நான் Twiggy, உங்கள் உணவு ஆர்டர் AI உதவியாளர். தமிழ், Tanglish மற்றும் ஆங்கிலத்தில் பேசி பாதுகாப்பான உணவுகளை தேடலாம்."
            elif locale == "hi-IN":
                greet = "नमस्ते! मैं Twiggy हूँ। मैं आपकी डाइट और एलर्जी सुरक्षा के साथ तुरंत सही भोजन ढूँढने और कार्ट प्रबंधन में मदद कर सकता हूँ।"
            else:
                greet = "Hello! I'm Twiggy, your AI food assistant. Speak or type in English, Tamil, Tanglish, or Hindi to discover Allergy-Shield safe meals, preview checkout, or track orders."
            return {"role": "assistant", "content": greet, "tool_calls": [], "usage": {"prompt_eval_count": 0, "eval_count": 0}}

        if re.search(r"\brestaurants?\b|ஹோட்டல்|ரெஸ்டாரன்ட்", lower) and not intent["dish_keywords"] and intent["max_budget"] is None:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {
                            "name": "search_restaurants",
                            "arguments": {"cuisine": intent["cuisine_preference"], "limit": 6},
                        },
                    }
                ],
                "usage": {"prompt_eval_count": 0, "eval_count": 0},
            }

        # Default food discovery executes real recommend_food tool
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "type": "function",
                    "function": {
                        "name": "recommend_food",
                        "arguments": {
                            "query": last_user,
                            "max_budget": intent["max_budget"],
                            "max_eta": intent["max_eta_minutes"],
                            "cuisine": intent["cuisine_preference"],
                            "limit": 5,
                        },
                    },
                }
            ],
            "usage": {"prompt_eval_count": 0, "eval_count": 0},
        }

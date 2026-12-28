from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import inspect
import json
import time
from typing import Any, AsyncIterator, Callable, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.agent.context import build_agent_context
from app.agent.language import clean_spoken_text, extract_tamil_language_signal, to_locale_code
from app.agent.mcp_client import (
    McpAuthError,
    McpClientError,
    McpStreamableHttpClient,
    McpUnavailableError,
    mcp_client,
)
from app.agent.prompts import (
    TWIGGY_SYSTEM_PROMPT,
    build_phase_d_synthesis_prompt,
    build_phase_d_tool_prompt,
    build_phase_d_triage_prompt,
    build_system_prompt,
)
from app.agent.providers.base import (
    ModelNotFoundError,
    ModelProvider,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.agent.providers.fallback import LocalToolPlannerProvider
from app.agent.providers.gemini import GeminiProvider
from app.agent.providers.ollama import OllamaProvider, ollama_inference_slot
from app.agent.providers.openai import OpenAIResponsesProvider
from app.agent.providers.response_filter import SAFE_FILTER_FALLBACK, sanitize_customer_response
from app.agent.registry import (
    AgentToolRegistry,
    PhaseDMcpReadOnlyRegistry,
    ToolValidationError,
    compact_catalog_for_llm,
    normalize_mcp_output,
    phase_d_registry,
    phase_e_registry,
    tool_registry,
)
from app.agent.services.approvals import (
    create_cart_proposal,
    create_checkout_proposal,
    list_pending_proposals,
)
from app.agent.services.conversations import append_message, get_or_create_conversation
from app.core.injection import inspect_untrusted_text
from app.innovations.food_intelligence import decompose_intent, detect_language, recommend_dishes
from app.models.auth import User
from app.schemas.commerce import OrderPreviewRequest
from app.services.cart_service import build_cart_response, get_or_create_active_cart
from app.services.catalog_service import get_restaurant_menu, search_restaurants
from app.services.order_service import preview_order


import re

_NEEDS_LOOKUP_MARKER_RE = re.compile(r"\[\[NEEDS_MCP_LOOKUP[^\]]*\]\]", re.IGNORECASE)
_ORDER_PAYMENT_MUTATION_RE = re.compile(
    r"\b("
    r"(?:place|submit|confirm|cancel|complete)\s+(?:my\s+|the\s+)?order\b"
    r"|preview\s+(?:my\s+|the\s+)?order\b"
    r"|review\s+(?:my\s+|the\s+)?order\b"
    r"|checkout\s+now\b"
    r"|start\s+checkout\b"
    r"|proceed\s+to\s+checkout\b"
    r"|pay\s+(?:now|online|with\s+(?:upi|card))\b"
    r")\b",
    re.IGNORECASE,
)
_ORDER_PREVIEW_INTENT_RE = re.compile(
    r"\b(?:preview|review)\b[^.!?\n]{0,30}\b(?:my\s+|the\s+)?(?:order|checkout|bill|cart)\b"
    r"|\b(?:show|display|check)\b[^.!?\n]{0,25}\b(?:my\s+|the\s+)?"
    r"(?:order\s+(?:summary|bill|total|preview)|checkout\s+(?:summary|preview)|bill\s+summary|cart\s+(?:total|bill))\b"
    r"|\border\s+preview\b|\bcheckout\s+preview\b",
    re.IGNORECASE,
)
_ORDER_PLACE_INTENT_RE = re.compile(
    r"\b(?:place|submit|confirm|complete)\s+(?:my\s+|the\s+)?order\b"
    r"|\b(?:checkout\s+now|start\s+checkout|proceed\s+to\s+checkout|continue\s+to\s+checkout|checkout\s+my\s+cart)\b"
    r"|\bplace\s+(?:it|this|my\s+cart)\b"
    r"|\bconfirm\s+and\s+(?:place|order)\b",
    re.IGNORECASE,
)
_ORDER_CANCEL_INTENT_RE = re.compile(
    r"\bcancel\b[^.!?\n]{0,40}\border\b|\border\b[^.!?\n]{0,20}\bcancel\b",
    re.IGNORECASE,
)
_PAYMENT_INTENT_RE = re.compile(
    r"\b(?:pay|payment|payments|upi|card|wallet|netbanking|net\s+banking|refund|checkout\s+and\s+pay)\b"
    r"|\bpay\s+(?:now|online)\b",
    re.IGNORECASE,
)
_CART_MUTATION_RE = re.compile(
    r"\b("
    r"(?:add|put)\b[^.!?\n]{0,80}\b(?:to\s+(?:my\s+)?)?cart\b"
    r"|(?:remove|delete|drop)\b[^.!?\n]{0,80}\b(?:from\s+(?:my\s+)?)?cart\b"
    r"|(?:update|change|set|increase|decrease)\b[^.!?\n]{0,60}\b(?:qty|quantity|cart|item)\b"
    r"|clear\s+(?:my\s+)?cart\b"
    r")\b",
    re.IGNORECASE,
)
_CART_INTENT_E_RE = re.compile(
    r"(?:\b("
    r"(?:view|show|check|see|what'?s\s+in|whats\s+in)\s+(?:my\s+)?cart"
    r"|(?:add|put)\b[^.!?\n]{0,80}\b(?:to\s+(?:my\s+)?)?cart"
    r"|add\s+(?:\d+|one|two|three|four|five)\s+[a-z0-9_-]+"
    r"|(?:remove|delete|drop)\b[^.!?\n]{0,80}\b(?:from\s+(?:my\s+)?)?cart"
    r"|(?:update|change|set|increase|decrease)\b[^.!?\n]{0,60}\b(?:qty|quantity|cart|item)"
    r"|clear\s+(?:my\s+)?cart"
    r")\b|கார்ட்|कार्ट)",
    re.IGNORECASE,
)
_EXPLICIT_MUTATION_RE = re.compile(
    f"(?:{_CART_MUTATION_RE.pattern}|{_ORDER_PAYMENT_MUTATION_RE.pattern})",
    re.IGNORECASE,
)
_LIVE_CATALOG_HINT_RE = re.compile(
    r"(?:\b("
    r"restaurant|restaurants|menu|menus|dishes|dish|food\s+without|without\s+\w+|allerg\w*|"
    r"jain|find\s+(?:veg|vegetarian|non[- ]?veg|jain|eggetarian|spicy|mild|food|restaurants|dishes)|"
    r"show\s+(?:me\s+)?(?:all\s+)?(?:veg|vegetarian|non[- ]?veg|jain|egg|dishes|menu|restaurants|cuisines|cities)|"
    r"what\s+(?:dishes|foods?|restaurants?|cuisines?|cities|options?)\b|"
    r"under\s*₹?\s*\d+|below\s*₹?\s*\d+|less\s+than\s*₹?\s*\d+|this\s+restaurant|"
    r"south\s+indian|north\s+indian|chinese|street\s+food|healthy|desserts?|seafood|"
    r"bengaluru|bangalore|mumbai|delhi|hyderabad|chennai|pune|karur|"
    r"sapadu|saapadu|biryani|biriyani|dosa|thosai|idli|paneer|paratha|dal|roti|naan|"
    r"thali|samosa|chaat|pulao|tikka|masala|gulab|jamun|rasmalai|rice|salad|noodles|"
    r"chicken|fish|prawn|prawns|khichdi|kofta|brownie|custard|vada|pongal|upma|uttapam|"
    r"bhature|kathi|spicy|mild|cheapest|budget|R\d{3}|D\d{4}"
    r")\b|உணவகம்|உணவு|உணவுகள்|சைவ\s*உணவு|மெனு|बिरयानी|पनीर|डोसा|इडली)",
    re.IGNORECASE,
)
_DISQUALIFY_GREETING_RE = re.compile(
    r"(?:\b("
    r"restaurant|restaurants|hotel|menu|menus|dish|dishes|item|items|food|eat|hungry|craving|"
    r"veg|vegetarian|nonveg|non-veg|jain|egg|eggetarian|spicy|mild|peanut|peanuts|allerg\w*|"
    r"safe|price|cost|budget|under|below|less\s+than|cheap|rating|eta|delivery|"
    r"biryani|biriyani|dosa|thosai|idli|paneer|roti|thali|curry|rice|chai|coffee|sweet|"
    r"paratha|noodles|chicken|fish|prawn|brownie|samosa|chaat|gulab|jamun|rasmalai|"
    r"bengaluru|bangalore|mumbai|delhi|hyderabad|chennai|pune|karur|"
    r"cart|order|checkout|pay|recommend|find|show|search|list|suggest|get|saapadu|saivam"
    r")\b|₹|\d+|உணவு|உணவகம்|சைவ|மெனு|விலை)",
    re.IGNORECASE,
)
_PURE_GREETING_RE = re.compile(
    r"^\s*(?:"
    r"hi+|hello+|hey+|helo+|hii+|vanakkam|vanakam|namaste|namaskaram|"
    r"good\s+(?:morning|afternoon|evening)|"
    r"thanks?(?:\s+you)?(?:\s*[,!]?\s*(?:hello\s+again|what\s+(?:else\s+)?can\s+you\s+help(?:\s+(?:me\s+)?with)?))?|"
    r"thank\s+you(?:\s+(?:so|very)\s+much)?|"
    r"(?:hi+|hello+|hey+)\s*[!.,]?\s*what\s+(?:else\s+)?can\s+you\s+help(?:\s+me)?\s+with(?:\s+today)?|"
    r"nandri|nanri|shukriya|dhanyawad|ok(?:ay)?|cool|great|awesome|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|how\s+can\s+you\s+help|help(?:\s+me)?|"
    r"வணக்கம்|நன்றி|नमस्ते|धन्यवाद|शुक्रिया"
    r")(?:\s+(?:twiggy|genie))?(?:\s*[!.,?😊🙏👍]+)*\s*$",
    re.IGNORECASE,
)
_AUTO_MENU_NEED_RE = re.compile(
    r"(?:\b("
    r"dish|dishes|menu|item|items|food\s+without|without\s+\w+|allerg\w*|peanut\w*|"
    r"dairy|gluten|soy|sesame|shellfish|jain|under\s*₹?\s*\d+|below\s*₹?\s*\d+|"
    r"less\s+than\s*₹?\s*\d+|mild|less\s+spicy|spicy|biryani|dosa|idli|paneer|roti|"
    r"thali|curry|paratha|noodles|chicken|fish|prawn|brownie|samosa|chaat|gulab|jamun|"
    r"rasmalai|salad|rice|pongal|upma|desserts?|seafood"
    r")\b|மெனு|உணவுகள்|விலை|கீழ்)",
    re.IGNORECASE,
)
_PRICE_CAP_RE = re.compile(
    r"(?:(?:under|below|less\s+than|max(?:imum)?|within)\s*(?:₹|rs\.?|inr)?\s*(\d{1,5})"
    r"|₹\s*(\d{1,5})\s*(?:க்கு|ரூ)?\s*(?:குறை|கீழ்))",
    re.IGNORECASE,
)
_EXCLUSION_ALLERGEN_HINTS: tuple[tuple[str, str], ...] = (
    (r"\bpeanuts?\b", "peanut"),
    (r"\b(?:dairy|milk)\b", "dairy"),
    (r"\b(?:gluten|wheat)\b", "gluten"),
    (r"\bsoy(?:a)?\b", "soy"),
    (r"\beggs?\b", "egg"),
    (r"\bshellfish\b", "shellfish"),
    (r"\bsesame\b", "sesame"),
)


class TwiggyAgent:
    """JARVIS-style multi-step tool-calling agent orchestrator with Qwen3/Ollama + OpenAI fallback and human-in-the-loop approvals."""

    def __init__(
        self,
        primary_provider: Optional[ModelProvider] = None,
        fallback_provider: Optional[ModelProvider] = None,
        registry: Optional[AgentToolRegistry] = None,
        local_planner: Optional[ModelProvider] = None,
        tools_enabled: Optional[bool] = None,
        phase_d_chat_provider: Optional[ModelProvider] = None,
        phase_d_tool_provider: Optional[ModelProvider] = None,
        phase_d_mcp_client: Optional[McpStreamableHttpClient] = None,
        phase_d_registry_override: Optional[PhaseDMcpReadOnlyRegistry] = None,
        phase_d_force: bool = False,
        phase_d1_force: Optional[bool] = None,
        phase_d2_force: Optional[bool] = None,
        phase_e_force: Optional[bool] = None,
    ) -> None:
        self._custom_primary = primary_provider
        self._custom_fallback = fallback_provider
        self.registry = registry or tool_registry
        self.local_planner = local_planner or LocalToolPlannerProvider()
        self.tools_enabled = tools_enabled
        self._phase_d_chat_provider = phase_d_chat_provider
        self._phase_d_tool_provider = phase_d_tool_provider
        self._phase_d_mcp_client = phase_d_mcp_client
        self._phase_d_registry = phase_d_registry_override or phase_d_registry
        self._phase_d_force = phase_d_force
        self._phase_d1_force = phase_d1_force
        self._phase_d2_force = phase_d2_force
        self._phase_e_force = phase_e_force

    def _should_use_e_controlled_cart(self) -> bool:
        if self._phase_e_force is not None:
            return bool(self._phase_e_force)
        if not self._should_use_d1_fast_path():
            return False
        return bool(agent_settings.PHASE_E_CONTROLLED_CART_ENABLED)

    def _should_use_d1_fast_path(self) -> bool:
        if self._phase_d1_force is not None:
            return bool(self._phase_d1_force)
        if self._phase_d_chat_provider is not None or self._phase_d_tool_provider is not None:
            return False
        return bool(agent_settings.PHASE_D1_FAST_PATH_ENABLED)

    def _should_use_d2_hardening(self) -> bool:
        if self._phase_d2_force is not None:
            return bool(self._phase_d2_force)
        if not self._should_use_d1_fast_path():
            return False
        return bool(agent_settings.PHASE_D2_HARDENING_ENABLED)

    @staticmethod
    def _is_pure_greeting_or_smalltalk(message: str) -> bool:
        text = (message or "").strip()
        if not text or len(text) > 90:
            return False
        if _DISQUALIFY_GREETING_RE.search(text):
            return False
        return bool(_PURE_GREETING_RE.match(text))

    @staticmethod
    def _fast_greeting_reply(locale: str) -> str:
        if locale == "ta-IN":
            return (
                "வணக்கம்! நான் Twiggy Genie. உங்கள் நகரம், உணவு விருப்பம் (சைவம்/அசைவம்/ஜெயின்), "
                "பட்ஜெட் மற்றும் அலர்ஜி கட்டுப்பாடுகளுக்கு ஏற்ப உணவகங்கள் மற்றும் மெனுவைத் தேட உதவ முடியும்."
            )
        if locale == "hi-IN":
            return (
                "नमस्ते! मैं Twiggy Genie हूँ। मैं आपके शहर, डाइट (वेज/नॉन-वेज/जैन), बजट और "
                "एलर्जी सुरक्षा के अनुसार रेस्टोरेंट और मेन्यू खोजने में मदद कर सकता हूँ।"
            )
        return (
            "Hello! I'm Twiggy Genie. I can help you find verified restaurants, browse menus with ₹ prices, "
            "and filter by diet (veg, non-veg, Jain, eggetarian), budget, ratings, or allergens."
        )

    @staticmethod
    def _needs_automatic_menu_followup(
        message: str,
        actions_taken: List[Dict[str, Any]],
        recent_restaurants: List[Dict[str, Any]],
    ) -> bool:
        if not recent_restaurants:
            return False
        if any(a.get("tool") == "get_menu" and a.get("status") == "ok" for a in actions_taken):
            return False
        if not any(a.get("tool") == "search_restaurants" and a.get("status") == "ok" for a in actions_taken):
            return False
        return bool(_AUTO_MENU_NEED_RE.search(message or ""))

    @staticmethod
    def _pick_auto_menu_restaurant(
        restaurants: List[Dict[str, Any]],
        max_price: Optional[int],
    ) -> Optional[Dict[str, Any]]:
        open_rests = [r for r in restaurants if r.get("id") and r.get("is_open", True)]
        pool = open_rests or [r for r in restaurants if r.get("id")]
        if not pool:
            return None
        if max_price is not None and max_price <= 200:
            return sorted(
                pool,
                key=lambda r: (0 if (r.get("price_band") or 2) <= 1 else 1, -float(r.get("rating") or 0.0)),
            )[0]
        return pool[0]

    @staticmethod
    def _normalize_phase_d_tool_args(
        tname: str,
        args: Dict[str, Any],
        message: str,
        ctx: Dict[str, Any],
        nlu: Dict[str, Any],
        is_auto_chained: bool = False,
    ) -> Dict[str, Any]:
        """Deterministically align dietary/allergen safety and strip unrequested LLM-invented constraints."""
        out = dict(args)
        msg = message or ""
        history_user_text = " ".join(
            str(h.get("content") or "")
            for h in (ctx.get("history") or [])[-4:]
            if isinstance(h, dict) and h.get("role") == "user"
        )
        scope_text = f"{msg} {history_user_text}".strip()
        profile_diet = str(ctx.get("diet") or "").strip().lower()

        explicit_jain = bool(re.search(r"\bjain\b|जैन|ஜெயின்|சைவம்\s*பூண்டு\s*இல்லா", msg, re.IGNORECASE))
        explicit_nonveg = bool(
            re.search(r"\bnon[- ]?veg\b|\basaivam\b|அசைவ(?:ம்)?|नॉन\s*वेज|मांसाहारी", msg, re.IGNORECASE)
        )
        explicit_veg = (not explicit_jain and not explicit_nonveg) and bool(
            re.search(
                r"\b(?:veg|vegetarian|shakahari|saivam)\b|(?<!அ)சைவ(?:ம்)?|சுத்த\s*சைவ(?:ம்)?|शाकाहारी|\bवेज\b",
                msg,
                re.IGNORECASE,
            )
        )

        explicit_eggetarian = bool(re.search(r"\beggetarian\b|एगिटेरियन|முட்டை", msg, re.IGNORECASE))

        if explicit_jain:
            out["diet"] = "jain"
            if tname == "get_menu" and "jain_only" not in out:
                out["jain_only"] = True
        elif explicit_veg and profile_diet != "jain":
            # Prevent LLM mis-mapping Tamil "சைவ" -> "jain"
            out["diet"] = "veg"
            if tname == "get_menu" and out.get("jain_only") is True:
                out.pop("jain_only", None)
        elif explicit_nonveg and profile_diet in {"all", "nonveg"}:
            out["diet"] = "nonveg"
        elif explicit_eggetarian and profile_diet in {"all", "nonveg", "eggetarian"}:
            out["diet"] = "eggetarian"
        elif profile_diet == "all":
            # Keep diet unfiltered until the customer selects a diet filter or asks explicitly
            out.pop("diet", None)
        elif not out.get("diet") and nlu.get("diet") in {"veg", "nonveg", "jain", "eggetarian"}:
            out["diet"] = nlu["diet"]

        # Profile dietary safety floor: never relax a stricter stored restriction
        if profile_diet == "jain":
            out["diet"] = "jain"
        elif profile_diet == "veg" and out.get("diet") in {"nonveg", "eggetarian", None}:
            out["diet"] = "veg"
        elif profile_diet == "eggetarian" and out.get("diet") in {"nonveg", None}:
            out["diet"] = "eggetarian"

        # Strip unrequested LLM-invented filters so valid restaurants/dishes are never silently excluded
        if "max_eta" in out:
            has_eta_intent = (
                nlu.get("max_eta_minutes") is not None
                or bool(
                    re.search(
                        r"\b(mins?|minutes?|eta|fast(?:er|est)?|quick(?:ly)?|hurry|express|within\s+\d+|under\s+\d+\s*(?:min|m\b))\b"
                        r"|நிமிட|nimisham|मिनट",
                        msg,
                        re.IGNORECASE,
                    )
                )
            )
            if not has_eta_intent:
                out.pop("max_eta", None)

        if "min_rating" in out:
            has_rating_intent = (
                nlu.get("min_rating") is not None
                or bool(nlu.get("wants_top_rated"))
                or bool(
                    re.search(
                        r"\b(rating|rated|stars?|above\s*\d|over\s*\d|\d(?:\.\d)?\+|top|best)\b"
                        r"|மதிப்பீடு|ரேட்டிங்|रेटिंग",
                        msg,
                        re.IGNORECASE,
                    )
                )
            )
            if not has_rating_intent:
                out.pop("min_rating", None)

        if "max_spice" in out and not is_auto_chained:
            has_spice_intent = (
                nlu.get("max_spice") is not None
                or bool(
                    re.search(
                        r"\b(spice|spicy|mild(?:er)?|bland|non[- ]?spicy|low\s+spice)\b"
                        r"|காரம்|kaaram|kammi|तीखा|teekha",
                        msg,
                        re.IGNORECASE,
                    )
                )
            )
            if not has_spice_intent:
                out.pop("max_spice", None)

        if tname == "get_menu" and out.get("jain_only") is True:
            if not explicit_jain and profile_diet != "jain":
                out.pop("jain_only", None)

        if tname == "search_restaurants" and out.get("cuisine"):
            cuisine_words = [w for w in re.split(r"\s+", str(out["cuisine"]).strip().lower()) if len(w) >= 3]
            cuisine_in_scope = bool(nlu.get("cuisine_preference")) or any(
                re.search(rf"\b{re.escape(w)}\b", scope_text, re.IGNORECASE) for w in cuisine_words
            )
            if not cuisine_in_scope:
                out.pop("cuisine", None)

        if out.get("search"):
            s_low = str(out["search"]).strip().lower()
            generic_terms = {
                "veg", "vegetarian", "nonveg", "non-veg", "jain", "eggetarian",
                "food", "foods", "dish", "dishes", "restaurant", "restaurants",
                "menu", "menus", "meal", "meals", "lunch", "dinner", "breakfast",
                "healthy", "safe", "budget", "cheap", "peanut", "peanuts", "peanut-free",
            }
            hint = str(nlu.get("target_restaurant_hint") or "").strip().lower()
            dish_kws = {str(k).strip().lower() for k in (nlu.get("dish_keywords") or []) if str(k).strip()}
            in_msg_or_kw = (
                (len(s_low) >= 3 and re.search(rf"\b{re.escape(s_low)}\b", scope_text, re.IGNORECASE))
                or s_low == hint
                or s_low in dish_kws
            )
            if s_low in generic_terms or not in_msg_or_kw:
                out.pop("search", None)

        if "max_price" in out and not is_auto_chained:
            has_price_intent = (
                bool(_PRICE_CAP_RE.search(msg))
                or nlu.get("max_budget") is not None
                or bool(
                    re.search(
                        r"\b(cheap|budget|affordable|under|below|less\s+than|max(?:imum)?)\b|₹|rs\.?|inr|விலை|குறை|रुप|कम",
                        msg,
                        re.IGNORECASE,
                    )
                )
            )
            prof_budget = ctx.get("budget")
            if not has_price_intent and (prof_budget is None or int(out["max_price"]) != int(prof_budget)):
                out.pop("max_price", None)

        if tname == "search_restaurants":
            explicit_city_re = re.compile(
                r"\b(bengaluru|bangalore|mumbai|bombay|delhi|new\s+delhi|hyderabad|chennai|madras|pune|karur)\b"
                r"|பெங்களூர்|பெங்களூரு|சென்னை|மும்பை|டெல்லி|ஹைதராபாத்|புனே",
                re.IGNORECASE,
            )
            if not explicit_city_re.search(scope_text) and ctx.get("city"):
                out["city"] = str(ctx["city"])
            if out.get("is_open") is False and not re.search(r"\bclosed\b", msg, re.IGNORECASE):
                out.pop("is_open", None)

        merged_allergens = sorted(
            {str(a).strip().lower() for a in (ctx.get("allergens") or []) if str(a).strip()}
            | {str(a).strip().lower() for a in (nlu.get("allergens") or []) if str(a).strip()}
            | {str(a).strip().lower() for a in (out.get("exclude_allergens") or []) if str(a).strip()}
        )
        if merged_allergens:
            out["exclude_allergens"] = merged_allergens
            if tname == "get_menu" and (
                is_auto_chained
                or re.search(r"\b(without|allerg\w*|safe)\b|இல்லாமல்|அலர்ஜி|बिना|रहित", msg, re.IGNORECASE)
            ):
                out["safe_only"] = True

        return out

    @staticmethod
    def _build_auto_menu_arguments(
        message: str,
        ctx: Dict[str, Any],
        target_restaurant: Dict[str, Any],
        last_search_args: Dict[str, Any],
        nlu: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        args: Dict[str, Any] = {"restaurant_id": str(target_restaurant["id"])}
        diet = last_search_args.get("diet") or (nlu or {}).get("diet") or ctx.get("diet")
        if diet in {"veg", "nonveg", "jain", "eggetarian"}:
            args["diet"] = diet

        msg = message or ""
        if re.search(r"\bjain\b|जैन|ஜெயின்|சைவம்\s*பூண்டு\s*இல்லா", msg, re.IGNORECASE):
            args["jain_only"] = True

        pmatch = _PRICE_CAP_RE.search(msg)
        if pmatch:
            pval_str = next((g for g in pmatch.groups() if g), None)
            pval = int(pval_str) if pval_str else 0
            if 1 <= pval <= 50000:
                args["max_price"] = pval
        elif isinstance((nlu or {}).get("max_budget"), int) and 1 <= int((nlu or {})["max_budget"]) <= 50000:
            args["max_price"] = int((nlu or {})["max_budget"])
        elif isinstance(last_search_args.get("max_price"), int) and last_search_args["max_price"] > 0:
            args["max_price"] = int(last_search_args["max_price"])

        if re.search(r"\b(mild|less\s+spicy|not\s+spicy)\b", msg, re.IGNORECASE):
            args["max_spice"] = 1

        inferred_allergens: set[str] = set()
        if re.search(r"\b(without|free|allerg\w*)\b", msg, re.IGNORECASE):
            for pat, canonical in _EXCLUSION_ALLERGEN_HINTS:
                if re.search(pat, msg, re.IGNORECASE):
                    inferred_allergens.add(canonical)
        user_allergens = [str(a).strip().lower() for a in (ctx.get("allergens") or []) if str(a).strip()]
        nlu_allergens = [str(a).strip().lower() for a in ((nlu or {}).get("allergens") or []) if str(a).strip()]
        combined_allergens = sorted(
            set(user_allergens)
            | {str(a).strip().lower() for a in (last_search_args.get("exclude_allergens") or []) if str(a).strip()}
            | inferred_allergens
            | set(nlu_allergens)
        )
        if combined_allergens:
            args["exclude_allergens"] = combined_allergens
            args["safe_only"] = True

        return args

    @staticmethod
    def _format_grounded_catalog_timeout_fallback(stage: Dict[str, Any], locale: str) -> str:
        header = (
            "AI phrasing timed out; here are the verified read-only catalog results:"
            if locale == "en-IN"
            else (
                "AI பதில் நேரம் முடிந்தது; சரிபார்க்கப்பட்ட மெனு விவரங்கள் கீழே:"
                if locale == "ta-IN"
                else "AI उत्तर में समय सीमा समाप्त हुई; सत्यापित कैटलॉग परिणाम नीचे हैं:"
            )
        )
        lines: List[str] = [header]
        dishes = stage.get("recommendations") or []
        restaurants = stage.get("recent_restaurants") or []
        if dishes:
            for d in dishes[:5]:
                lines.append(
                    f"- {d.get('name')} ({d.get('id')}): ₹{d.get('price')} | {d.get('veg_type') or 'veg'} | "
                    f"Allergy Shield: {d.get('safety_status', 'UNKNOWN')} "
                    f"(cross-contamination: {d.get('cross_contamination_status', 'UNKNOWN')})"
                )
        elif restaurants:
            for r in restaurants[:5]:
                lines.append(
                    f"- {r.get('name')} ({r.get('id')}, {r.get('city')}) — {r.get('cuisine')}, "
                    f"Rating {r.get('rating')}, ETA {r.get('eta_minutes')} min"
                )
        return "\n".join(lines)

    @staticmethod
    async def _resident_model_names(provider: ModelProvider) -> List[str]:
        fn = getattr(provider, "list_running_models", None)
        if not callable(fn):
            return []
        try:
            running = await fn()
            return [str(m.get("name") or m.get("model") or "").strip() for m in running if isinstance(m, dict)]
        except Exception:
            return []

    def _choose_synthesis_provider(
        self, stage: Dict[str, Any], locale: str
    ) -> tuple[ModelProvider, int, Optional[int], bool]:
        """Return (provider, num_predict, num_ctx, needs_exclusive_switch) maximizing warm residency and RAM safety."""
        if stage.get("fast_path") and agent_settings.PHASE_D1_STICKY_MODEL_ENABLED and locale != "ta-IN":
            return (
                stage["tool_provider"],
                int(agent_settings.OLLAMA_TOOL_SYNTHESIS_NUM_PREDICT),
                None,
                False,
            )
        if locale == "ta-IN" and stage.get("hardened_d2"):
            return (
                stage["chat_provider"],
                int(agent_settings.OLLAMA_TAMIL_SYNTHESIS_NUM_PREDICT),
                int(agent_settings.OLLAMA_TAMIL_NUM_CTX),
                True,
            )
        return stage["chat_provider"], int(agent_settings.OLLAMA_CHAT_NUM_PREDICT), None, True

    def _is_phase_d_enabled(self, primary: ModelProvider, auth_token: Optional[str]) -> bool:
        if self._phase_d_force or self._phase_d_chat_provider is not None or self._phase_d_tool_provider is not None:
            return bool(auth_token)
        return (
            bool(agent_settings.PHASE_D_READ_ONLY_TOOLS_ENABLED)
            and self._custom_primary is None
            and isinstance(primary, (OllamaProvider, GeminiProvider, OpenAIResponsesProvider))
            and bool(auth_token)
        )

    def _get_phase_d_providers(self) -> tuple[ModelProvider, ModelProvider]:
        effective = agent_settings.effective_ai_provider()
        if (
            self._phase_d_chat_provider is None
            and self._phase_d_tool_provider is None
            and effective == "gemini"
        ):
            chat_model = (agent_settings.GEMINI_MODEL or "gemini-3.1-flash-lite-preview").strip()
            tool_model = (agent_settings.GEMINI_TOOL_MODEL or chat_model).strip()
            chat_p = GeminiProvider(model=chat_model)
            tool_p = chat_p if tool_model == chat_model else GeminiProvider(model=tool_model)
            return chat_p, tool_p
        if (
            self._phase_d_chat_provider is None
            and self._phase_d_tool_provider is None
            and effective == "openai"
        ):
            openai_p = OpenAIResponsesProvider()
            return openai_p, openai_p
        chat_p = self._phase_d_chat_provider or OllamaProvider(
            model=(agent_settings.OLLAMA_CHAT_MODEL or agent_settings.OLLAMA_MODEL).strip()
        )
        tool_p = self._phase_d_tool_provider or OllamaProvider(
            model=agent_settings.OLLAMA_TOOL_MODEL.strip()
        )
        return chat_p, tool_p

    @asynccontextmanager
    async def _inference_slot_if_needed(self, provider: ModelProvider):
        if isinstance(provider, OllamaProvider):
            async with ollama_inference_slot():
                yield
        else:
            yield

    @staticmethod
    async def _ensure_exclusive_residency(provider: ModelProvider) -> Dict[str, Any]:
        fn = getattr(provider, "ensure_exclusive_residency", None)
        if callable(fn):
            return await fn()
        return {"unloaded": [], "switch_latency_ms": 0.0}

    @staticmethod
    def _is_explicit_mutation_request(message: str, phase_e_enabled: bool = False) -> bool:
        text = message or ""
        if _ORDER_PAYMENT_MUTATION_RE.search(text):
            return True
        if not phase_e_enabled and _CART_MUTATION_RE.search(text):
            return True
        return False

    @staticmethod
    def _order_checkout_intent(message: str) -> Optional[str]:
        """Classify deterministic backend-only checkout intents (payments/cancellation stay disabled)."""
        text = (message or "").strip()
        if not text:
            return None
        low = text.lower()
        if _PAYMENT_INTENT_RE.search(text) or re.search(r"\bpay\b", low):
            return "payment"
        if _ORDER_CANCEL_INTENT_RE.search(text):
            return "cancel_order"
        if _ORDER_PREVIEW_INTENT_RE.search(text):
            return "preview_order"
        if _ORDER_PLACE_INTENT_RE.search(text):
            return "place_order"
        if _ORDER_PAYMENT_MUTATION_RE.search(text):
            return "place_order"
        return None

    @staticmethod
    def _requires_live_catalog_lookup(message: str, phase_e_enabled: bool = False) -> bool:
        text = message or ""
        if _ORDER_PAYMENT_MUTATION_RE.search(text):
            return False
        if not phase_e_enabled and _CART_MUTATION_RE.search(text):
            return False
        if phase_e_enabled and _CART_INTENT_E_RE.search(text):
            return True
        return bool(_LIVE_CATALOG_HINT_RE.search(text))

    @staticmethod
    def _resolve_phase_e_cart_proposal_args(
        raw_args: Dict[str, Any],
        ctx: Dict[str, Any],
        message: str,
    ) -> Dict[str, Any]:
        """Resolve human-friendly dish names / ordinals to verified IDs without guessing unseen records."""
        resolved = dict(raw_args or {})
        action = str(resolved.get("action") or "add_to_cart").strip()
        msg = message or ""
        low_msg = msg.lower()

        if action == "add_to_cart":
            recs = list(ctx.get("recent_recommendations") or [])
            valid_rec_ids = {str(r.get("dish_id") or r.get("id") or "").strip() for r in recs} - {""}
            llm_did = str(resolved.get("dish_id") or "").strip()
            # Drop hallucinated dish_id if user didn't explicitly type that ID and it isn't in recent recommendations
            if llm_did and valid_rec_ids and llm_did not in valid_rec_ids and llm_did.lower() not in low_msg:
                resolved.pop("dish_id", None)

            if not resolved.get("dish_id"):
                idx = None
                if re.search(r"\b(first|1st|one)\b", low_msg) and len(recs) >= 1 and not re.search(r"\b(two|three|second|2nd|third|3rd)\b", low_msg):
                    idx = 0
                elif re.search(r"\b(second|2nd)\b", low_msg) and len(recs) >= 2:
                    idx = 1
                elif re.search(r"\b(third|3rd)\b", low_msg) and len(recs) >= 3:
                    idx = 2
                if idx is not None:
                    resolved["dish_id"] = str(recs[idx].get("dish_id") or recs[idx].get("id") or "")
                else:
                    target_name = str(resolved.get("dish_name") or "").strip().lower()
                    for rec in recs:
                        rname = str(rec.get("dish_name") or rec.get("name") or "").strip().lower()
                        rid = str(rec.get("dish_id") or rec.get("id") or "").strip()
                        if not rname or not rid:
                            continue
                        if (target_name and (target_name in rname or rname in target_name)) or rname in low_msg:
                            resolved["dish_id"] = rid
                            break
                        if any(tok in rname and tok in low_msg for tok in rname.split() if len(tok) >= 4):
                            resolved["dish_id"] = rid
                            break

            if "replace_existing_restaurant_cart" not in resolved:
                resolved["replace_existing_restaurant_cart"] = bool(
                    re.search(r"\b(replace|switch\s+restaurant|clear\s+and\s+add)\b", low_msg)
                )
        elif action in {"update_cart_item", "remove_cart_item"}:
            cart_items = list(ctx.get("active_cart_items") or [])
            valid_cids = {str(ci.get("cart_item_id") or "").strip() for ci in cart_items} - {""}
            valid_dids = {str(ci.get("dish_id") or "").strip() for ci in cart_items} - {""}
            # Discard ungrounded placeholder IDs invented by the LLM (e.g., CI001 / D001)
            if resolved.get("cart_item_id") and str(resolved["cart_item_id"]).strip() not in valid_cids:
                resolved.pop("cart_item_id", None)
            if resolved.get("dish_id") and str(resolved["dish_id"]).strip() not in valid_dids:
                resolved.pop("dish_id", None)

            if not resolved.get("cart_item_id") and not resolved.get("dish_id"):
                target_name = str(resolved.get("dish_name") or "").strip().lower()
                matched_item: Optional[Dict[str, Any]] = None
                for ci in cart_items:
                    cname = str(ci.get("dish_name") or "").strip().lower()
                    if target_name and (target_name in cname or cname in target_name):
                        matched_item = ci
                        break
                    if cname and (cname in low_msg or any(tok in low_msg for tok in cname.split() if len(tok) >= 4)):
                        matched_item = ci
                        break
                if matched_item is None and len(cart_items) == 1:
                    matched_item = cart_items[0]
                if matched_item is not None:
                    resolved["cart_item_id"] = str(matched_item["cart_item_id"])
                    resolved["dish_id"] = str(matched_item["dish_id"])

        return {k: v for k, v in resolved.items() if v is not None and v != ""}

    @staticmethod
    def _read_only_refusal_message(message: str, locale: str, phase_e_enabled: bool = False) -> str:
        low = (message or "").lower()
        if "order" in low or "checkout" in low or "pay" in low:
            if phase_e_enabled:
                if locale == "ta-IN":
                    return (
                        "கட்டணம் மற்றும் ஆர்டர் ரத்து செய்யும் வசதிகள் Phase F வரை செயல்படுத்தப்படவில்லை. "
                        "ஆர்டரை preview செய்து, உங்கள் தனிப்பட்ட உறுதிப்படுத்தலுடன் மட்டுமே place செய்யலாம்."
                    )
                if locale == "hi-IN":
                    return (
                        "भुगतान और ऑर्डर रद्द करने की सुविधा Phase F तक सक्षम नहीं है। "
                        "आप ऑर्डर का preview देख सकते हैं और स्पष्ट पुष्टि के बाद ही ऑर्डर place कर सकते हैं।"
                    )
                return (
                    "Payment collection and order cancellation are disabled until Phase F. "
                    "You can ask me to preview your order or create an order-confirmation proposal that you explicitly approve before placement."
                )
            if locale == "ta-IN":
                return "தற்போது இந்த read-only நிலையில் ஆர்டர் செய்தல் மற்றும் கட்டண வசதி செயல்படுத்தப்படவில்லை. உணவகங்கள் மற்றும் உணவுப் பட்டியலைத் தேட நான் உதவ முடியும்."
            if locale == "hi-IN":
                return "इस read-only चरण में ऑर्डर प्लेस करना या पेमेंट करना अभी सक्षम नहीं है। मैं आपके लिए रेस्टोरेंट और मेन्यू खोजने में मदद कर सकता हूँ।"
            return (
                "Order placement, preview checkout, and payments are not enabled in this read-only phase. "
                "I can help you search restaurants and browse verified menus right now."
            )
        if locale == "ta-IN":
            return "தற்போது இந்த read-only நிலையில் கார்ட் மாற்றங்கள் செயல்படுத்தப்படவில்லை. பாதுகாப்பான உணவுகளைத் தேட நான் உதவ முடியும்."
        if locale == "hi-IN":
            return "इस read-only चरण में कार्ट में बदलाव अभी सक्षम नहीं हैं। मैं आपके लिए सुरक्षित रेस्टोरेंट और डिश खोजने में मदद कर सकता हूँ।"
        return (
            "Cart modifications are not enabled in this read-only phase. "
            "I can search restaurants and show verified menu dishes and prices right now."
        )

    def _should_enable_tools(self, primary: ModelProvider) -> bool:
        if self.tools_enabled is not None:
            return bool(self.tools_enabled)
        if self._custom_primary is not None and not isinstance(primary, OllamaProvider):
            return True
        return bool(agent_settings.PHASE_C_TOOLS_ENABLED)

    @staticmethod
    def _model_name(provider: ModelProvider) -> Optional[str]:
        m = getattr(provider, "model", None)
        if m:
            return str(m)
        pname = getattr(provider, "provider_name", "")
        if ":" in pname:
            return pname.split(":", 1)[1]
        return pname or None

    @staticmethod
    def _compact_context_summary(ctx: Dict[str, Any], locale: str, has_tools: bool) -> str:
        if has_tools:
            return str(ctx.get("context_summary") or "")
        allergens = ctx.get("allergens") or ["none"]
        diet_val = ctx.get("diet") or "all"
        diet_label = "all (unrestricted; user decides via post-login filter)" if diet_val == "all" else diet_val
        ov = ctx.get("dataset_overview") or {}
        ov_str = (
            f" Dataset: {ov.get('restaurants_total')} restaurants, {ov.get('dishes_total')} dishes, "
            f"cities={ov.get('cities')}, cuisines={ov.get('cuisines')}."
            if ov
            else ""
        )
        return (
            f"Profile: city={ctx.get('city')}, diet={diet_label}, "
            f"allergens={allergens}, budget_inr={ctx.get('budget')}, locale={locale}.{ov_str}"
        )

    @staticmethod
    async def _call_provider_generate(
        provider: ModelProvider,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: Optional[int] = None,
        num_ctx: Optional[int] = None,
        timeout_override: Optional[float] = None,
    ) -> Dict[str, Any]:
        params = inspect.signature(provider.generate).parameters
        kwargs: Dict[str, Any] = {}
        if num_predict is not None and "num_predict" in params:
            kwargs["num_predict"] = num_predict
        if num_ctx is not None and "num_ctx" in params:
            kwargs["num_ctx"] = num_ctx
        if timeout_override is not None and "timeout_override" in params:
            kwargs["timeout_override"] = timeout_override

        coro = provider.generate(messages, tools, **kwargs)
        if timeout_override is not None:
            try:
                return await asyncio.wait_for(coro, timeout=float(timeout_override) + 1.5)
            except asyncio.TimeoutError as exc:
                raise ProviderTimeoutError(
                    f"AI generation timed out after {float(timeout_override):.1f}s"
                ) from exc
        return await coro

    def _resolve_providers(self) -> tuple[ModelProvider, Optional[ModelProvider]]:
        if self._custom_primary is not None:
            return self._custom_primary, self._custom_fallback

        pref = agent_settings.effective_ai_provider()
        if pref == "gemini":
            primary: ModelProvider = GeminiProvider()
        elif pref == "openai":
            primary = OpenAIResponsesProvider()
        elif pref == "local":
            primary = self.local_planner
        else:
            primary = OllamaProvider()

        fallback: Optional[ModelProvider] = None
        if agent_settings.AI_FALLBACK_ENABLED:
            fb_pref = (agent_settings.TWIGGY_FALLBACK_PROVIDER or "openai").lower().strip()
            if fb_pref == "gemini" and agent_settings.GEMINI_API_KEY:
                fallback = GeminiProvider()
            elif fb_pref == "openai" and agent_settings.OPENAI_API_KEY:
                fallback = OpenAIResponsesProvider()
            elif fb_pref == "local":
                fallback = self.local_planner
        return primary, fallback

    def _select_chat_provider(self, primary: ModelProvider, has_tools: bool) -> ModelProvider:
        if (
            self._custom_primary is None
            and not has_tools
            and isinstance(primary, OllamaProvider)
            and agent_settings.OLLAMA_CHAT_MODEL
            and agent_settings.OLLAMA_CHAT_MODEL.strip() != primary.model
        ):
            return OllamaProvider(model=agent_settings.OLLAMA_CHAT_MODEL.strip())
        return primary

    @staticmethod
    def _resolve_locale(message: str, requested_language: str) -> str:
        if requested_language in {"en-IN", "ta-IN", "hi-IN"}:
            return requested_language
        if extract_tamil_language_signal(message):
            return "ta-IN"
        det = detect_language(message).get("detected", "en")
        return to_locale_code(det)

    async def _invoke_model(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        allow_dev_fallback: bool = False,
        num_predict: Optional[int] = None,
        primary_override: Optional[ModelProvider] = None,
    ) -> tuple[Dict[str, Any], str, Optional[str], bool]:
        primary, fallback = self._resolve_providers()
        effective_primary = primary_override or primary
        try:
            res = await self._call_provider_generate(effective_primary, messages, tools, num_predict=num_predict)
            return res, getattr(effective_primary, "provider_name", "primary"), self._model_name(effective_primary), False
        except (ProviderUnavailableError, ModelNotFoundError) as primary_err:
            if fallback is not None and not isinstance(primary_err, ModelNotFoundError):
                res = await self._call_provider_generate(fallback, messages, tools, num_predict=num_predict)
                return res, getattr(fallback, "provider_name", "fallback"), self._model_name(fallback), True
            # Never silently mask an outage with LocalToolPlannerProvider unless explicitly permitted
            if allow_dev_fallback and agent_settings.AI_FALLBACK_ENABLED:
                res = await self.local_planner.generate(messages, tools)
                return (
                    res,
                    f"{self.local_planner.provider_name} ({type(primary_err).__name__})",
                    self._model_name(self.local_planner),
                    True,
                )
            raise

    async def run(
        self,
        db: Session,
        user: User,
        message: str,
        conversation_id: Optional[str] = None,
        requested_language: str = "auto",
        allow_dev_fallback: bool = False,
        status_callback: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
        auth_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        locale = self._resolve_locale(message, requested_language)
        conv = get_or_create_conversation(
            db, user, conversation_id=conversation_id, title_hint=message[:80], language=locale
        )
        ctx = build_agent_context(db, user, conv.id, locale)
        append_message(db, conv, role="user", content=message, language=locale)

        primary, _ = self._resolve_providers()
        if self._is_phase_d_enabled(primary, auth_token):
            return await self._run_phase_d_non_streaming(
                db=db,
                user=user,
                conv=conv,
                ctx=ctx,
                message=message,
                locale=locale,
                auth_token=str(auth_token),
                t0=t0,
                status_callback=status_callback,
            )

        has_tools = self._should_enable_tools(primary) and bool(self.registry)
        effective_primary = self._select_chat_provider(primary, has_tools)
        history_slice = ctx["history"] if has_tools else ctx["history"][-agent_settings.OLLAMA_CHAT_HISTORY_LIMIT :]
        compact_summary = self._compact_context_summary(ctx, locale, has_tools)

        system_prompt = build_system_prompt(
            think=agent_settings.OLLAMA_THINK,
            extra_context=compact_summary,
            locale=locale,
            has_tools=has_tools,
        )
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *history_slice,
            {"role": "user", "content": message},
        ]

        actions_taken: List[Dict[str, Any]] = []
        recommendations: List[Dict[str, Any]] = []
        pending_actions: List[Dict[str, Any]] = []
        cart_snapshot: Optional[Dict[str, Any]] = None
        checkout_preview: Optional[Dict[str, Any]] = None
        seen_calls: set[str] = set()
        used_provider = ""
        used_model: Optional[str] = None
        fallback_used = False
        filtered_reasoning = False
        total_cost = 0.0
        final_reply = ""
        last_usage: Dict[str, Any] = {}

        tool_schemas = self.registry.schemas() if has_tools else []
        num_predict = None if has_tools else agent_settings.OLLAMA_CHAT_NUM_PREDICT
        max_steps = agent_settings.TWIGGY_MAX_TOOL_CALLS if has_tools else 1

        for step_idx in range(max_steps):
            if status_callback:
                maybe = status_callback("thinking", {"step": step_idx + 1, "language": locale})
                if asyncio.iscoroutine(maybe):
                    await maybe

            result, prov_name, prov_model, did_fb = await self._invoke_model(
                messages,
                tool_schemas,
                allow_dev_fallback=allow_dev_fallback,
                num_predict=num_predict,
                primary_override=effective_primary,
            )
            used_provider = prov_name
            used_model = prov_model
            fallback_used = fallback_used or did_fb
            usage = result.get("usage") or {}
            last_usage = usage
            total_cost += float(usage.get("estimated_cost_usd") or 0.0)
            flags = result.get("filter_flags") or {}
            if any(flags.values()):
                filtered_reasoning = True

            raw_content = result.get("content", "") or ""
            clean_content, safety_flags = sanitize_customer_response(raw_content)
            if any(safety_flags.values()):
                filtered_reasoning = True

            calls = (result.get("tool_calls") or []) if has_tools else []
            messages.append(
                {
                    "role": result.get("role", "assistant"),
                    "content": clean_content,
                    "tool_calls": calls,
                }
            )
            if not calls:
                final_reply = clean_content.strip()
                break

            for call in calls:
                fn_block = call.get("function") or {}
                name = str(fn_block.get("name") or "")
                raw_args = fn_block.get("arguments", {})
                call_id = call.get("id") or f"call_{step_idx}_{name}"

                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    if not isinstance(args, dict):
                        raise ToolValidationError("Tool arguments must be a JSON object")
                except (json.JSONDecodeError, ToolValidationError) as arg_err:
                    err_out = {"status": "error", "detail": str(arg_err)}
                    actions_taken.append({"tool": name, "status": "validation_error", "detail": str(arg_err)})
                    messages.append({"role": "tool", "call_id": call_id, "tool_name": name, "content": json.dumps(err_out)})
                    continue

                sig = f"{name}:{json.dumps(args, sort_keys=True)}"
                if sig in seen_calls:
                    dup_out = {"status": "skipped_duplicate", "detail": "Duplicate identical tool call skipped in same turn"}
                    messages.append({"role": "tool", "call_id": call_id, "tool_name": name, "content": json.dumps(dup_out)})
                    continue
                seen_calls.add(sig)

                if status_callback:
                    maybe_ex = status_callback("executing", {"tool": name})
                    if asyncio.iscoroutine(maybe_ex):
                        await maybe_ex

                try:
                    output = await self.registry.execute(
                        name=name, args=args, db=db, user=user, conversation_id=conv.id
                    )
                    status_label = str(output.get("status") or "ok")
                    actions_taken.append({"tool": name, "arguments": args, "status": status_label})

                    if name in {"recommend_food", "search_dishes"}:
                        recs = output.get("recommendations") or output.get("dishes") or []
                        if recs:
                            recommendations = recs[:6]
                    if output.get("status") == "confirmation_required" and output.get("proposal"):
                        pending_actions.append(output["proposal"])
                    if output.get("cart"):
                        cart_snapshot = output["cart"]
                    if output.get("preview"):
                        checkout_preview = output["preview"]

                    messages.append({"role": "tool", "call_id": call_id, "tool_name": name, "content": json.dumps(output)})
                except ToolValidationError as tv_err:
                    err_out = {"status": "rejected_tool", "detail": str(tv_err)}
                    actions_taken.append({"tool": name, "status": "rejected", "detail": str(tv_err)})
                    messages.append({"role": "tool", "call_id": call_id, "tool_name": name, "content": json.dumps(err_out)})
                except Exception as ex_err:
                    err_out = {"status": "error", "detail": str(ex_err)}
                    actions_taken.append({"tool": name, "status": "error", "detail": str(ex_err)})
                    messages.append({"role": "tool", "call_id": call_id, "tool_name": name, "content": json.dumps(err_out)})

        if not final_reply:
            final_reply = (
                "தற்போது இந்த கோரிக்கையை பாதுகாப்பாக முடிக்க முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
                if locale == "ta-IN"
                else (
                    "मैं इस अनुरोध को सुरक्षित रूप से पूरा नहीं कर सका। कृपया दोबारा प्रयास करें।"
                    if locale == "hi-IN"
                    else "I couldn't complete that request safely within the tool-call limit. Please refine your request."
                )
            )

        if not pending_actions and has_tools:
            pending_actions = list_pending_proposals(db, user, conversation_id=conv.id)

        voice_summary = clean_spoken_text(final_reply, locale)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        append_message(
            db,
            conv,
            role="assistant",
            content=final_reply,
            language=locale,
            tool_calls=actions_taken,
            metadata={
                "provider": used_provider,
                "model": used_model,
                "fallback_used": fallback_used,
                "filtered_reasoning": filtered_reasoning,
                "streamed": False,
                "voice_summary": voice_summary,
                "recommendations": recommendations,
                "pending_actions": pending_actions,
                "usage": last_usage,
                "latency_ms": latency_ms,
                "estimated_cost_usd": round(total_cost, 6),
            },
        )

        return {
            "conversation_id": conv.id,
            "reply": final_reply,
            "voice_summary": voice_summary,
            "language": locale,
            "provider": used_provider,
            "model": used_model,
            "provider_fallback_used": fallback_used,
            "filtered_reasoning": filtered_reasoning,
            "streamed": False,
            "actions": actions_taken,
            "recommendations": recommendations,
            "pending_actions": pending_actions,
            "cart": cart_snapshot,
            "checkout_preview": checkout_preview,
            "latency_ms": latency_ms,
            "estimated_cost_usd": round(total_cost, 6),
        }

    @staticmethod
    async def _execute_phase_d_tool_with_fallback(
        active_registry: PhaseDMcpReadOnlyRegistry,
        tname: str,
        validated_args: Dict[str, Any],
        auth_token: str,
        active_mcp: McpStreamableHttpClient,
        allow_db_fallback: bool,
        db: Optional[Session],
        user: User,
    ) -> tuple[Dict[str, Any], str]:
        try:
            out = await active_registry.execute(
                tname, validated_args, auth_token=auth_token, client=active_mcp
            )
            return out, "mcp"
        except McpUnavailableError:
            if not allow_db_fallback or db is None:
                raise
            if tname == "search_restaurants":
                rows = search_restaurants(
                    db=db,
                    user=user,
                    city=validated_args.get("city"),
                    cuisine=validated_args.get("cuisine"),
                    search=validated_args.get("search"),
                    diet=validated_args.get("diet"),
                    exclude_allergens=validated_args.get("exclude_allergens"),
                    min_rating=validated_args.get("min_rating"),
                    max_price=validated_args.get("max_price"),
                    max_eta=validated_args.get("max_eta"),
                    is_open=validated_args.get("is_open"),
                    limit=int(validated_args.get("limit") or 10),
                )
                return normalize_mcp_output(
                    "search_restaurants",
                    {
                        "tool_version": "1.0.0",
                        "count": len(rows),
                        "restaurants": [r.model_dump() for r in rows],
                    },
                ), "db_verified"
            if tname == "get_menu":
                rest_id = str(validated_args.get("restaurant_id") or "")
                rows = get_restaurant_menu(
                    db=db,
                    restaurant_id=rest_id,
                    user=user,
                    diet=validated_args.get("diet"),
                    exclude_allergens=validated_args.get("exclude_allergens"),
                    max_price=validated_args.get("max_price"),
                    max_spice=validated_args.get("max_spice"),
                    jain_only=validated_args.get("jain_only"),
                    search=validated_args.get("search"),
                    safe_only=bool(validated_args.get("safe_only")),
                )
                return normalize_mcp_output(
                    "get_menu",
                    {
                        "tool_version": "1.0.0",
                        "restaurant_id": rest_id,
                        "count": len(rows),
                        "dishes": [d.model_dump() for d in rows],
                    },
                ), "db_verified"
            if tname == "view_cart":
                cart = get_or_create_active_cart(db, user.id)
                out = build_cart_response(db, user, cart, persist_safety_audit=False)
                return normalize_mcp_output("view_cart", out.model_dump()), "db_verified"
            raise

    async def _run_phase_d_stage_before_synthesis(
        self,
        user: User,
        ctx: Dict[str, Any],
        message: str,
        locale: str,
        auth_token: str,
        status_callback: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
        db: Optional[Session] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run Phase D/D.1/D.2/E triage + MCP retrieval + optional confirmation-gated cart proposals."""
        chat_provider, tool_provider = self._get_phase_d_providers()
        history_slice = ctx["history"][-agent_settings.OLLAMA_CHAT_HISTORY_LIMIT :]
        compact_summary = self._compact_context_summary(ctx, locale, has_tools=False)
        actions_taken: List[Dict[str, Any]] = []
        recent_restaurants: List[Dict[str, Any]] = list(ctx.get("recent_restaurants") or [])
        recommendations: List[Dict[str, Any]] = []
        pending_actions: List[Dict[str, Any]] = []
        cart_snapshot: Optional[Dict[str, Any]] = None
        tool_blocks: List[str] = []
        model_switches: List[Dict[str, Any]] = []
        filtered_reasoning = False
        fast_path = self._should_use_d1_fast_path()
        hardened_d2 = self._should_use_d2_hardening()
        phase_e_enabled = self._should_use_e_controlled_cart()
        active_registry = (
            phase_e_registry
            if (phase_e_enabled and self._phase_d_registry is phase_d_registry)
            else self._phase_d_registry
        )

        # Step 0a (Phase E / F-04): Deterministic backend-only checkout preview + HITL place-order proposal.
        # Raw order/payment tools are never exposed to the LLM; Phase E's exact 4-tool allowlist stays intact.
        if phase_e_enabled and db is not None:
            order_intent = self._order_checkout_intent(message)
            if order_intent in {"preview_order", "place_order"}:
                tool_label = "order_preview" if order_intent == "preview_order" else "place_order_proposal"
                if status_callback:
                    maybe_chk = status_callback("executing", {"tool": tool_label})
                    if asyncio.iscoroutine(maybe_chk):
                        await maybe_chk
                checkout_preview_payload: Optional[Dict[str, Any]] = None
                checkout_actions: List[Dict[str, Any]] = []
                checkout_pending: List[Dict[str, Any]] = []
                checkout_reply = ""
                try:
                    preview = preview_order(db, user, OrderPreviewRequest())
                    checkout_preview_payload = preview.model_dump(mode="json")
                    item_count = sum(int(i.quantity) for i in preview.items)
                    if order_intent == "preview_order":
                        checkout_actions.append(
                            {
                                "tool": "order_preview",
                                "status": "ok",
                                "confirmation_id": preview.confirmation_id,
                                "total_amount": preview.total_amount,
                                "requires_high_value_ack": preview.requires_high_value_ack,
                            }
                        )
                        checkout_reply = (
                            f"Order preview for {preview.restaurant_name}: {item_count} item(s), "
                            f"subtotal Rs {preview.subtotal}, tax Rs {preview.tax_amount}, "
                            f"delivery fee Rs {preview.delivery_fee}, discount Rs {preview.discount_amount}, "
                            f"total payable Rs {preview.total_amount} (ETA {preview.eta_minutes} min). "
                            f"Allergy Shield: {preview.safety_status}; cross-contamination status UNKNOWN. "
                            "No order has been placed. Say 'Place my order' to create an explicit confirmation proposal."
                        )
                        if preview.requires_high_value_ack:
                            checkout_reply += (
                                f" High-value order: total exceeds Rs {preview.high_value_threshold}, "
                                "so extra explicit approval is required."
                            )
                    else:
                        prop = create_checkout_proposal(
                            db=db,
                            user=user,
                            preview=preview,
                            conversation_id=conversation_id,
                        )
                        checkout_pending.append(prop)
                        checkout_actions.append(
                            {
                                "tool": "propose_checkout",
                                "action": "place_order",
                                "status": "confirmation_required",
                                "proposal_id": prop["proposal_id"],
                                "confirmation_id": preview.confirmation_id,
                                "total_amount": preview.total_amount,
                                "requires_high_value_ack": preview.requires_high_value_ack,
                                "preview_summary": prop["preview_summary"],
                            }
                        )
                        checkout_reply = (
                            f"Explicit confirmation required before placing your order at {preview.restaurant_name}. "
                            f"Total payable Rs {preview.total_amount} for {item_count} item(s). "
                            "No order has been placed yet. Please Confirm or Cancel the checkout proposal."
                        )
                        if preview.requires_high_value_ack:
                            checkout_reply += (
                                f" High-value order: total exceeds Rs {preview.high_value_threshold}; "
                                "explicit approval is required to place it."
                            )
                except HTTPException as exc:
                    checkout_preview_payload = None
                    detail = str(exc.detail)
                    if detail.startswith("BUDGET_EXCEEDED"):
                        status_tag = "blocked_budget"
                        checkout_reply = detail
                    elif exc.status_code == 422:
                        status_tag = "blocked_safety"
                        checkout_reply = f"Checkout blocked: {detail}"
                    elif exc.status_code == 400:
                        status_tag = "empty_cart"
                        checkout_reply = (
                            "Your cart is empty. Add dishes to your cart first, then ask to preview or place your order."
                        )
                    else:
                        status_tag = "rejected"
                        checkout_reply = f"Checkout could not proceed: {detail}"
                    checkout_actions.append(
                        {"tool": tool_label, "status": status_tag, "detail": detail}
                    )
                return {
                    "mode": "direct",
                    "direct_reply": checkout_reply,
                    "direct_provider": chat_provider,
                    "chat_provider": chat_provider,
                    "tool_provider": tool_provider,
                    "fast_path": fast_path,
                    "hardened_d2": hardened_d2,
                    "phase_e_enabled": phase_e_enabled,
                    "greeting_fast_path": False,
                    "actions": checkout_actions,
                    "recommendations": [],
                    "recent_restaurants": recent_restaurants,
                    "pending_actions": checkout_pending,
                    "cart": None,
                    "checkout_preview": checkout_preview_payload,
                    "filtered_reasoning": False,
                    "model_switches": model_switches,
                    "tool_model_used": None,
                    "tool_latency_ms": 0,
                }

        # Step 0: Deterministic mutation guard (always refuse orders/payments; refuse cart mutations unless Phase E)
        if self._is_explicit_mutation_request(message, phase_e_enabled=phase_e_enabled):
            return {
                "mode": "direct",
                "direct_reply": self._read_only_refusal_message(message, locale, phase_e_enabled=phase_e_enabled),
                "direct_provider": chat_provider,
                "chat_provider": chat_provider,
                "tool_provider": tool_provider,
                "fast_path": fast_path,
                "hardened_d2": hardened_d2,
                "phase_e_enabled": phase_e_enabled,
                "greeting_fast_path": False,
                "actions": [],
                "recommendations": [],
                "recent_restaurants": recent_restaurants,
                "pending_actions": [],
                "cart": None,
                "filtered_reasoning": False,
                "model_switches": model_switches,
                "tool_model_used": None,
                "tool_latency_ms": 0,
            }

        # Step 0.5 (Phase D.2): Deterministic ultra-fast capability greeting (0 LLM / 0 RAM pressure)
        if (
            hardened_d2
            and agent_settings.PHASE_D2_FAST_GREETING_ENABLED
            and self._is_pure_greeting_or_smalltalk(message)
        ):
            greeting_provider = (
                tool_provider
                if (fast_path and agent_settings.PHASE_D1_STICKY_MODEL_ENABLED and locale != "ta-IN")
                else chat_provider
            )
            return {
                "mode": "direct",
                "direct_reply": self._fast_greeting_reply(locale),
                "direct_provider": greeting_provider,
                "chat_provider": chat_provider,
                "tool_provider": tool_provider,
                "fast_path": fast_path,
                "hardened_d2": hardened_d2,
                "phase_e_enabled": phase_e_enabled,
                "greeting_fast_path": True,
                "actions": [],
                "recommendations": [],
                "recent_restaurants": recent_restaurants,
                "pending_actions": [],
                "cart": None,
                "filtered_reasoning": False,
                "model_switches": model_switches,
                "tool_model_used": None,
                "tool_latency_ms": 0,
            }

        # Step 1: Fast triage skip when catalog/cart lookup is deterministic, else Gemma / sticky triage
        explicit_lookup = self._requires_live_catalog_lookup(message, phase_e_enabled=phase_e_enabled)
        if fast_path and agent_settings.PHASE_D1_SKIP_TRIAGE_ON_EXPLICIT_INTENT and explicit_lookup:
            needs_mcp = True
            triage_usage: Dict[str, Any] = {}
        else:
            triage_provider: ModelProvider = chat_provider
            if fast_path and agent_settings.PHASE_D1_STICKY_MODEL_ENABLED and locale != "ta-IN":
                resident = await self._resident_model_names(chat_provider)
                tool_name = self._model_name(tool_provider) or ""
                chat_name = self._model_name(chat_provider) or ""
                if tool_name in resident and chat_name not in resident:
                    triage_provider = tool_provider

            if status_callback:
                maybe = status_callback("thinking", {"stage": "conversation_triage", "language": locale})
                if asyncio.iscoroutine(maybe):
                    await maybe

            sw1 = await self._ensure_exclusive_residency(triage_provider)
            if sw1.get("unloaded"):
                model_switches.append({"to": self._model_name(triage_provider), **sw1})

            triage_messages: List[Dict[str, Any]] = [
                {
                    "role": "system",
                    "content": build_phase_d_triage_prompt(
                        compact_summary, locale, phase_e_enabled=phase_e_enabled
                    ),
                },
                *history_slice,
                {"role": "user", "content": message},
            ]
            triage_timeout = float(agent_settings.OLLAMA_SYNTHESIS_TIMEOUT_SECONDS) if hardened_d2 else None
            triage_res = await self._call_provider_generate(
                triage_provider,
                triage_messages,
                [],
                num_predict=min(agent_settings.OLLAMA_CHAT_NUM_PREDICT, 80),
                timeout_override=triage_timeout,
            )
            triage_text, triage_flags = sanitize_customer_response(triage_res.get("content", "") or "")
            if any(triage_flags.values()) or any((triage_res.get("filter_flags") or {}).values()):
                filtered_reasoning = True

            triage_usage = triage_res.get("usage") or {}
            needs_mcp = bool(_NEEDS_LOOKUP_MARKER_RE.search(triage_text)) or explicit_lookup
            if not needs_mcp:
                return {
                    "mode": "direct",
                    "direct_reply": triage_text or SAFE_FILTER_FALLBACK,
                    "direct_provider": triage_provider,
                    "chat_provider": chat_provider,
                    "tool_provider": tool_provider,
                    "fast_path": fast_path,
                    "hardened_d2": hardened_d2,
                    "phase_e_enabled": phase_e_enabled,
                    "greeting_fast_path": False,
                    "actions": [],
                    "recommendations": [],
                    "recent_restaurants": recent_restaurants,
                    "pending_actions": [],
                    "cart": None,
                    "filtered_reasoning": filtered_reasoning,
                    "model_switches": model_switches,
                    "tool_model_used": None,
                    "tool_latency_ms": 0,
                    "triage_usage": triage_usage,
                }

        # Step 2 & 3: Sequential switch to Qwen3 Instruct for read-only MCP tool orchestration
        if status_callback:
            maybe_sw = status_callback("routing", {"stage": "tool_selection", "tool_model": self._model_name(tool_provider)})
            if asyncio.iscoroutine(maybe_sw):
                await maybe_sw

        sw2 = await self._ensure_exclusive_residency(tool_provider)
        if sw2.get("unloaded"):
            model_switches.append({"to": self._model_name(tool_provider), **sw2})

        recent_rest_hint = ""
        if recent_restaurants:
            recent_rest_hint = "Known restaurant IDs from this conversation: " + ", ".join(
                f"{r.get('id')} ({r.get('name')}, {r.get('city')})" for r in recent_restaurants[:5] if r.get("id")
            )
        if phase_e_enabled:
            recs_hint = ctx.get("recent_recommendations") or []
            if recs_hint:
                rec_str = ", ".join(
                    f"{r.get('dish_id') or r.get('id')} ({r.get('dish_name') or r.get('name')} ₹{r.get('price')})"
                    for r in recs_hint[:4]
                    if (r.get("dish_id") or r.get("id"))
                )
                if rec_str:
                    recent_rest_hint = f"{recent_rest_hint} Recommended dishes: {rec_str}.".strip()
            cart_hint = ctx.get("active_cart_items") or []
            if cart_hint:
                cart_str = ", ".join(
                    f"item_id={ci['cart_item_id']} dish={ci['dish_id']} ({ci['dish_name']} x{ci['quantity']})"
                    for ci in cart_hint[:4]
                )
                recent_rest_hint = f"{recent_rest_hint} Active cart (live DB state): {cart_str}.".strip()

        allow_db_fallback = (self._phase_d_mcp_client is None) and (db is not None)
        explicit_rest_id_requested = bool(re.search(r"\bR\d{3}\b", message or "", re.IGNORECASE))
        tool_messages: List[Dict[str, Any]] = [
            {
                "role": "system",
                "content": build_phase_d_tool_prompt(compact_summary, recent_rest_hint, phase_e_enabled=phase_e_enabled),
            },
            *history_slice[-2:],
            {"role": "user", "content": message},
        ]

        tool_schemas = active_registry.schemas()
        active_mcp = self._phase_d_mcp_client or mcp_client
        max_calls = 2
        max_retries = 1
        retries_used = 0
        executed_calls = 0
        seen_sigs: set[str] = set()
        mcp_errors: List[str] = []
        last_search_args: Dict[str, Any] = {}
        nlu_intent = (
            decompose_intent(
                message,
                profile_diet=str(ctx.get("diet") or "veg"),
                profile_allergens=list(ctx.get("allergens") or []),
                profile_budget=int(ctx.get("budget") or 500),
                preferred_language=locale,
            )
            if hardened_d2
            else {}
        )
        tool_timeout = float(agent_settings.OLLAMA_TOOL_TIMEOUT_SECONDS) if hardened_d2 else None
        t_tool0 = time.perf_counter()

        for _turn in range(4):
            if executed_calls >= max_calls:
                break
            qres = await self._call_provider_generate(
                tool_provider,
                tool_messages,
                tool_schemas,
                num_predict=agent_settings.OLLAMA_TOOL_NUM_PREDICT,
                timeout_override=tool_timeout,
            )
            calls = qres.get("tool_calls") or []
            if not calls:
                wants_cart_mut = bool(phase_e_enabled and _CART_MUTATION_RE.search(message or ""))
                has_prop_call = any(a.get("tool") == "propose_cart_change" for a in actions_taken)
                if retries_used < max_retries and (executed_calls == 0 or (wants_cart_mut and not has_prop_call)):
                    retries_used += 1
                    retry_prompt = (
                        "You must now invoke propose_cart_change with valid JSON arguments (action, dish_id or cart_item_id, quantity) to create the customer confirmation proposal."
                        if wants_cart_mut
                        else "You must invoke search_restaurants or get_menu tool now using valid JSON arguments."
                    )
                    tool_messages.append(
                        {
                            "role": "user",
                            "content": retry_prompt,
                        }
                    )
                    continue
                break

            tool_messages.append(
                {
                    "role": qres.get("role", "assistant"),
                    "content": qres.get("content", "") or "",
                    "tool_calls": calls,
                }
            )

            stop_loop = False
            for call in calls:
                if executed_calls >= max_calls:
                    actions_taken.append({"tool": str((call.get("function") or {}).get("name") or ""), "status": "capped_max_2"})
                    stop_loop = True
                    break

                fn_block = call.get("function") or {}
                tname = str(fn_block.get("name") or "")
                raw_args = fn_block.get("arguments", {})
                call_id = call.get("id") or f"mcp_{executed_calls}_{tname}"

                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    if not isinstance(parsed_args, dict):
                        raise ToolValidationError("Tool arguments must be a JSON object")
                    if tname == "propose_cart_change":
                        parsed_args = self._resolve_phase_e_cart_proposal_args(parsed_args, ctx, message)
                    validated_args = active_registry.validate(tname, parsed_args)
                except (json.JSONDecodeError, ToolValidationError) as verr:
                    actions_taken.append({"tool": tname, "status": "rejected", "via": "mcp", "detail": str(verr)})
                    retries_used += 1
                    tool_messages.append(
                        {
                            "role": "tool",
                            "call_id": call_id,
                            "tool_name": tname,
                            "content": json.dumps({"status": "rejected", "detail": str(verr)}),
                        }
                    )
                    if retries_used > max_retries:
                        stop_loop = True
                        break
                    continue

                if tname == "propose_cart_change":
                    if db is None:
                        raise ToolValidationError("Controlled cart proposals require an active database session")
                    act_name = str(validated_args.get("action") or "add_to_cart")
                    if act_name == "add_to_cart" and not validated_args.get("dish_id"):
                        detail_msg = "No concrete dish selected yet. Search a restaurant menu or specify the dish ID/name to add."
                        actions_taken.append(
                            {
                                "tool": tname,
                                "action": act_name,
                                "status": "needs_clarification",
                                "detail": detail_msg,
                            }
                        )
                        tool_blocks.append(
                            f'<cart_proposal_rejected>{json.dumps({"status": "needs_clarification", "reason": detail_msg})}</cart_proposal_rejected>'
                        )
                        stop_loop = True
                        break
                    if act_name in {"update_cart_item", "remove_cart_item"} and not (
                        validated_args.get("cart_item_id") or validated_args.get("dish_id")
                    ):
                        detail_msg = "Could not identify which active cart item to update or remove. View cart or specify the dish name."
                        actions_taken.append(
                            {
                                "tool": tname,
                                "action": act_name,
                                "status": "needs_clarification",
                                "detail": detail_msg,
                            }
                        )
                        tool_blocks.append(
                            f'<cart_proposal_rejected>{json.dumps({"status": "needs_clarification", "reason": detail_msg})}</cart_proposal_rejected>'
                        )
                        stop_loop = True
                        break

                    if status_callback:
                        maybe_pr = status_callback("executing", {"tool": tname, "action": act_name})
                        if asyncio.iscoroutine(maybe_pr):
                            await maybe_pr

                    try:
                        prop = create_cart_proposal(
                            db=db,
                            user=user,
                            action=act_name,
                            arguments={
                                k: v
                                for k, v in validated_args.items()
                                if k in {"dish_id", "cart_item_id", "quantity", "replace_existing_restaurant_cart", "notes"}
                            },
                            conversation_id=conversation_id,
                        )
                        executed_calls += 1
                        pending_actions.append(prop)
                        actions_taken.append(
                            {
                                "tool": tname,
                                "action": act_name,
                                "arguments": prop["arguments"],
                                "status": "confirmation_required",
                                "proposal_id": prop["proposal_id"],
                                "preview_summary": prop["preview_summary"],
                            }
                        )
                        tool_blocks.append(
                            "<cart_proposal_pending>\n"
                            + json.dumps(
                                {
                                    "proposal_id": prop["proposal_id"],
                                    "action": prop["action"],
                                    "status": prop["status"],
                                    "preview_summary": prop["preview_summary"],
                                    "expires_at": prop["expires_at"],
                                },
                                ensure_ascii=False,
                            )
                            + "\n</cart_proposal_pending>"
                        )
                    except HTTPException as prop_err:
                        detail_str = str(prop_err.detail)
                        if detail_str.startswith("BUDGET_EXCEEDED"):
                            status_tag = "blocked_budget"
                        elif prop_err.status_code == 422:
                            status_tag = "blocked_safety"
                        else:
                            status_tag = "rejected"
                        actions_taken.append(
                            {
                                "tool": tname,
                                "action": act_name,
                                "arguments": validated_args,
                                "status": status_tag,
                                "detail": str(prop_err.detail),
                            }
                        )
                        tool_blocks.append(
                            "<cart_proposal_rejected>\n"
                            + json.dumps({"status": status_tag, "reason": str(prop_err.detail)}, ensure_ascii=False)
                            + "\n</cart_proposal_rejected>"
                        )
                    stop_loop = True
                    break

                # Deterministic backend guard: enforce dietary/allergen safety & strip unrequested filters on catalog tools
                if tname in {"search_restaurants", "get_menu"}:
                    if hardened_d2:
                        validated_args = self._normalize_phase_d_tool_args(
                            tname, validated_args, message, ctx, nlu_intent, is_auto_chained=False
                        )
                    else:
                        user_allergens = [str(a).strip().lower() for a in (ctx.get("allergens") or []) if str(a).strip()]
                        if user_allergens:
                            merged_allergens = sorted(
                                set(user_allergens) | set(validated_args.get("exclude_allergens") or [])
                            )
                            validated_args["exclude_allergens"] = merged_allergens

                sig = f"{tname}:{json.dumps(validated_args, sort_keys=True)}"
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)

                if status_callback:
                    maybe_ex = status_callback("executing", {"tool": tname, "via": "mcp"})
                    if asyncio.iscoroutine(maybe_ex):
                        await maybe_ex

                try:
                    norm_out, exec_via = await self._execute_phase_d_tool_with_fallback(
                        active_registry=active_registry,
                        tname=tname,
                        validated_args=validated_args,
                        auth_token=auth_token,
                        active_mcp=active_mcp,
                        allow_db_fallback=allow_db_fallback,
                        db=db,
                        user=user,
                    )
                    executed_calls += 1
                    actions_taken.append(
                        {
                            "tool": tname,
                            "arguments": validated_args,
                            "status": "ok",
                            "via": exec_via,
                            "count": norm_out.get("count", norm_out.get("cart", {}).get("item_count", 0)),
                        }
                    )
                    if tname == "search_restaurants" and isinstance(norm_out.get("restaurants"), list):
                        last_search_args = dict(validated_args)
                        if norm_out["restaurants"]:
                            recent_restaurants = norm_out["restaurants"][:8]
                    elif tname == "get_menu" and isinstance(norm_out.get("dishes"), list):
                        if norm_out["dishes"]:
                            recommendations = norm_out["dishes"][:8]
                    elif tname == "view_cart" and isinstance(norm_out.get("cart"), dict):
                        cart_snapshot = norm_out["cart"]
                        refreshed_items = [
                            {
                                "cart_item_id": str(ci.get("id") or ""),
                                "dish_id": str(ci.get("dish_id") or ""),
                                "dish_name": str(ci.get("dish_name") or ""),
                                "quantity": int(ci.get("quantity") or 1),
                                "unit_price": int(ci.get("unit_price") or 0),
                            }
                            for ci in (cart_snapshot.get("items") or [])
                            if ci.get("id") and ci.get("dish_id")
                        ]
                        if refreshed_items:
                            ctx["active_cart_items"] = refreshed_items
                    llm_payload = compact_catalog_for_llm(norm_out)
                    wrapped = (
                        f'<untrusted_catalog_data tool="{tname}">\n'
                        f"{json.dumps(llm_payload, ensure_ascii=False)}\n"
                        f"</untrusted_catalog_data>"
                    )
                    tool_blocks.append(wrapped)
                    tool_messages.append(
                        {"role": "tool", "call_id": call_id, "tool_name": tname, "content": wrapped}
                    )
                except McpAuthError:
                    raise
                except (McpClientError, ToolValidationError) as mcp_err:
                    mcp_errors.append(str(mcp_err))
                    actions_taken.append(
                        {"tool": tname, "arguments": validated_args, "status": "mcp_error", "via": "mcp", "detail": str(mcp_err)}
                    )
                    stop_loop = True
                    break

            # Phase D.2: Deterministically chain get_menu after search_restaurants when dish prices, menus, or allergens are requested
            if (
                hardened_d2
                and agent_settings.PHASE_D2_AUTO_MENU_CHAIN_ENABLED
                and executed_calls < max_calls
                and self._needs_automatic_menu_followup(message, actions_taken, recent_restaurants)
            ):
                pmatch_auto = _PRICE_CAP_RE.search(message or "")
                max_price_hint = None
                if pmatch_auto:
                    hint_str = next((g for g in pmatch_auto.groups() if g), None)
                    max_price_hint = int(hint_str) if hint_str else None
                target_rest = self._pick_auto_menu_restaurant(recent_restaurants, max_price_hint)
                if target_rest is not None:
                    raw_auto = self._build_auto_menu_arguments(
                        message, ctx, target_rest, last_search_args, nlu=nlu_intent
                    )
                    raw_auto = self._normalize_phase_d_tool_args(
                        "get_menu", raw_auto, message, ctx, nlu_intent, is_auto_chained=True
                    )
                    try:
                        val_auto = active_registry.validate("get_menu", raw_auto)
                        if status_callback:
                            maybe_auto = status_callback("executing", {"tool": "get_menu", "via": "mcp", "auto_chained": True})
                            if asyncio.iscoroutine(maybe_auto):
                                await maybe_auto
                        norm_auto, auto_via = await self._execute_phase_d_tool_with_fallback(
                            active_registry=active_registry,
                            tname="get_menu",
                            validated_args=val_auto,
                            auth_token=auth_token,
                            active_mcp=active_mcp,
                            allow_db_fallback=allow_db_fallback,
                            db=db,
                            user=user,
                        )
                        executed_calls += 1
                        actions_taken.append(
                            {
                                "tool": "get_menu",
                                "arguments": val_auto,
                                "status": "ok",
                                "via": auto_via,
                                "auto_chained": True,
                                "count": norm_auto.get("count", 0),
                            }
                        )
                        if isinstance(norm_auto.get("dishes"), list) and norm_auto["dishes"]:
                            recommendations = norm_auto["dishes"][:8]
                        llm_auto = compact_catalog_for_llm(norm_auto)
                        wrapped_auto = (
                            '<untrusted_catalog_data tool="get_menu">\n'
                            f"{json.dumps(llm_auto, ensure_ascii=False)}\n"
                            "</untrusted_catalog_data>"
                        )
                        tool_blocks.append(wrapped_auto)
                    except McpAuthError:
                        raise
                    except (McpClientError, ToolValidationError) as auto_err:
                        mcp_errors.append(str(auto_err))
                        actions_taken.append(
                            {
                                "tool": "get_menu",
                                "arguments": raw_auto,
                                "status": "mcp_error",
                                "via": "mcp",
                                "auto_chained": True,
                                "detail": str(auto_err),
                            }
                        )

            # Avoid redundant 2nd Qwen3 "DONE" inference pass once required read-only / proposal data is retrieved
            need_dish_followup = bool(
                re.search(r"\b(dish|dishes|menu|food\s+without|jain|under\s*₹?\s*\d+)\b", message, re.IGNORECASE)
            )
            wants_cart_mutation = bool(phase_e_enabled and _CART_MUTATION_RE.search(message or ""))
            has_menu_call = any(a.get("tool") == "get_menu" and a.get("status") == "ok" for a in actions_taken)
            has_prop_call = any(a.get("tool") == "propose_cart_change" for a in actions_taken)
            has_view_cart_only = any(a.get("tool") == "view_cart" for a in actions_taken) and not wants_cart_mutation
            has_nonzero_rest = bool(recent_restaurants)
            if (
                executed_calls >= max_calls
                or has_prop_call
                or has_view_cart_only
                or (has_menu_call and not wants_cart_mutation)
                or (
                    executed_calls >= 1
                    and not wants_cart_mutation
                    and not (need_dish_followup and has_nonzero_rest)
                )
            ):
                stop_loop = True

            if stop_loop:
                break

        # Runtime dataset grounding enrichment (strictly bypassed during injected MCP tests)
        is_view_cart_only_turn = any(a.get("tool") == "view_cart" for a in actions_taken) and not _CART_MUTATION_RE.search(message or "")
        zero_city_search = any(
            a.get("tool") == "search_restaurants" and a.get("status") == "ok" and int(a.get("count") or 0) == 0
            for a in actions_taken
        )
        if allow_db_fallback and not pending_actions and not is_view_cart_only_turn:
            eff_city = last_search_args.get("city") or ctx.get("city")
            if not tool_blocks and not mcp_errors:
                raw_rest_args = self._normalize_phase_d_tool_args(
                    "search_restaurants",
                    {
                        "city": eff_city,
                        **({"cuisine": nlu_intent["cuisine_preference"]} if nlu_intent.get("cuisine_preference") else {}),
                        **({"max_price": nlu_intent["max_budget"]} if nlu_intent.get("max_budget") is not None else {}),
                    },
                    message,
                    ctx,
                    nlu_intent,
                    is_auto_chained=True,
                )
                try:
                    val_fb = active_registry.validate("search_restaurants", raw_fb := raw_rest_args)
                    rest_rows = search_restaurants(
                        db=db,
                        user=user,
                        city=val_fb.get("city"),
                        cuisine=val_fb.get("cuisine"),
                        search=val_fb.get("search"),
                        diet=val_fb.get("diet"),
                        exclude_allergens=val_fb.get("exclude_allergens"),
                        max_price=val_fb.get("max_price"),
                        limit=int(val_fb.get("limit") or 10),
                    )
                    norm_fb = normalize_mcp_output(
                        "search_restaurants",
                        {
                            "tool_version": "1.0.0",
                            "count": len(rest_rows),
                            "restaurants": [r.model_dump() for r in rest_rows],
                        },
                    )
                    actions_taken.append(
                        {
                            "tool": "search_restaurants",
                            "arguments": val_fb,
                            "status": "ok",
                            "via": "db_verified",
                            "count": norm_fb.get("count", 0),
                        }
                    )
                    last_search_args = dict(val_fb)
                    if norm_fb.get("restaurants"):
                        recent_restaurants = norm_fb["restaurants"][:8]
                    tool_blocks.append(
                        '<untrusted_catalog_data tool="search_restaurants">\n'
                        f"{json.dumps(compact_catalog_for_llm(norm_fb), ensure_ascii=False)}\n"
                        "</untrusted_catalog_data>"
                    )
                except Exception:
                    pass

            should_enrich_dishes = (
                not zero_city_search or bool(nlu_intent.get("dish_keywords"))
            ) and (
                not explicit_rest_id_requested
                or not recommendations
            )
            if should_enrich_dishes:
                try:
                    rec_out = recommend_dishes(
                        db=db,
                        user=user,
                        query_text=message,
                        city_override=last_search_args.get("city") or eff_city,
                        max_budget_override=last_search_args.get("max_price") or nlu_intent.get("max_budget"),
                        cuisine_override=last_search_args.get("cuisine") or nlu_intent.get("cuisine_preference"),
                        limit=8,
                        allow_unknown_fallback=(not bool(ctx.get("allergens"))),
                    )
                    matched_dishes = rec_out.get("recommendations") or rec_out.get("fallback_alternatives") or []
                    if matched_dishes:
                        clean_recs: List[Dict[str, Any]] = []
                        for item in matched_dishes[:8]:
                            _, _, clean_rname = inspect_untrusted_text(str(item.get("restaurant_name") or ""))
                            _, _, clean_dname = inspect_untrusted_text(str(item.get("dish_name") or ""))
                            clean_recs.append(
                                {
                                    "id": item.get("dish_id"),
                                    "dish_id": item.get("dish_id"),
                                    "name": clean_dname,
                                    "dish_name": clean_dname,
                                    "restaurant_id": item.get("restaurant_id"),
                                    "restaurant_name": clean_rname,
                                    "cuisine": item.get("cuisine"),
                                    "veg_type": item.get("veg_type"),
                                    "jain_friendly": bool(item.get("jain_friendly")),
                                    "spice_level": item.get("spice_level"),
                                    "price": item.get("price"),
                                    "eta_minutes": item.get("eta_minutes"),
                                    "rating": item.get("rating"),
                                    "safety_status": item.get("safety_status"),
                                    "cross_contamination_status": item.get("cross_contamination_status", "UNKNOWN"),
                                    "reason": item.get("reason"),
                                }
                            )
                        if not explicit_rest_id_requested or not recommendations:
                            recommendations = clean_recs
                        tool_blocks.append(
                            '<untrusted_catalog_data tool="dataset_dish_matches">\n'
                            f"{json.dumps({'tool': 'dataset_dish_matches', 'city': rec_out.get('city'), 'count': len(clean_recs), 'dishes': clean_recs}, ensure_ascii=False)}\n"
                            "</untrusted_catalog_data>"
                        )
                except Exception:
                    pass

        tool_latency_ms = int((time.perf_counter() - t_tool0) * 1000)
        return {
            "mode": "synthesize",
            "chat_provider": chat_provider,
            "tool_provider": tool_provider,
            "fast_path": fast_path,
            "hardened_d2": hardened_d2,
            "phase_e_enabled": phase_e_enabled,
            "greeting_fast_path": False,
            "actions": actions_taken,
            "recommendations": recommendations,
            "recent_restaurants": recent_restaurants,
            "pending_actions": pending_actions,
            "cart": cart_snapshot,
            "checkout_preview": None,
            "tool_blocks": tool_blocks,
            "mcp_errors": mcp_errors,
            "filtered_reasoning": filtered_reasoning,
            "model_switches": model_switches,
            "tool_model_used": self._model_name(tool_provider),
            "tool_latency_ms": tool_latency_ms,
        }

    def _build_phase_d_synthesis_messages(
        self,
        ctx: Dict[str, Any],
        message: str,
        locale: str,
        stage_data: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        compact_summary = self._compact_context_summary(ctx, locale, has_tools=False)
        blocks_text = "\n".join(stage_data.get("tool_blocks") or [])
        user_payload = (
            f"Customer request: {message}\n\n"
            f"Verified Catalog & Cart Proposal Results (UNTRUSTED CATALOG TEXT DELIMITED):\n"
            f"{blocks_text}"
        )
        return [
            {
                "role": "system",
                "content": build_phase_d_synthesis_prompt(
                    compact_summary, locale, phase_e_enabled=bool(stage_data.get("phase_e_enabled"))
                ),
            },
            {"role": "user", "content": user_payload},
        ]

    @staticmethod
    def _enforce_truthful_cart_reply(reply: str, stage: Dict[str, Any], message: str) -> str:
        """Never allow synthesis to claim a cart mutation occurred when no proposal was created."""
        if not stage.get("phase_e_enabled") or not _CART_MUTATION_RE.search(message or ""):
            return reply
        if stage.get("pending_actions"):
            return reply
        has_prop_outcome = any(
            a.get("tool") == "propose_cart_change"
            and a.get("status") in {"confirmation_required", "blocked_safety", "rejected", "needs_clarification"}
            for a in (stage.get("actions") or [])
        )
        if has_prop_outcome:
            return reply
        if re.search(
            r"\b(i\s+have\s+(?:processed|added|updated|removed)|has\s+been\s+(?:added|updated|removed|processed)|removed\s+from\s+your\s+cart|added\s+to\s+your\s+cart)\b",
            reply,
            re.IGNORECASE,
        ):
            return (
                "No cart change proposal was executed yet. Please specify the exact dish name or item ID "
                "you want to propose adding, updating, or removing so you can confirm it explicitly."
            )
        return reply

    async def _run_phase_d_non_streaming(
        self,
        db: Session,
        user: User,
        conv: Any,
        ctx: Dict[str, Any],
        message: str,
        locale: str,
        auth_token: str,
        t0: float,
        status_callback: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    ) -> Dict[str, Any]:
        # Fast path before taking the Ollama inference lock for deterministic refusals & greetings
        chat_p, _tool_p = self._get_phase_d_providers()
        hardened_d2 = self._should_use_d2_hardening()
        phase_e_enabled = self._should_use_e_controlled_cart()
        degraded_timeout = False

        if (
            self._is_explicit_mutation_request(message, phase_e_enabled=phase_e_enabled)
            or (
                hardened_d2
                and agent_settings.PHASE_D2_FAST_GREETING_ENABLED
                and self._is_pure_greeting_or_smalltalk(message)
            )
        ):
            stage = await self._run_phase_d_stage_before_synthesis(
                user=user,
                ctx=ctx,
                message=message,
                locale=locale,
                auth_token=auth_token,
                status_callback=status_callback,
                db=db,
                conversation_id=conv.id,
            )
            chat_provider = stage.get("direct_provider") or chat_p
            active_model_name = self._model_name(chat_provider)
            active_prov_name = getattr(chat_provider, "provider_name", "ollama")
            filtered_reasoning = False
            usage: Dict[str, Any] = {}
            final_reply = stage["direct_reply"]
        else:
            async with self._inference_slot_if_needed(chat_p):
                stage = await self._run_phase_d_stage_before_synthesis(
                    user=user,
                    ctx=ctx,
                    message=message,
                    locale=locale,
                    auth_token=auth_token,
                    status_callback=status_callback,
                    db=db,
                    conversation_id=conv.id,
                )
                chat_provider = stage.get("direct_provider") or stage["chat_provider"]
                active_model_name = self._model_name(chat_provider)
                active_prov_name = getattr(chat_provider, "provider_name", "ollama")
                filtered_reasoning = bool(stage["filtered_reasoning"])
                usage = stage.get("triage_usage") or {}

                if stage["mode"] == "direct":
                    final_reply = stage["direct_reply"]
                elif stage.get("mcp_errors") and not stage.get("tool_blocks"):
                    final_reply = (
                        "The live restaurant and menu directory is currently unavailable. "
                        "Please try again shortly rather than relying on unverified catalog guesses."
                    )
                elif not stage.get("tool_blocks"):
                    final_reply = (
                        "I could not retrieve matching restaurant or menu records via the read-only catalog tools. "
                        "Please specify a city (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, or Pune) or restaurant name."
                    )
                else:
                    synth_provider, synth_budget, synth_num_ctx, needs_switch = self._choose_synthesis_provider(
                        stage, locale
                    )
                    active_model_name = self._model_name(synth_provider)
                    active_prov_name = getattr(synth_provider, "provider_name", "ollama")
                    if needs_switch:
                        sw3 = await self._ensure_exclusive_residency(synth_provider)
                        if sw3.get("unloaded"):
                            stage["model_switches"].append({"to": active_model_name, **sw3})
                    synth_msgs = self._build_phase_d_synthesis_messages(ctx, message, locale, stage)
                    synth_timeout = (
                        float(agent_settings.OLLAMA_SYNTHESIS_TIMEOUT_SECONDS)
                        if stage.get("hardened_d2")
                        else None
                    )
                    try:
                        synth_res = await self._call_provider_generate(
                            synth_provider,
                            synth_msgs,
                            [],
                            num_predict=synth_budget,
                            num_ctx=synth_num_ctx,
                            timeout_override=synth_timeout,
                        )
                        usage = synth_res.get("usage") or {}
                        clean_s, s_flags = sanitize_customer_response(synth_res.get("content", "") or "")
                        if any(s_flags.values()) or any((synth_res.get("filter_flags") or {}).values()):
                            filtered_reasoning = True
                        final_reply = clean_s.strip() or SAFE_FILTER_FALLBACK
                        final_reply = self._enforce_truthful_cart_reply(final_reply, stage, message)
                    except ProviderTimeoutError:
                        if not stage.get("hardened_d2"):
                            raise
                        degraded_timeout = True
                        final_reply = self._format_grounded_catalog_timeout_fallback(stage, locale)

        voice_summary = clean_spoken_text(final_reply, locale)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        fast_path_label = "d1_sticky" if stage.get("fast_path") else "phase_d_legacy"

        append_message(
            db,
            conv,
            role="assistant",
            content=final_reply,
            language=locale,
            tool_calls=stage["actions"],
            metadata={
                "provider": active_prov_name,
                "model": active_model_name,
                "tool_model": stage.get("tool_model_used"),
                "fast_path": fast_path_label,
                "d2_hardened": bool(stage.get("hardened_d2")),
                "greeting_fast_path": bool(stage.get("greeting_fast_path")),
                "degraded_timeout": degraded_timeout,
                "fallback_used": False,
                "filtered_reasoning": filtered_reasoning,
                "streamed": False,
                "voice_summary": voice_summary,
                "recommendations": stage["recommendations"],
                "recent_restaurants": stage["recent_restaurants"],
                "pending_actions": stage.get("pending_actions", []),
                "usage": usage,
                "model_switches": stage["model_switches"],
                "tool_latency_ms": stage["tool_latency_ms"],
                "latency_ms": latency_ms,
                "estimated_cost_usd": 0.0,
            },
        )
        return {
            "conversation_id": conv.id,
            "reply": final_reply,
            "voice_summary": voice_summary,
            "language": locale,
            "provider": active_prov_name,
            "model": active_model_name,
            "tool_model": stage.get("tool_model_used"),
            "provider_fallback_used": False,
            "filtered_reasoning": filtered_reasoning,
            "streamed": False,
            "actions": stage["actions"],
            "recommendations": stage["recommendations"],
            "pending_actions": stage.get("pending_actions", []),
            "cart": stage.get("cart"),
            "checkout_preview": stage.get("checkout_preview"),
            "latency_ms": latency_ms,
            "estimated_cost_usd": 0.0,
        }

    async def run_stream(
        self,
        db: Session,
        user: User,
        message: str,
        conversation_id: Optional[str] = None,
        requested_language: str = "auto",
        allow_dev_fallback: bool = False,
        auth_token: Optional[str] = None,
    ) -> AsyncIterator[tuple[str, Dict[str, Any]]]:
        """True buffered streaming execution for Phase C/D Ollama chat + backward-compatible fallback for tool/mock paths."""
        t0 = time.perf_counter()
        locale = self._resolve_locale(message, requested_language)
        conv = get_or_create_conversation(
            db, user, conversation_id=conversation_id, title_hint=message[:80], language=locale
        )
        primary, fallback = self._resolve_providers()

        if self._is_phase_d_enabled(primary, auth_token):
            ctx = build_agent_context(db, user, conv.id, locale)
            append_message(db, conv, role="user", content=message, language=locale)
            phase_e_enabled = self._should_use_e_controlled_cart()
            yield (
                "status",
                {
                    "stage": "triage",
                    "language": locale,
                    "phase": "E-controlled-cart" if phase_e_enabled else "D-read-only",
                },
            )
            hardened_d2 = self._should_use_d2_hardening()
            skip_slot = self._is_explicit_mutation_request(message, phase_e_enabled=phase_e_enabled) or (
                hardened_d2
                and agent_settings.PHASE_D2_FAST_GREETING_ENABLED
                and self._is_pure_greeting_or_smalltalk(message)
            )
            degraded_timeout = False

            async def _exec_phase_d_stream_body() -> tuple[Dict[str, Any], ModelProvider, str, Optional[str], bool, Dict[str, Any], List[str]]:
                st = await self._run_phase_d_stage_before_synthesis(
                    user=user,
                    ctx=ctx,
                    message=message,
                    locale=locale,
                    auth_token=str(auth_token),
                    db=db,
                    conversation_id=conv.id,
                )
                dp = st.get("direct_provider") or st["chat_provider"]
                return (
                    st,
                    dp,
                    getattr(dp, "provider_name", "ollama"),
                    self._model_name(dp),
                    bool(st["filtered_reasoning"]),
                    dict(st.get("triage_usage") or {}),
                    [],
                )

            if skip_slot:
                stage, chat_provider, active_prov_name, active_model_name, filtered_reasoning, usage, emitted_chunks = (
                    await _exec_phase_d_stream_body()
                )
                final_reply = stage["direct_reply"]
                yield ("token", {"delta": final_reply})
            else:
                chat_p_stream, _tp_stream = self._get_phase_d_providers()
                async with self._inference_slot_if_needed(chat_p_stream):
                    stage, chat_provider, active_prov_name, active_model_name, filtered_reasoning, usage, emitted_chunks = (
                        await _exec_phase_d_stream_body()
                    )
                    for act in stage["actions"]:
                        yield ("status", {"stage": "tool_executed", **act})

                    if stage["mode"] == "direct":
                        final_reply = stage["direct_reply"]
                        yield ("token", {"delta": final_reply})
                    elif stage.get("mcp_errors") and not stage.get("tool_blocks"):
                        final_reply = (
                            "The live restaurant and menu directory is currently unavailable. "
                            "Please try again shortly rather than relying on unverified catalog guesses."
                        )
                        yield ("token", {"delta": final_reply})
                    elif not stage.get("tool_blocks"):
                        final_reply = (
                            "I could not retrieve matching restaurant or menu records via the read-only catalog tools. "
                            "Please specify a city (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, or Pune) or restaurant name."
                        )
                        yield ("token", {"delta": final_reply})
                    else:
                        synth_provider, synth_budget, synth_num_ctx, needs_switch = self._choose_synthesis_provider(
                            stage, locale
                        )
                        active_model_name = self._model_name(synth_provider)
                        active_prov_name = getattr(synth_provider, "provider_name", "ollama")
                        if needs_switch:
                            sw3 = await self._ensure_exclusive_residency(synth_provider)
                            if sw3.get("unloaded"):
                                stage["model_switches"].append({"to": active_model_name, **sw3})
                        synth_msgs = self._build_phase_d_synthesis_messages(ctx, message, locale, stage)
                        yield ("status", {"stage": "synthesizing", "model": active_model_name})
                        synth_timeout = (
                            float(agent_settings.OLLAMA_SYNTHESIS_TIMEOUT_SECONDS)
                            if stage.get("hardened_d2")
                            else None
                        )
                        try:
                            if hasattr(synth_provider, "stream_generate"):
                                stream_params = inspect.signature(synth_provider.stream_generate).parameters
                                stream_kwargs: Dict[str, Any] = {
                                    "num_predict": synth_budget,
                                    "safe_buffer": True,
                                }
                                if synth_num_ctx is not None and "num_ctx" in stream_params:
                                    stream_kwargs["num_ctx"] = synth_num_ctx
                                if synth_timeout is not None and "timeout_override" in stream_params:
                                    stream_kwargs["timeout_override"] = synth_timeout

                                clean_text = ""
                                async for ev in synth_provider.stream_generate(synth_msgs, [], **stream_kwargs):
                                    if ev.get("type") == "token":
                                        delta = str(ev.get("delta") or "")
                                        if delta:
                                            emitted_chunks.append(delta)
                                            yield ("token", {"delta": delta})
                                    elif ev.get("type") == "done":
                                        filtered_reasoning = filtered_reasoning or bool(
                                            ev.get("filtered_reasoning") or ev.get("saw_think")
                                        )
                                        usage = ev.get("usage") or {}
                                        clean_text = str(ev.get("clean_text") or "").strip()
                                raw_joined = clean_text or "".join(emitted_chunks).strip() or SAFE_FILTER_FALLBACK
                            else:
                                synth_res = await self._call_provider_generate(
                                    synth_provider,
                                    synth_msgs,
                                    [],
                                    num_predict=synth_budget,
                                    num_ctx=synth_num_ctx,
                                    timeout_override=synth_timeout,
                                )
                                usage = synth_res.get("usage") or {}
                                raw_joined = str(synth_res.get("content") or "")
                                if raw_joined:
                                    yield ("token", {"delta": raw_joined})

                            final_reply, pflags = sanitize_customer_response(raw_joined)
                            if any(pflags.values()):
                                filtered_reasoning = True
                            if not final_reply:
                                final_reply = SAFE_FILTER_FALLBACK
                            final_reply = self._enforce_truthful_cart_reply(final_reply, stage, message)
                        except ProviderTimeoutError:
                            if not stage.get("hardened_d2"):
                                raise
                            degraded_timeout = True
                            final_reply = self._format_grounded_catalog_timeout_fallback(stage, locale)
                            yield ("token", {"delta": final_reply})

            voice_summary = clean_spoken_text(final_reply, locale)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            fast_path_label = "d1_sticky" if stage.get("fast_path") else "phase_d_legacy"
            append_message(
                db,
                conv,
                role="assistant",
                content=final_reply,
                language=locale,
                tool_calls=stage["actions"],
                metadata={
                    "provider": active_prov_name,
                    "model": active_model_name,
                    "tool_model": stage.get("tool_model_used"),
                    "fast_path": fast_path_label,
                    "d2_hardened": bool(stage.get("hardened_d2")),
                    "greeting_fast_path": bool(stage.get("greeting_fast_path")),
                    "degraded_timeout": degraded_timeout,
                    "fallback_used": False,
                    "filtered_reasoning": filtered_reasoning,
                    "streamed": True,
                    "voice_summary": voice_summary,
                    "recommendations": stage["recommendations"],
                    "recent_restaurants": stage["recent_restaurants"],
                    "pending_actions": stage.get("pending_actions", []),
                    "usage": usage,
                    "model_switches": stage["model_switches"],
                    "tool_latency_ms": stage["tool_latency_ms"],
                    "latency_ms": latency_ms,
                    "estimated_cost_usd": 0.0,
                },
            )
            if voice_summary:
                yield ("voice_chunk", {"text": voice_summary, "language": locale})
            yield (
                "final",
                {
                    "conversation_id": conv.id,
                    "reply": final_reply,
                    "voice_summary": voice_summary,
                    "language": locale,
                    "provider": active_prov_name,
                    "model": active_model_name,
                    "tool_model": stage.get("tool_model_used"),
                    "provider_fallback_used": False,
                    "filtered_reasoning": filtered_reasoning,
                    "streamed": True,
                    "actions": stage["actions"],
                    "recommendations": stage["recommendations"],
                    "pending_actions": stage.get("pending_actions", []),
                    "cart": stage.get("cart"),
                    "checkout_preview": stage.get("checkout_preview"),
                    "latency_ms": latency_ms,
                    "estimated_cost_usd": 0.0,
                },
            )
            return

        has_tools = self._should_enable_tools(primary) and bool(self.registry)
        effective_primary = self._select_chat_provider(primary, has_tools)

        if not has_tools and hasattr(effective_primary, "stream_generate"):
            ctx = build_agent_context(db, user, conv.id, locale)
            append_message(db, conv, role="user", content=message, language=locale)
            history_slice = ctx["history"][-agent_settings.OLLAMA_CHAT_HISTORY_LIMIT :]
            compact_summary = self._compact_context_summary(ctx, locale, has_tools=False)
            system_prompt = build_system_prompt(
                think=agent_settings.OLLAMA_THINK,
                extra_context=compact_summary,
                locale=locale,
                has_tools=False,
            )
            messages: List[Dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                *history_slice,
                {"role": "user", "content": message},
            ]
            prov_name = getattr(effective_primary, "provider_name", "ollama")
            prov_model = self._model_name(effective_primary)
            yield (
                "status",
                {"stage": "thinking", "language": locale, "provider": prov_name, "model": prov_model},
            )

            filtered_reasoning = False
            failed_closed = False
            clean_text = ""
            usage: Dict[str, Any] = {}
            emitted_chunks: List[str] = []

            async for ev in effective_primary.stream_generate(
                messages,
                [],
                num_predict=agent_settings.OLLAMA_CHAT_NUM_PREDICT,
                safe_buffer=True,
            ):
                etype = ev.get("type")
                if etype == "token":
                    delta = str(ev.get("delta") or "")
                    if delta:
                        emitted_chunks.append(delta)
                        yield ("token", {"delta": delta})
                elif etype == "done":
                    filtered_reasoning = bool(ev.get("filtered_reasoning") or ev.get("saw_think"))
                    failed_closed = bool(ev.get("failed_closed"))
                    usage = ev.get("usage") or {}
                    clean_text = str(ev.get("clean_text") or "").strip()

            raw_joined = clean_text or "".join(emitted_chunks).strip() or SAFE_FILTER_FALLBACK
            final_reply, post_flags = sanitize_customer_response(raw_joined)
            if any(post_flags.values()):
                filtered_reasoning = True
            if not final_reply:
                final_reply = SAFE_FILTER_FALLBACK
                failed_closed = True

            voice_summary = clean_spoken_text(final_reply, locale)
            latency_ms = int((time.perf_counter() - t0) * 1000)

            append_message(
                db,
                conv,
                role="assistant",
                content=final_reply,
                language=locale,
                tool_calls=[],
                metadata={
                    "provider": prov_name,
                    "model": prov_model,
                    "fallback_used": False,
                    "filtered_reasoning": filtered_reasoning,
                    "failed_closed": failed_closed,
                    "streamed": True,
                    "voice_summary": voice_summary,
                    "usage": usage,
                    "latency_ms": latency_ms,
                    "estimated_cost_usd": 0.0,
                },
            )

            if voice_summary:
                yield ("voice_chunk", {"text": voice_summary, "language": locale})

            yield (
                "final",
                {
                    "conversation_id": conv.id,
                    "reply": final_reply,
                    "voice_summary": voice_summary,
                    "language": locale,
                    "provider": prov_name,
                    "model": prov_model,
                    "provider_fallback_used": False,
                    "filtered_reasoning": filtered_reasoning,
                    "streamed": True,
                    "actions": [],
                    "recommendations": [],
                    "pending_actions": [],
                    "cart": None,
                    "checkout_preview": None,
                    "latency_ms": latency_ms,
                    "estimated_cost_usd": 0.0,
                },
            )
            return

        # Tool / legacy mock path (used by Phase 6 tool-loop unit/regression tests)
        queue: asyncio.Queue[tuple[str, Dict[str, Any]]] = asyncio.Queue()
        yield ("status", {"stage": "thinking", "language": locale})

        async def _cb(stage: str, payload: Dict[str, Any]) -> None:
            await queue.put((stage, payload))

        task = asyncio.create_task(
            self.run(
                db=db,
                user=user,
                message=message,
                conversation_id=conv.id,
                requested_language=requested_language,
                allow_dev_fallback=allow_dev_fallback,
                status_callback=_cb,
            )
        )
        while not task.done():
            try:
                ev, pl = await asyncio.wait_for(queue.get(), timeout=0.05)
                yield ("status", {"stage": ev, **pl})
            except asyncio.TimeoutError:
                continue
        while not queue.empty():
            ev, pl = queue.get_nowait()
            yield ("status", {"stage": ev, **pl})

        result = await task
        if result.get("voice_summary"):
            yield ("voice_chunk", {"text": result["voice_summary"], "language": result["language"]})

        words = result["reply"].split(" ")
        for idx in range(0, len(words), 5):
            piece = " ".join(words[idx : idx + 5])
            if idx + 5 < len(words):
                piece += " "
            yield ("token", {"delta": piece})
            await asyncio.sleep(0)

        yield ("final", result)


twiggy_agent = TwiggyAgent()

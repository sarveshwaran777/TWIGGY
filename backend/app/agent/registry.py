from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.agent.mcp_client import McpStreamableHttpClient, mcp_client
from app.agent.tools import (
    check_availability_tool,
    get_cart_tool,
    get_group_order_tool,
    get_menu_tool,
    prepare_checkout_tool,
    recommend_food_tool,
    request_cart_update_tool,
    search_dishes_tool,
    search_restaurants_tool,
    track_order_tool,
)
from app.core.injection import inspect_untrusted_text
from app.models.auth import User


class SearchRestaurantsArgs(BaseModel):
    city: Optional[str] = Field(default=None, max_length=64)
    cuisine: Optional[str] = Field(default=None, max_length=64)
    query: Optional[str] = Field(default=None, max_length=120)
    min_rating: Optional[float] = Field(default=None, ge=0.0, le=5.0)
    is_open: Optional[bool] = True
    max_price: Optional[int] = Field(default=None, ge=1, le=20000)
    max_eta: Optional[int] = Field(default=None, ge=5, le=180)
    limit: int = Field(default=8, ge=1, le=20)


class SearchDishesArgs(BaseModel):
    city: Optional[str] = Field(default=None, max_length=64)
    query: Optional[str] = Field(default=None, max_length=120)
    max_price: Optional[int] = Field(default=None, ge=1, le=20000)
    max_spice: Optional[int] = Field(default=None, ge=0, le=5)
    limit: int = Field(default=8, ge=1, le=20)


class GetMenuArgs(BaseModel):
    restaurant_id: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    max_price: Optional[int] = Field(default=None, ge=1, le=20000)
    max_spice: Optional[int] = Field(default=None, ge=0, le=5)
    search: Optional[str] = Field(default=None, max_length=100)


class CheckAvailabilityArgs(BaseModel):
    dish_id: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")


class RecommendFoodArgs(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    city: Optional[str] = Field(default=None, max_length=64)
    cuisine: Optional[str] = Field(default=None, max_length=64)
    max_budget: Optional[int] = Field(default=None, ge=1, le=25000)
    max_eta: Optional[int] = Field(default=None, ge=5, le=180)
    limit: int = Field(default=5, ge=1, le=10)


class EmptyArgs(BaseModel):
    pass


class RequestCartUpdateArgs(BaseModel):
    action: Literal["add_to_cart", "update_cart_item", "remove_cart_item"] = "add_to_cart"
    dish_id: Optional[str] = Field(default=None, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    cart_item_id: Optional[str] = Field(default=None, max_length=64)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_existing_restaurant_cart: bool = True
    notes: Optional[str] = Field(default=None, max_length=200)


class PrepareCheckoutArgs(BaseModel):
    promo_code: Optional[str] = Field(default=None, max_length=32)
    delivery_city: Optional[str] = Field(default=None, max_length=64)
    delivery_address: Optional[str] = Field(default=None, max_length=255)


class TrackOrderArgs(BaseModel):
    order_id: Optional[str] = Field(default=None, max_length=64)


class GetGroupOrderArgs(BaseModel):
    group_id: Optional[str] = Field(default=None, max_length=64)


ToolSpec = Dict[str, Any]


ALLOWED_TOOLS: Dict[str, ToolSpec] = {
    "search_restaurants": {
        "schema_model": SearchRestaurantsArgs,
        "description": "Search open restaurants by city, cuisine, rating, delivery ETA, and price while enforcing Allergy Shield.",
        "handler": lambda db, user, args, _cid: search_restaurants_tool(db, user, args),
        "access": "read",
    },
    "search_dishes": {
        "schema_model": SearchDishesArgs,
        "description": "Search safe, allergen-checked dishes matching user dietary restrictions.",
        "handler": lambda db, user, args, _cid: search_dishes_tool(db, user, args),
        "access": "read",
    },
    "get_menu": {
        "schema_model": GetMenuArgs,
        "description": "Retrieve verified safe menu dishes for a restaurant_id (e.g. R007).",
        "handler": lambda db, user, args, _cid: get_menu_tool(db, user, args),
        "access": "read",
    },
    "check_availability": {
        "schema_model": CheckAvailabilityArgs,
        "description": "Verify whether a dish is currently available, its restaurant is open, live price, and Allergy Shield verdict.",
        "handler": lambda db, user, args, _cid: check_availability_tool(db, user, args),
        "access": "read",
    },
    "get_cart": {
        "schema_model": EmptyArgs,
        "description": "Read the authenticated user's active shopping cart with safety status and totals.",
        "handler": lambda db, user, args, _cid: get_cart_tool(db, user, args),
        "access": "read",
    },
    "recommend_food": {
        "schema_model": RecommendFoodArgs,
        "description": "Recommend and rank safe dishes matching natural-language budget, cuisine, spice, ETA, and Allergy Shield.",
        "handler": lambda db, user, args, _cid: recommend_food_tool(db, user, args),
        "access": "read",
    },
    "request_cart_update": {
        "schema_model": RequestCartUpdateArgs,
        "description": "Propose a cart change (add/update/remove) requiring explicit user confirmation before executing.",
        "handler": lambda db, user, args, cid: request_cart_update_tool(db, user, args, conversation_id=cid),
        "access": "approval",
    },
    "prepare_checkout": {
        "schema_model": PrepareCheckoutArgs,
        "description": "Prepare a two-stage order checkout preview (does not place order or charge payment).",
        "handler": lambda db, user, args, _cid: prepare_checkout_tool(db, user, args),
        "access": "read",
    },
    "track_order": {
        "schema_model": TrackOrderArgs,
        "description": "Track the user's own order lifecycle status or suggest safe recovery if failed.",
        "handler": lambda db, user, args, _cid: track_order_tool(db, user, args),
        "access": "read",
    },
    "get_group_order": {
        "schema_model": GetGroupOrderArgs,
        "description": "View privacy-preserving group ordering session status and shared basket items.",
        "handler": lambda db, user, args, _cid: get_group_order_tool(db, user, args),
        "access": "read",
    },
}


class ToolValidationError(ValueError):
    """Raised when an LLM attempts a disallowed tool name or malformed arguments."""


class AgentToolRegistry:
    """Strict allowlisted tool registry preventing arbitrary execution, SQL/secret access, or unapproved mutations."""

    def schemas(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in ALLOWED_TOOLS.items():
            model_cls: type[BaseModel] = spec["schema_model"]
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": spec["description"],
                        "parameters": model_cls.model_json_schema(),
                    },
                }
            )
        return out

    def validate(self, tool_name: str, raw_args: Dict[str, Any]) -> Dict[str, Any]:
        spec = ALLOWED_TOOLS.get(tool_name)
        if not spec:
            raise ToolValidationError(f"Tool '{tool_name}' is not in the permitted Twiggy tool allowlist.")
        model_cls: type[BaseModel] = spec["schema_model"]
        try:
            validated = model_cls(**(raw_args or {}))
            return validated.model_dump()
        except ValidationError as exc:
            raise ToolValidationError(f"Invalid arguments for '{tool_name}': {exc}") from exc

    async def execute(
        self,
        name: str,
        args: Dict[str, Any],
        db: Session,
        user: User,
        conversation_id: Optional[str] = None,
        timeout_seconds: float = 15.0,
    ) -> Dict[str, Any]:
        validated = self.validate(name, args)
        handler: Callable[[Session, User, Dict[str, Any], Optional[str]], Dict[str, Any]] = ALLOWED_TOOLS[name]["handler"]
        # Run synchronous SQLAlchemy operations safely under timeout guard
        return await asyncio.wait_for(
            asyncio.to_thread(lambda: handler(db, user, validated, conversation_id)),
            timeout=timeout_seconds,
        )


tool_registry = AgentToolRegistry()


# =====================================================================
# Phase D: Strictly Read-Only 2-Tool MCP Registry (search_restaurants + get_menu)
# =====================================================================

PHASE_D_READ_ONLY_TOOLS = frozenset({"search_restaurants", "get_menu"})
_VALID_SAFETY_STATES = {"PASS", "BLOCKED", "UNKNOWN"}
_VALID_CC_STATES = {"CONFIRMED_SAFE", "CONFIRMED_RISK", "UNKNOWN"}


class McpSearchRestaurantsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: Optional[str] = Field(default=None, max_length=64)
    cuisine: Optional[str] = Field(default=None, max_length=64)
    search: Optional[str] = Field(default=None, max_length=120)
    diet: Optional[Literal["veg", "nonveg", "jain", "eggetarian"]] = None
    exclude_allergens: Optional[List[str]] = Field(default=None, max_length=15)
    min_rating: Optional[float] = Field(default=None, ge=0.0, le=5.0)
    max_price: Optional[int] = Field(default=None, ge=1, le=50000)
    max_eta: Optional[int] = Field(default=None, ge=5, le=180)
    is_open: Optional[bool] = None
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("city", "cuisine", "search")
    @classmethod
    def _clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("Null bytes are not permitted in filter text")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("exclude_allergens")
    @classmethod
    def _clean_allergens(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        cleaned: List[str] = []
        for item in value:
            s = str(item or "").strip().lower()
            if not s or len(s) > 40 or "\x00" in s:
                raise ValueError("Invalid allergen filter entry")
            cleaned.append(s)
        return cleaned


class McpGetMenuInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    diet: Optional[Literal["veg", "nonveg", "jain", "eggetarian"]] = None
    exclude_allergens: Optional[List[str]] = Field(default=None, max_length=15)
    max_price: Optional[int] = Field(default=None, ge=1, le=50000)
    max_spice: Optional[int] = Field(default=None, ge=0, le=5)
    jain_only: Optional[bool] = None
    safe_only: Optional[bool] = None
    search: Optional[str] = Field(default=None, max_length=120)

    @field_validator("search")
    @classmethod
    def _clean_search(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("Null bytes are not permitted in search text")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("exclude_allergens")
    @classmethod
    def _clean_allergens(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        cleaned: List[str] = []
        for item in value:
            s = str(item or "").strip().lower()
            if not s or len(s) > 40 or "\x00" in s:
                raise ValueError("Invalid allergen filter entry")
            cleaned.append(s)
        return cleaned


PHASE_D_TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "search_restaurants": {
        "schema_model": McpSearchRestaurantsInput,
        "description": (
            "Search verified restaurants via MCP by city, cuisine, search query, diet, "
            "excluded allergens, min_rating, max_price, max_eta, is_open, and limit (read-only)."
        ),
    },
    "get_menu": {
        "schema_model": McpGetMenuInput,
        "description": (
            "Retrieve menu dishes and deterministic Allergy Shield statuses for a specific "
            "restaurant_id via MCP (read-only)."
        ),
    },
}


def normalize_mcp_output(tool_name: str, raw_output: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and sanitize untrusted MCP tool output while preserving factual commerce/safety fields."""
    if not isinstance(raw_output, dict):
        raise ToolValidationError(f"MCP tool '{tool_name}' returned non-object payload")

    if tool_name == "search_restaurants":
        raw_rests = raw_output.get("restaurants")
        if not isinstance(raw_rests, list):
            raise ToolValidationError("Malformed MCP search_restaurants response: missing 'restaurants' list")
        restaurants: List[Dict[str, Any]] = []
        for r in raw_rests[:20]:
            if not isinstance(r, dict) or not r.get("id") or not r.get("name"):
                raise ToolValidationError("Malformed restaurant record in MCP output")
            name_inj, _, safe_name = inspect_untrusted_text(str(r["name"]))
            desc_inj, _, safe_desc = inspect_untrusted_text(str(r.get("sanitized_description") or ""))
            restaurants.append(
                {
                    "id": str(r["id"]),
                    "name": safe_name if name_inj else str(r["name"]),
                    "city": str(r.get("city") or ""),
                    "cuisine": str(r.get("cuisine") or ""),
                    "sanitized_description": safe_desc,
                    "has_suspicious_description": bool(r.get("has_suspicious_description") or desc_inj or name_inj),
                    "rating": float(r["rating"]) if r.get("rating") is not None else 0.0,
                    "open_hours": str(r.get("open_hours") or ""),
                    "is_open": bool(r.get("is_open", False)),
                    "price_band": int(r.get("price_band") or 1),
                    "eta_minutes": int(r["eta_minutes"]) if r.get("eta_minutes") is not None else None,
                    "distance_km": float(r["distance_km"]) if r.get("distance_km") is not None else None,
                }
            )
        return {
            "tool": "search_restaurants",
            "tool_version": str(raw_output.get("tool_version") or "1.0.0"),
            "count": int(raw_output.get("count", len(restaurants))),
            "restaurants": restaurants,
        }

    if tool_name == "get_menu":
        rest_id = str(raw_output.get("restaurant_id") or "")
        raw_dishes = raw_output.get("dishes")
        if not rest_id or not isinstance(raw_dishes, list):
            raise ToolValidationError("Malformed MCP get_menu response: missing 'restaurant_id' or 'dishes' list")
        dishes: List[Dict[str, Any]] = []
        for d in raw_dishes[:25]:
            if not isinstance(d, dict) or not d.get("id") or not d.get("name") or d.get("price") is None:
                raise ToolValidationError("Malformed dish record in MCP output")
            name_inj, _, safe_name = inspect_untrusted_text(str(d["name"]))
            reason_raw = str(d.get("safety_reason") or "")
            _, _, safe_reason = inspect_untrusted_text(reason_raw)
            safety_state = str(d.get("safety_status") or "UNKNOWN").upper()
            if safety_state not in _VALID_SAFETY_STATES:
                safety_state = "UNKNOWN"
            cc_state = str(d.get("cross_contamination_status") or "UNKNOWN").upper()
            if cc_state not in _VALID_CC_STATES:
                cc_state = "UNKNOWN"
            rest_name_raw = d.get("restaurant_name")
            safe_rest_name = None
            if rest_name_raw:
                rn_inj, _, rn_clean = inspect_untrusted_text(str(rest_name_raw))
                safe_rest_name = rn_clean if rn_inj else str(rest_name_raw)
            dishes.append(
                {
                    "id": str(d["id"]),
                    "dish_id": str(d["id"]),
                    "restaurant_id": str(d.get("restaurant_id") or rest_id),
                    "restaurant_name": safe_rest_name,
                    "name": safe_name if name_inj else str(d["name"]),
                    "dish_name": safe_name if name_inj else str(d["name"]),
                    "veg_type": str(d.get("veg_type") or ""),
                    "cuisine": str(d.get("cuisine") or ""),
                    "jain_friendly": bool(d.get("jain_friendly", False)),
                    "spice_level": int(d.get("spice_level") or 0),
                    "allergens": [str(a) for a in (d.get("allergens") or [])],
                    "inferred_risk_tags": [str(t) for t in (d.get("inferred_risk_tags") or [])],
                    "price": int(d["price"]),
                    "prep_minutes": int(d.get("prep_minutes") or 0),
                    "eta_minutes": int(d.get("prep_minutes") or 0),
                    "rating": float(d.get("rating") or 0.0),
                    "safety_status": safety_state,
                    "cross_contamination_status": cc_state,
                    "safety_reason": safe_reason,
                }
            )
        return {
            "tool": "get_menu",
            "tool_version": str(raw_output.get("tool_version") or "1.0.0"),
            "restaurant_id": rest_id,
            "count": int(raw_output.get("count", len(dishes))),
            "dishes": dishes,
        }

    if tool_name == "view_cart":
        raw_items = raw_output.get("items")
        if not isinstance(raw_items, list):
            raise ToolValidationError("Malformed MCP view_cart response: missing 'items' list")
        clean_items: List[Dict[str, Any]] = []
        for it in raw_items[:50]:
            if not isinstance(it, dict) or not it.get("dish_id") or not it.get("dish_name"):
                raise ToolValidationError("Malformed cart item record in MCP view_cart output")
            _, _, safe_dn = inspect_untrusted_text(str(it["dish_name"]))
            _, _, safe_notes = inspect_untrusted_text(str(it.get("notes") or "")) if it.get("notes") else (False, [], None)
            clean_items.append(
                {
                    "id": str(it.get("id") or ""),
                    "dish_id": str(it["dish_id"]),
                    "dish_name": safe_dn,
                    "veg_type": str(it.get("veg_type") or ""),
                    "jain_friendly": bool(it.get("jain_friendly", False)),
                    "quantity": int(it.get("quantity") or 1),
                    "unit_price": int(it.get("unit_price") or 0),
                    "line_total": int(it.get("line_total") or 0),
                    "safety_status": str(it.get("safety_status") or "UNKNOWN").upper(),
                    "cross_contamination_status": str(it.get("cross_contamination_status") or "UNKNOWN").upper(),
                    "notes": safe_notes,
                }
            )
        rest_raw = raw_output.get("restaurant_name")
        _, _, safe_rname = inspect_untrusted_text(str(rest_raw)) if rest_raw else (False, [], None)
        return {
            "tool": "view_cart",
            "tool_version": str(raw_output.get("tool_version") or "1.0.0"),
            "cart": {
                "cart_id": str(raw_output.get("cart_id") or ""),
                "restaurant_id": raw_output.get("restaurant_id"),
                "restaurant_name": safe_rname,
                "restaurant_is_open": raw_output.get("restaurant_is_open"),
                "items": clean_items,
                "subtotal": int(raw_output.get("subtotal") or 0),
                "tax_amount": int(raw_output.get("tax_amount") or 0),
                "delivery_fee": int(raw_output.get("delivery_fee") or 0),
                "total_amount": int(raw_output.get("total_amount") or 0),
                "eta_minutes": int(raw_output.get("eta_minutes") or 0),
                "item_count": int(raw_output.get("item_count", sum(i["quantity"] for i in clean_items))),
                "safety_status": str(raw_output.get("safety_status") or "PASS").upper(),
                "cross_contamination_status": str(raw_output.get("cross_contamination_status") or "UNKNOWN").upper(),
                "safety_warnings": [str(w) for w in (raw_output.get("safety_warnings") or [])[:10]],
            },
        }

    raise ToolValidationError(f"Unsupported Phase D MCP tool output '{tool_name}'")


_PRICE_TIER_LABELS = {
    1: "budget (tier 1/4)",
    2: "moderate (tier 2/4)",
    3: "mid-high (tier 3/4)",
    4: "premium (tier 4/4)",
}


def compact_catalog_for_llm(norm_output: Dict[str, Any]) -> Dict[str, Any]:
    """Return compact factual representation for LLM context (preserving IDs, prices, ratings, ETA, safety)."""
    tool_name = norm_output.get("tool")
    if tool_name == "search_restaurants":
        rests = [
            {
                "id": r["id"],
                "name": r["name"],
                "city": r["city"],
                "cuisine": r["cuisine"],
                "rating": r["rating"],
                "is_open": r["is_open"],
                "eta_minutes": r["eta_minutes"],
                "price_tier": _PRICE_TIER_LABELS.get(r["price_band"], f"tier {r['price_band']}/4"),
            }
            for r in (norm_output.get("restaurants") or [])[:8]
        ]
        return {
            "tool": "search_restaurants",
            "count": int(norm_output.get("count", len(rests))),
            "restaurants": rests,
        }
    if tool_name == "get_menu":
        dishes = [
            {
                "id": d["id"],
                "restaurant_id": d["restaurant_id"],
                "restaurant_name": d.get("restaurant_name"),
                "name": d["name"],
                "price": d["price"],
                "veg_type": d["veg_type"],
                "jain_friendly": d["jain_friendly"],
                "safety_status": d["safety_status"],
                "cross_contamination_status": d["cross_contamination_status"],
                "allergens": d["allergens"],
            }
            for d in (norm_output.get("dishes") or [])[:12]
        ]
        return {
            "tool": "get_menu",
            "restaurant_id": norm_output.get("restaurant_id"),
            "count": int(norm_output.get("count", len(dishes))),
            "dishes": dishes,
        }
    if tool_name == "view_cart":
        cart = norm_output.get("cart") or {}
        return {
            "tool": "view_cart",
            "restaurant_id": cart.get("restaurant_id"),
            "restaurant_name": cart.get("restaurant_name"),
            "item_count": cart.get("item_count", 0),
            "subtotal": cart.get("subtotal", 0),
            "delivery_fee": cart.get("delivery_fee", 0),
            "tax_amount": cart.get("tax_amount", 0),
            "total_amount": cart.get("total_amount", 0),
            "eta_minutes": cart.get("eta_minutes", 0),
            "safety_status": cart.get("safety_status", "PASS"),
            "cross_contamination_status": cart.get("cross_contamination_status", "UNKNOWN"),
            "safety_warnings": list(cart.get("safety_warnings") or []),
            "items": [
                {
                    "cart_item_id": i["id"],
                    "dish_id": i["dish_id"],
                    "dish_name": i["dish_name"],
                    "quantity": i["quantity"],
                    "unit_price": i["unit_price"],
                    "line_total": i["line_total"],
                    "safety_status": i["safety_status"],
                    "cross_contamination_status": i.get("cross_contamination_status", "UNKNOWN"),
                }
                for i in (cart.get("items") or [])[:15]
            ],
        }
    return norm_output


class PhaseDMcpReadOnlyRegistry:
    """Strict 2-tool read-only MCP registry enforcing schemas.ts contracts and blocking all mutations."""

    @staticmethod
    def _simplify_schema_prop(prop: Dict[str, Any]) -> Dict[str, Any]:
        """Flatten Pydantic v2 anyOf optional wrappers to minimal JSON Schema (~60% fewer prompt tokens)."""
        out: Dict[str, Any] = {}
        if "anyOf" in prop and isinstance(prop["anyOf"], list):
            non_null = [branch for branch in prop["anyOf"] if branch.get("type") != "null"]
            if non_null:
                base = non_null[0]
                if "type" in base:
                    out["type"] = base["type"]
                if "enum" in base:
                    out["enum"] = base["enum"]
                if "items" in base and isinstance(base["items"], dict):
                    out["items"] = {"type": base["items"].get("type", "string")}
        else:
            for key in ("type", "enum"):
                if key in prop:
                    out[key] = prop[key]
            if "items" in prop and isinstance(prop["items"], dict):
                out["items"] = {"type": prop["items"].get("type", "string")}
        if "description" in prop and prop["description"]:
            out["description"] = str(prop["description"])[:80]
        return out

    @classmethod
    def _compact_schema(cls, model_cls: type[BaseModel]) -> Dict[str, Any]:
        raw = model_cls.model_json_schema()
        props: Dict[str, Any] = {
            k: cls._simplify_schema_prop(v) for k, v in (raw.get("properties") or {}).items()
        }
        out: Dict[str, Any] = {"type": "object", "properties": props}
        if raw.get("required"):
            out["required"] = raw["required"]
        return out

    def schemas(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in PHASE_D_TOOL_SPECS.items():
            model_cls: type[BaseModel] = spec["schema_model"]
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": spec["description"],
                        "parameters": self._compact_schema(model_cls),
                    },
                }
            )
        return out

    def validate(self, tool_name: str, raw_args: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name not in PHASE_D_READ_ONLY_TOOLS:
            raise ToolValidationError(
                f"Tool '{tool_name}' is not permitted in Phase D read-only mode (allowed: search_restaurants, get_menu)."
            )
        spec = PHASE_D_TOOL_SPECS[tool_name]
        model_cls: type[BaseModel] = spec["schema_model"]
        if raw_args is None:
            raw_args = {}
        if not isinstance(raw_args, dict):
            raise ToolValidationError(f"Arguments for '{tool_name}' must be a JSON object")
        try:
            validated = model_cls(**raw_args)
            return validated.model_dump(exclude_none=True)
        except ValidationError as exc:
            raise ToolValidationError(f"Invalid arguments for '{tool_name}': {exc}") from exc

    async def execute(
        self,
        name: str,
        args: Dict[str, Any],
        auth_token: str,
        client: Optional[McpStreamableHttpClient] = None,
    ) -> Dict[str, Any]:
        validated = self.validate(name, args)
        target_client = client or mcp_client
        raw_out = await target_client.call_tool(tool_name=name, arguments=validated, token=auth_token)
        return normalize_mcp_output(name, raw_out)


phase_d_registry = PhaseDMcpReadOnlyRegistry()


# =====================================================================
# Phase E: Controlled Cart Registry (read MCP + approval-gated cart proposals)
# Strictly forbids raw add_to_cart, preview_order, place_order, cancel_order
# =====================================================================

PHASE_E_ALLOWED_TOOLS = frozenset({"search_restaurants", "get_menu", "view_cart", "propose_cart_change"})


class McpViewCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhaseECartProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["add_to_cart", "update_cart_item", "remove_cart_item"]
    dish_id: Optional[str] = Field(default=None, min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    cart_item_id: Optional[str] = Field(default=None, max_length=64)
    dish_name: Optional[str] = Field(default=None, max_length=120)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_existing_restaurant_cart: bool = Field(default=False)
    notes: Optional[str] = Field(default=None, max_length=200)

    @field_validator("dish_name", "notes", "cart_item_id")
    @classmethod
    def _clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("Null bytes are not permitted in cart proposal arguments")
        cleaned = value.strip()
        return cleaned or None


PHASE_E_TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    **PHASE_D_TOOL_SPECS,
    "view_cart": {
        "schema_model": McpViewCartInput,
        "description": "View the authenticated customer's active shopping cart, items, totals, and safety status.",
    },
    "propose_cart_change": {
        "schema_model": PhaseECartProposalInput,
        "description": (
            "Propose a cart change (add_to_cart, update_cart_item, remove_cart_item) for explicit user "
            "confirmation after Allergy Shield, open-restaurant, and live-price checks. Never mutates directly."
        ),
    },
}


class PhaseEMcpControlledCartRegistry(PhaseDMcpReadOnlyRegistry):
    """Phase E backend allowlist enforcing controlled cart proposals and blocking orders/payments."""

    def schemas(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in PHASE_E_TOOL_SPECS.items():
            model_cls: type[BaseModel] = spec["schema_model"]
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": spec["description"],
                        "parameters": self._compact_schema(model_cls),
                    },
                }
            )
        return out

    def validate(self, tool_name: str, raw_args: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name not in PHASE_E_ALLOWED_TOOLS:
            raise ToolValidationError(
                f"Tool '{tool_name}' is not permitted in Phase E (orders, checkout, payments, and direct mutations remain blocked)."
            )
        spec = PHASE_E_TOOL_SPECS[tool_name]
        model_cls: type[BaseModel] = spec["schema_model"]
        if raw_args is None:
            raw_args = {}
        if not isinstance(raw_args, dict):
            raise ToolValidationError(f"Arguments for '{tool_name}' must be a JSON object")
        try:
            validated = model_cls(**raw_args)
            return validated.model_dump(exclude_none=True)
        except ValidationError as exc:
            raise ToolValidationError(f"Invalid arguments for '{tool_name}': {exc}") from exc

    async def execute(
        self,
        name: str,
        args: Dict[str, Any],
        auth_token: str,
        client: Optional[McpStreamableHttpClient] = None,
    ) -> Dict[str, Any]:
        validated = self.validate(name, args)
        if name == "propose_cart_change":
            raise ToolValidationError(
                "propose_cart_change must execute through backend confirmation proposals, never direct MCP calls."
            )
        target_client = client or mcp_client
        raw_out = await target_client.call_tool(tool_name=name, arguments=validated, token=auth_token)
        return normalize_mcp_output(name, raw_out)


phase_e_registry = PhaseEMcpControlledCartRegistry()

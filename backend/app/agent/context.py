from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.agent.config import agent_settings
from app.agent.memory import get_user_food_preferences
from app.innovations.allergy_shield import get_user_restrictions
from app.models.agent import AgentMessage
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem


def build_agent_context(
    db: Session,
    user: User,
    conversation_id: str,
    locale: str,
) -> Dict[str, Any]:
    """Assemble sanitized customer safety constraints, active cart items, consented preferences, and bounded history."""
    profile = db.get(UserProfile, user.id)
    diet, allergens = get_user_restrictions(db, user)
    city = profile.city if profile else "Bengaluru"
    budget = profile.default_budget if profile else 500
    spice = profile.spice_tolerance if profile else 3

    pref_data = get_user_food_preferences(db, user) if agent_settings.TWIGGY_MEMORY_ENABLED else {"consent_given": False, "preferences": {}}

    active_cart_items: List[Dict[str, Any]] = []
    active_cart_rest_id: str | None = None
    active_cart_rest_name: str | None = None
    active_cart = (
        db.query(Cart)
        .filter(Cart.user_id == user.id, Cart.status == "ACTIVE")
        .order_by(Cart.created_at.desc())
        .first()
    )
    if active_cart is not None:
        c_rows = db.query(CartItem).filter(CartItem.cart_id == active_cart.id).order_by(CartItem.created_at).all()
        if c_rows:
            rest = db.get(Restaurant, active_cart.restaurant_id) if active_cart.restaurant_id else None
            active_cart_rest_id = rest.id if rest else active_cart.restaurant_id
            active_cart_rest_name = rest.name if rest else None
            dish_map = {d.id: d for d in db.query(Dish).filter(Dish.id.in_([r.dish_id for r in c_rows])).all()}
            for row in c_rows:
                dish = dish_map.get(row.dish_id)
                active_cart_items.append(
                    {
                        "cart_item_id": row.id,
                        "dish_id": row.dish_id,
                        "dish_name": dish.name if dish else row.dish_id,
                        "quantity": row.quantity,
                        "unit_price": row.unit_price_snapshot,
                        "restaurant_id": active_cart_rest_id,
                        "restaurant_name": active_cart_rest_name,
                    }
                )

    msgs = (
        db.query(AgentMessage)
        .filter(AgentMessage.conversation_id == conversation_id)
        .order_by(AgentMessage.created_at.desc())
        .limit(agent_settings.TWIGGY_HISTORY_LIMIT)
        .all()
    )
    history: List[Dict[str, Any]] = []
    recent_recommendations: List[Dict[str, Any]] = []
    recent_restaurants: List[Dict[str, Any]] = []
    for m in reversed(msgs):
        if m.role in {"user", "assistant"}:
            history.append({"role": m.role, "content": m.content})
        if m.role == "assistant" and isinstance(m.metadata_json, dict):
            if not recent_recommendations:
                recs = m.metadata_json.get("recommendations") or []
                if recs:
                    recent_recommendations = recs[:6]
            if not recent_restaurants:
                rests = m.metadata_json.get("recent_restaurants") or []
                if rests:
                    recent_restaurants = rests[:6]

    rec_hint = ""
    if recent_recommendations:
        rec_hint = " Recent Recommended Dish IDs (in order): " + ", ".join(
            f"{i}. {r.get('dish_name') or r.get('name')} [{r.get('dish_id') or r.get('id')}] ₹{r.get('price')}"
            for i, r in enumerate(recent_recommendations[:4], 1)
        )
    rest_hint = ""
    if recent_restaurants:
        rest_hint = " Recent Restaurant IDs (in order): " + ", ".join(
            f"{r.get('id')} ({r.get('name')}, {r.get('city')})"
            for r in recent_restaurants[:4]
            if r.get("id")
        )
    cart_hint = ""
    if active_cart_items:
        cart_hint = " Active Cart Items: " + ", ".join(
            f"{it['quantity']}x {it['dish_name']} [dish={it['dish_id']}, item={it['cart_item_id']}, ₹{it['unit_price']}]"
            for it in active_cart_items[:6]
        )

    context_summary = (
        f"Authenticated Customer Safety Profile: city={city}, diet={diet}, "
        f"allergens_excluded={allergens or ['none']}, default_budget_inr={budget}, spice_tolerance={spice}/5, "
        f"preferred_response_locale={locale}.{rest_hint}{rec_hint}{cart_hint}"
    )
    if pref_data.get("consent_given") and pref_data.get("preferences"):
        context_summary += f" Consented Preferences: {pref_data['preferences']}."

    return {
        "city": city,
        "diet": diet,
        "allergens": allergens,
        "budget": budget,
        "spice_tolerance": spice,
        "history": history,
        "recent_restaurants": recent_restaurants,
        "recent_recommendations": recent_recommendations,
        "active_cart_items": active_cart_items,
        "active_cart_restaurant_id": active_cart_rest_id,
        "context_summary": context_summary,
        "consented_preferences": pref_data.get("preferences", {}) if pref_data.get("consent_given") else {},
    }

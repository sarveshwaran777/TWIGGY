from __future__ import annotations

import re
import time
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.innovations.allergy_shield import evaluate_dish_safety, get_user_restrictions
from app.innovations.food_intelligence import decompose_intent, recommend_dishes
from app.innovations.group_ordering import list_user_groups
from app.innovations.multi_restaurant import create_multi_restaurant_plan
from app.innovations.preferences import learn_from_order_signal
from app.innovations.price_optimizer import optimize_budget_meal
from app.innovations.recovery import trigger_order_recovery
from app.innovations.substitution import approve_substitution, search_substitutions
from app.innovations.trust import evaluate_restaurant_trust
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Order
from app.schemas.commerce import CartAddItemRequest, OrderPlaceRequest, OrderPreviewRequest
from app.services.cart_service import add_item_to_cart, build_cart_response, get_or_create_active_cart
from app.services.order_service import place_order, preview_order


class IntentAgent:
    """Decomposes user natural-language query into structured constraints and multi-turn intents."""

    name = "IntentAgent"

    def run(self, db: Session, user: User, text: str, context_state: dict[str, Any], preferred_language: str = "auto") -> dict[str, Any]:
        profile = db.get(UserProfile, user.id)
        diet, allergens = get_user_restrictions(db, user)
        budget = profile.default_budget if profile else 500
        intent = decompose_intent(text, diet, allergens, budget, preferred_language=preferred_language)

        lower = text.strip().lower()
        intent["wants_preview"] = bool(
            re.search(
                r"\b(preview|checkout|ready\s+to\s+order|summary)\b"
                r"|(?:प्रीव्यू|चेकआउट|बिल\s*दिखाओ|ऑर्डर\s*प्रीव्यू|बिल\s*बताओ)"
                r"|\b(bill\s*dikhao|order\s*preview|checkout\s*karo|bill\s*batao)\b",
                lower,
            )
        )
        intent["wants_confirm"] = bool(
            re.search(
                r"\b(confirm\s+order|place\s+order|yes\s+confirm|approve\s+order|confirm\s+and\s+place)\b"
                r"|(?:ऑर्डर\s*कन्फर्म|ऑर्डर\s*लगाओ|ऑर्डर\s*प्लेस\s*करो|हाँ\s*कन्फर्म)"
                r"|\b(order\s*confirm\s*karo|order\s*place\s*karo|haan\s*confirm|confirm\s*kar\s*do)\b",
                lower,
            )
        )
        intent["wants_high_value_confirm"] = bool(
            re.search(
                r"\b(confirm\s+high\s+value|approve\s+above\s+2000|yes\s+confirm\s+high)\b"
                r"|(?:2000\s*से\s*(?:ऊपर|ज्यादा)\s*कन्फर्म|हाई\s*वैल्यू\s*कन्फर्म)"
                r"|\b(2000\s*se\s*(?:upar|zyada|jyada)\s*confirm|high\s*value\s*confirm)\b",
                lower,
            )
        )
        intent["wants_optimize"] = bool(
            re.search(
                r"\b(cheapest|optimize|save\s+money|best\s+value|promo|discount)\b"
                r"|(?:सस्ता|सबसे\s*सस्ता|पैसे\s*बचाओ|ऑफर|डिस्काउंट)"
                r"|\b(sabse\s*sasta|sasta|paise\s*bachao|best\s*price)\b",
                lower,
            )
        )
        intent["wants_multi_restaurant"] = bool(
            re.search(
                r"\b(two\s+restaurants|multiple\s+restaurants|multi-restaurant|combo\s+from\s+different)\b"
                r"|(?:दो\s*रेस्टोरेंट|अलग\s*अलग\s*रेस्टोरेंट)"
                r"|\b(do\s*restaurant|alag\s*restaurant)\b",
                lower,
            )
        )
        intent["wants_group"] = bool(
            re.search(
                r"\b(group\s+order|shared\s+basket|group\s+genie)\b"
                r"|(?:ग्रुप\s*ऑर्डर|सबके\s*लिए\s*ऑर्डर)"
                r"|\b(group\s*order|sabke\s*liye\s*order)\b",
                lower,
            )
        )
        intent["wants_recovery"] = bool(
            re.search(
                r"\b(recover|failed\s+order|rejected\s+order|replacement\s+order)\b"
                r"|(?:ऑर्डर\s*रिकवर|फेल\s*ऑर्डर|दूसरा\s*विकल्प)"
                r"|\b(order\s*recover|failed\s*order|dusra\s*option)\b",
                lower,
            )
        )
        intent["wants_approve_sub"] = bool(
            re.search(
                r"\b(approve\s+substitution|apply\s+substitution|use\s+replacement|switch\s+to\s+candidate)\b"
                r"|(?:विकल्प\s*अपनाओ|बदलाव\s*मंजूर|रिप्लेसमेंट\s*लगाओ)"
                r"|\b(badlav\s*manzoor|replacement\s*karo|candidate\s*add\s*karo)\b",
                lower,
            )
        )
        intent["wants_cart_status"] = bool(
            re.search(
                r"\b(what(?:'s|\s+is)\s+in\s+(?:my\s+)?cart|view\s+cart|show\s+(?:my\s+)?cart|my\s+cart)\b"
                r"|(?:मेरा\s*कार्ट|कार्ट\s*दिखाओ|कार्ट\s*में\s*क्या)"
                r"|\b(cart\s*mein\s*kya|cart\s*dikhao)\b",
                lower,
            )
        )
        intent["wants_order_status"] = bool(
            re.search(
                r"\b(track\s+(?:my\s+)?order|where\s+is\s+(?:my\s+)?order|order\s+status|show\s+(?:my\s+)?orders)\b"
                r"|(?:मेरा\s*ऑर्डर\s*कहाँ|ऑर्डर\s*ट्रैक|ऑर्डर\s*स्टेटस|मेरे\s*ऑर्डर)"
                r"|\b(order\s*kahan|order\s*track|order\s*status)\b",
                lower,
            )
        )
        intent["wants_compare"] = bool(
            re.search(
                r"\b(compare|comparison|difference|versus|vs|which\s+is\s+better)\b"
                r"|(?:तुलना|अंतर|फर्क|कौन\s*सा\s*बेहतर)"
                r"|\b(behtar\s*kaun|fark\s*kya|compare\s*karo)\b",
                lower,
            )
        )
        intent["wants_explain"] = bool(
            re.search(
                r"\b(why\s+did\s+you|why\s+this|explain|is\s+it\s+safe|allergen\s+info|ingredients?)\b"
                r"|(?:क्यों\s*चुना|सुरक्षित\s*है|एलर्जी\s*जानकारी|सामग्री\s*बताओ)"
                r"|\b(kyun\s*chuna|surakshit\s*hai|ingredients?\s*batao)\b",
                lower,
            )
        )

        # Check multi-turn dish selection from prior recommendations: ordinals ("first one", "option 2", "पहला") or dish tokens
        last_recs = context_state.get("last_recommendations", [])
        matched_from_history: list[dict[str, Any]] = []
        if last_recs:
            ord_idx: int | None = None
            if re.search(r"\b(first|1st|option\s*1|number\s*1|pehla|pehle)\b|पहला", lower):
                ord_idx = 0
            elif re.search(r"\b(second|2nd|option\s*2|number\s*2|dusra|doosra)\b|दूसरा", lower):
                ord_idx = 1
            elif re.search(r"\b(third|3rd|option\s*3|number\s*3|teesra)\b|तीसरा", lower):
                ord_idx = 2
            elif re.search(r"\b(fourth|4th|option\s*4|number\s*4|chautha)\b|चौथा", lower):
                ord_idx = 3

            if ord_idx is not None and 0 <= ord_idx < len(last_recs):
                matched_from_history.append(last_recs[ord_idx])
            else:
                for rec in last_recs:
                    d_name = rec["dish_name"].lower()
                    if any(tok in d_name for tok in intent["dish_keywords"]) or d_name in lower:
                        matched_from_history.append(rec)
        intent["matched_from_history"] = matched_from_history
        return intent


class FoodIntelligenceAgent:
    name = "FoodIntelligenceAgent"

    def run(self, db: Session, user: User, query_text: str, intent: dict[str, Any]) -> dict[str, Any]:
        return recommend_dishes(
            db=db,
            user=user,
            query_text=query_text,
            max_budget_override=intent.get("max_budget"),
            max_eta_override=intent.get("max_eta_minutes"),
            cuisine_override=intent.get("cuisine_preference"),
            limit=6,
        )


class SafetyAgent:
    name = "SafetyAgent"

    def evaluate_dish(self, db: Session, user: User, dish_id: str) -> dict[str, Any]:
        dish = db.get(Dish, dish_id)
        if not dish:
            return {"status": "BLOCKED", "reason": f"Dish {dish_id} not found"}
        diet, allergens = get_user_restrictions(db, user)
        return evaluate_dish_safety(db, dish, diet, allergens, user.id, persist_audit=True)


class SubstitutionAgent:
    name = "SubstitutionAgent"

    def run(self, db: Session, user: User, dish_id: str, reason: str) -> dict[str, Any]:
        return search_substitutions(db, user, original_dish_id=dish_id, request_reason=reason, limit=4)


class EconomicAgent:
    name = "EconomicAgent"

    def run(self, db: Session, user: User, budget: int, cuisine: Optional[str], max_eta: Optional[int]) -> dict[str, Any]:
        return optimize_budget_meal(db, user, budget=budget, cuisine=cuisine, max_eta_minutes=max_eta)


class GroupAgent:
    name = "GroupAgent"

    def list_summary(self, db: Session, user: User) -> list[dict[str, Any]]:
        return list_user_groups(db, user)


class TrustAgent:
    name = "TrustAgent"

    def assess_restaurants(self, db: Session, restaurant_ids: list[str]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        results = []
        for rid in restaurant_ids:
            if rid in seen:
                continue
            seen.add(rid)
            results.append(evaluate_restaurant_trust(db, rid, persist=False))
        return results


class RecoveryAgent:
    name = "RecoveryAgent"

    def recover_latest_failed(self, db: Session, user: User) -> Optional[dict[str, Any]]:
        failed = (
            db.query(Order)
            .filter(Order.user_id == user.id, Order.status == "FAILED")
            .order_by(Order.updated_at.desc())
            .first()
        )
        if not failed:
            return None
        return trigger_order_recovery(db, user, failed.id)


class CommerceExecutor:
    """Single authorized gateway for all cart and order mutations."""

    name = "CommerceExecutor"

    def add_to_cart(self, db: Session, user: User, dish_id: str, quantity: int, replace_cart: bool = False) -> dict[str, Any]:
        cart_out = add_item_to_cart(
            db,
            user,
            CartAddItemRequest(
                dish_id=dish_id,
                quantity=quantity,
                replace_existing_restaurant_cart=replace_cart,
            ),
        )
        return cart_out.model_dump()

    def get_cart(self, db: Session, user: User) -> dict[str, Any]:
        cart = get_or_create_active_cart(db, user.id)
        return build_cart_response(db, user, cart).model_dump()

    def approve_substitution(self, db: Session, user: User, candidate_record_id: str) -> dict[str, Any]:
        return approve_substitution(db, user, candidate_record_id, replace_in_cart=True)

    def preview_order(self, db: Session, user: User) -> dict[str, Any]:
        return preview_order(db, user, OrderPreviewRequest()).model_dump()

    def place_order(
        self,
        db: Session,
        user: User,
        confirmation_id: str,
        approved: bool,
        high_value_approved: bool,
    ) -> dict[str, Any]:
        order_out = place_order(
            db,
            user,
            OrderPlaceRequest(
                confirmation_id=confirmation_id,
                approved=approved,
                high_value_approved=high_value_approved,
            ),
        )
        # Update consent-aware preference memory after confirmed order
        if order_out.items:
            rest = db.get(Restaurant, order_out.restaurant_id)
            learn_from_order_signal(
                db,
                user,
                cuisine=rest.cuisine if rest else "Unknown",
                dish_id=order_out.items[0].dish_id,
                dish_name=order_out.items[0].dish_name,
                total_amount=order_out.total_amount,
            )
        return order_out.model_dump()

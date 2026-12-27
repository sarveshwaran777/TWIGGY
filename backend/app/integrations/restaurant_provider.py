from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.catalog import Dish, Restaurant
from app.models.integrations import RestaurantIntegration


class RestaurantProvider(ABC):
    """Abstract merchant integration interface decoupling Genie from underlying restaurant POS/APIs."""

    provider_name: str

    @abstractmethod
    def capabilities(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def verify_items_and_prices(
        self, db: Session, restaurant_id: str, items: list[tuple[str, int]]
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def submit_order(self, db: Session, order_id: str, restaurant_id: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def cancel_order(self, db: Session, order_id: str, restaurant_id: str, reason: str) -> dict[str, Any]:
        ...


class DatasetCatalogRestaurantAdapter(RestaurantProvider):
    """Authoritative local dataset catalog adapter with integration status & manual fallback."""

    provider_name = "dataset_catalog"

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "mode": "local_catalog_active",
            "supports_discovery": True,
            "supports_menu_retrieval": True,
            "supports_availability_check": True,
            "supports_price_revalidation": True,
            "supports_order_creation": True,
            "supports_cancellation": True,
            "external_pos_sync": {
                "available": False,
                "reason": "Direct Swiggy/Zomato/Petpooja/UrbanPiper POS webhooks require commercial partner onboarding and merchant OAuth keys.",
                "official_references": [
                    "https://ondc.org/ (ONDC Retail/F&B API spec)",
                    "https://docs.urbanpiper.com/ (Commercial POS aggregator)",
                ],
                "operational_fallback": "Manual merchant portal confirmation & background simulator enabled.",
            },
        }

    def verify_items_and_prices(
        self, db: Session, restaurant_id: str, items: list[tuple[str, int]]
    ) -> dict[str, Any]:
        rest = db.get(Restaurant, restaurant_id)
        if not rest or not rest.is_open:
            return {"available": False, "reason": "Restaurant closed or unavailable", "discrepancies": []}

        integ = (
            db.query(RestaurantIntegration)
            .filter(RestaurantIntegration.restaurant_id == restaurant_id)
            .first()
        )
        discrepancies: list[dict[str, Any]] = []
        verified_items: list[dict[str, Any]] = []
        for dish_id, expected_price in items:
            dish = db.get(Dish, dish_id)
            if not dish or dish.restaurant_id != restaurant_id:
                return {"available": False, "reason": f"Dish {dish_id} unavailable at {restaurant_id}", "discrepancies": []}
            if dish.price != expected_price:
                discrepancies.append(
                    {"dish_id": dish_id, "cart_price": expected_price, "live_price": dish.price}
                )
            verified_items.append({"dish_id": dish_id, "live_price": dish.price})

        if discrepancies and integ:
            integ.price_discrepancy_count += len(discrepancies)
            integ.last_synced_at = datetime.now(timezone.utc)

        return {
            "available": True,
            "restaurant_id": restaurant_id,
            "verification_status": integ.verification_status if integ else "dataset_seeded",
            "discrepancies": discrepancies,
            "verified_items": verified_items,
        }

    def submit_order(self, db: Session, order_id: str, restaurant_id: str) -> dict[str, Any]:
        rest = db.get(Restaurant, restaurant_id)
        return {
            "accepted": bool(rest and rest.is_open),
            "provider": self.provider_name,
            "merchant_ref": f"mref_{order_id[:12]}",
            "mode": "sandbox_manual_fallback",
        }

    def cancel_order(self, db: Session, order_id: str, restaurant_id: str, reason: str) -> dict[str, Any]:
        return {
            "cancelled": True,
            "provider": self.provider_name,
            "order_id": order_id,
            "reason": reason,
        }


def get_restaurant_provider() -> RestaurantProvider:
    return DatasetCatalogRestaurantAdapter()

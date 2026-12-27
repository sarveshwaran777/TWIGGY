from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.geo import CITY_CENTROIDS, compute_eta_and_delivery_fee
from app.models.catalog import Restaurant
from app.models.integrations import DeliveryTracking


class DeliveryProvider(ABC):
    """Abstract delivery integration interface for routing, dispatch, tracking, and exceptions."""

    provider_name: str

    @abstractmethod
    def capabilities(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def validate_address(
        self, city: str, address_line: str, lat: Optional[float] = None, lng: Optional[float] = None
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def estimate_delivery(
        self,
        prep_minutes: int,
        restaurant: Restaurant,
        city: str,
        lat: Optional[float],
        lng: Optional[float],
        subtotal: int,
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_dispatch(
        self,
        db: Session,
        order_id: str,
        distance_km: float,
        eta_minutes: int,
        address_validated: bool,
    ) -> DeliveryTracking:
        ...

    @abstractmethod
    def cancel_dispatch(self, db: Session, order_id: str, reason: str) -> Optional[DeliveryTracking]:
        ...


class GeoHaversineDeliveryAdapter(DeliveryProvider):
    """Deterministic Haversine distance + city fallback delivery adapter with persisted tracking."""

    provider_name = "geo_haversine"

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "mode": "local_deterministic_active",
            "supported_cities": sorted(CITY_CENTROIDS.keys()),
            "supports_address_validation": True,
            "supports_eta_calculation": True,
            "supports_tracking": True,
            "external_fleet_api": {
                "available": False,
                "reason": "Live courier dispatch (Shadowfax / Porter / Dunzo) requires commercial API credentials and webhook endpoints.",
                "official_references": [
                    "https://porter.in/api-integration (Commercial Logistics API)",
                ],
                "operational_fallback": "Deterministic ETA + background lifecycle simulator active.",
            },
        }

    def validate_address(
        self, city: str, address_line: str, lat: Optional[float] = None, lng: Optional[float] = None
    ) -> dict[str, Any]:
        clean_city = (city or "").strip().title()
        clean_addr = (address_line or "").strip()
        city_supported = clean_city in CITY_CENTROIDS
        coords_valid = True
        if lat is not None and lng is not None:
            coords_valid = (-90.0 <= lat <= 90.0) and (-180.0 <= lng <= 180.0)
        valid = city_supported and len(clean_addr) >= 3 and coords_valid
        return {
            "valid": valid,
            "eligible": city_supported and coords_valid,
            "normalized_city": clean_city,
            "address_line": clean_addr,
            "reason": (
                "Deliverable address within supported city service area."
                if valid
                else f"Address outside supported cities {sorted(CITY_CENTROIDS.keys())} or incomplete."
            ),
        }

    def estimate_delivery(
        self,
        prep_minutes: int,
        restaurant: Restaurant,
        city: str,
        lat: Optional[float],
        lng: Optional[float],
        subtotal: int,
    ) -> dict[str, Any]:
        return compute_eta_and_delivery_fee(
            prep_minutes=prep_minutes,
            rest_lat=restaurant.lat,
            rest_lng=restaurant.lng,
            user_lat=lat,
            user_lng=lng,
            user_city=city,
            subtotal=subtotal,
        )

    def create_dispatch(
        self,
        db: Session,
        order_id: str,
        distance_km: float,
        eta_minutes: int,
        address_validated: bool,
    ) -> DeliveryTracking:
        existing = db.query(DeliveryTracking).filter(DeliveryTracking.order_id == order_id).first()
        if existing:
            return existing
        rec = DeliveryTracking(
            order_id=order_id,
            provider=self.provider_name,
            address_validated=address_validated,
            distance_km=distance_km,
            estimated_minutes=eta_minutes,
            status="ASSIGNED",
            tracking_payload={"dispatched_at": datetime.now(timezone.utc).isoformat()},
        )
        db.add(rec)
        db.flush()
        return rec

    def cancel_dispatch(self, db: Session, order_id: str, reason: str) -> Optional[DeliveryTracking]:
        rec = db.query(DeliveryTracking).filter(DeliveryTracking.order_id == order_id).first()
        if rec:
            rec.status = "CANCELLED"
            rec.exception_reason = reason
            rec.updated_at = datetime.now(timezone.utc)
        return rec


def get_delivery_provider() -> DeliveryProvider:
    return GeoHaversineDeliveryAdapter()

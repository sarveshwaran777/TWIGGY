from __future__ import annotations

import math
from typing import Optional, Tuple


CITY_CENTROIDS: dict[str, Tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def resolve_city_coords(city: str, lat: Optional[float], lng: Optional[float]) -> Tuple[float, float, bool]:
    """Return coordinates or documented city-centroid fallback when precise coordinates are missing."""
    if lat is not None and lng is not None:
        return (float(lat), float(lng), False)
    normalized = city.strip().title() if city else "Bengaluru"
    coords = CITY_CENTROIDS.get(normalized, CITY_CENTROIDS["Bengaluru"])
    return (coords[0], coords[1], True)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in kilometers."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def compute_eta_and_delivery_fee(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: Optional[float],
    user_lng: Optional[float],
    user_city: str,
    subtotal: int = 0,
) -> dict:
    """Compute ETA = prep_minutes + distance-based travel_minutes, plus deterministic delivery fee."""
    u_lat, u_lng, used_fallback = resolve_city_coords(user_city, user_lat, user_lng)
    dist_km = round(haversine_km(rest_lat, rest_lng, u_lat, u_lng), 2)
    travel_minutes = max(6, min(45, round(dist_km * 2.5 + 5)))
    eta_minutes = int(prep_minutes) + int(travel_minutes)

    if subtotal >= 499:
        delivery_fee = 0
    else:
        delivery_fee = 20 + min(25, round(dist_km * 1.5))

    return {
        "distance_km": dist_km,
        "prep_minutes": int(prep_minutes),
        "travel_minutes": travel_minutes,
        "eta_minutes": eta_minutes,
        "delivery_fee": int(delivery_fee),
        "used_city_fallback": used_fallback,
    }

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.cache import cache_bus
from app.config import settings
from app.core.geo import CITY_CENTROIDS, compute_eta_and_delivery_fee
from app.core.injection import inspect_untrusted_text
from app.database import locked_transaction
from app.innovations.allergy_shield import expand_allergens, get_user_restrictions, normalize_diet
from app.models.agents_mcp import AuditLog
from app.models.auth import User, UserProfile
from app.models.pilot import PilotDish, PilotMerchant, PilotOrder
from app.seed.importer import infer_risk_tags


PILOT_VERIFICATION_STATUSES = {
    "PENDING_VERIFICATION",
    "DOCS_REVIEW",
    "COMMERCIAL_VERIFIED",
    "SUSPENDED",
    "REJECTED",
}

PILOT_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "ACCEPTED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"OUT_FOR_DELIVERY", "CANCELLED"},
    "OUT_FOR_DELIVERY": {"DELIVERED"},
}

PILOT_PRICING_MIN = 1
PILOT_HIGH_VALUE = settings.HIGH_VALUE_ORDER_THRESHOLD


class PilotRegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    legal_entity_name: str = Field(min_length=2, max_length=200)
    fssai_license: str = Field(pattern=r"^\d{14}$", description="14-digit FSSAI registration/license number")
    gstin: Optional[str] = Field(default=None, max_length=24)
    contact_phone: str = Field(min_length=7, max_length=24)
    city: str = Field(min_length=2, max_length=64)
    cuisine: str = Field(min_length=2, max_length=64)
    address_line: str = Field(min_length=4, max_length=255)
    description: str = Field(default="", max_length=600)
    lat: Optional[float] = None
    lng: Optional[float] = None
    open_hours: str = Field(default="10:00-22:30", pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")
    price_band: int = Field(default=2, ge=1, le=4)


class PilotVerifyRequest(BaseModel):
    verification_status: Literal[
        "DOCS_REVIEW", "COMMERCIAL_VERIFIED", "SUSPENDED", "REJECTED", "PENDING_VERIFICATION"
    ]
    verification_notes: str = Field(min_length=3, max_length=500)


class PilotDishInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    veg_type: Literal["veg", "nonveg", "egg", "eggetarian"] = "veg"
    jain_friendly: bool = False
    spice_level: int = Field(default=2, ge=0, le=5)
    price: int = Field(ge=1, le=25000)
    prep_minutes: int = Field(default=20, ge=5, le=120)
    is_available: bool = True
    ingredients: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    shared_equipment_risks: list[str] = Field(default_factory=list)
    kitchen_certified: bool = False
    certificate_ref: Optional[str] = Field(default=None, max_length=120)


class PilotMenuImportRequest(BaseModel):
    items: list[PilotDishInput] = Field(default_factory=list)
    csv_text: Optional[str] = Field(default=None, max_length=50000)


class PilotSafetyDeclarationRequest(BaseModel):
    ingredients: list[str] = Field(min_length=1)
    allergens: list[str] = Field(default_factory=list)
    shared_equipment_risks: list[str] = Field(default_factory=list)
    kitchen_certified: bool = False
    certificate_ref: Optional[str] = Field(default=None, max_length=120)


class PilotAvailabilityRequest(BaseModel):
    is_open: bool
    open_hours: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")


class PilotDishUpdateRequest(BaseModel):
    price: Optional[int] = Field(default=None, ge=1, le=25000)
    is_available: Optional[bool] = None
    prep_minutes: Optional[int] = Field(default=None, ge=5, le=120)


class PilotOrderPreviewRequest(BaseModel):
    merchant_id: str = Field(min_length=2, max_length=24)
    items: list[dict[str, Any]] = Field(min_length=1)  # [{"dish_id": str, "quantity": int}]
    delivery_city: Optional[str] = Field(default=None, max_length=64)
    delivery_address: Optional[str] = Field(default=None, max_length=255)
    acknowledge_unknown_allergen: bool = False


class PilotOrderPlaceRequest(BaseModel):
    confirmation_token: str = Field(min_length=16)
    approved: bool = False
    high_value_approved: bool = False


class PilotOrderDecisionRequest(BaseModel):
    decision: Literal["ACCEPT", "REJECT"]
    reason: Optional[str] = Field(default=None, max_length=255)


class PilotOrderStatusUpdateRequest(BaseModel):
    to_status: Literal["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    note: Optional[str] = Field(default=None, max_length=255)


def _assert_merchant_owner_or_admin(user: User, merchant: PilotMerchant) -> None:
    if merchant.owner_user_id != user.id and not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the verified merchant owner or platform administrator may manage this restaurant.",
        )


def _normalize_str_list(vals: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for v in vals:
        s = str(v).strip().lower()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s)
    return cleaned


def _audit(
    db: Session,
    actor_user_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    outcome: str = "success",
    details: Optional[dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details_json=details or {},
        )
    )


def _merchant_to_dict(m: PilotMerchant) -> dict[str, Any]:
    return {
        "id": m.id,
        "owner_user_id": m.owner_user_id,
        "name": m.name,
        "legal_entity_name": m.legal_entity_name,
        "fssai_license": m.fssai_license,
        "gstin": m.gstin,
        "contact_phone": m.contact_phone,
        "city": m.city,
        "cuisine": m.cuisine,
        "address_line": m.address_line,
        "description": m.description,
        "lat": m.lat,
        "lng": m.lng,
        "open_hours": m.open_hours,
        "is_open": bool(m.is_open),
        "price_band": m.price_band,
        "merchant_classification": m.merchant_classification,
        "verification_status": m.verification_status,
        "is_commercial_verified": bool(m.is_commercial_verified),
        "verified_by_user_id": m.verified_by_user_id,
        "verified_at": m.verified_at.isoformat() if m.verified_at else None,
        "verification_notes": m.verification_notes,
        "created_at": m.created_at.isoformat(),
        "updated_at": m.updated_at.isoformat(),
    }


def _evaluate_pilot_dish_safety(
    d: PilotDish, user_diet: str, user_allergens: list[str]
) -> dict[str, Any]:
    _, patterns, _ = inspect_untrusted_text(d.name)
    if patterns:
        return {
            "status": "BLOCKED",
            "cross_contamination_status": "UNKNOWN",
            "reason": "Dish name flagged by untrusted content quarantine.",
        }

    norm_diet = normalize_diet(user_diet)
    dish_veg = normalize_diet(d.veg_type)
    if norm_diet == "veg" and dish_veg != "veg":
        return {
            "status": "BLOCKED",
            "cross_contamination_status": "UNKNOWN",
            "reason": f"Dietary violation: customer is veg but dish veg_type='{d.veg_type}'.",
        }
    if norm_diet == "jain" and (not d.jain_friendly or dish_veg != "veg"):
        return {
            "status": "BLOCKED",
            "cross_contamination_status": "UNKNOWN",
            "reason": "Dietary violation: customer requires Jain-friendly preparation.",
        }
    if norm_diet == "eggetarian" and dish_veg not in {"veg", "eggetarian"}:
        return {
            "status": "BLOCKED",
            "cross_contamination_status": "UNKNOWN",
            "reason": f"Dietary violation: eggetarian profile excludes '{d.veg_type}'.",
        }

    req_allergens = expand_allergens(user_allergens)
    declared = _normalize_str_list(list(d.allergens or []))
    inferred = infer_risk_tags(d.name, declared)
    ingredients = _normalize_str_list(list(d.ingredients or []))
    equip = _normalize_str_list(list(d.shared_equipment_risks or []))

    hit_declared = req_allergens & expand_allergens(declared)
    hit_inferred = req_allergens & expand_allergens(inferred)
    hit_ingredient = req_allergens & expand_allergens(ingredients)
    hit_equip = req_allergens & expand_allergens(equip)

    if hit_declared or hit_inferred or hit_ingredient or hit_equip:
        src = "declared_allergens" if hit_declared else ("ingredients" if hit_ingredient else ("shared_equipment" if hit_equip else "lexical_dish_name"))
        return {
            "status": "BLOCKED",
            "cross_contamination_status": "BLOCKED" if hit_equip else ("SAFE" if d.kitchen_certified and d.certificate_ref else "UNKNOWN"),
            "reason": f"Allergen conflict matched via {src}: {sorted(hit_declared or hit_ingredient or hit_equip or hit_inferred)}.",
        }

    has_cc_safe = bool(d.kitchen_certified and d.certificate_ref)
    cc_status = "SAFE" if has_cc_safe else "UNKNOWN"
    has_evidence = len(ingredients) > 0 and bool(d.declaration_verified)
    if req_allergens and not has_evidence:
        return {
            "status": "UNKNOWN",
            "cross_contamination_status": cc_status,
            "reason": "Merchant has not submitted verified ingredient/allergen declaration; missing allergen info is never treated as proof of safety.",
        }

    return {
        "status": "PASS",
        "cross_contamination_status": cc_status,
        "reason": "Allergen, ingredient, and dietary checks passed.",
    }


def _dish_to_dict(
    d: PilotDish, user_diet: str = "nonveg", user_allergens: Optional[list[str]] = None
) -> dict[str, Any]:
    safety = _evaluate_pilot_dish_safety(d, user_diet=user_diet, user_allergens=user_allergens or [])
    return {
        "id": d.id,
        "merchant_id": d.merchant_id,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": bool(d.jain_friendly),
        "spice_level": d.spice_level,
        "price": d.price,
        "previous_price": d.previous_price,
        "prep_minutes": d.prep_minutes,
        "is_available": bool(d.is_available),
        "ingredients": list(d.ingredients or []),
        "allergens": list(d.allergens or []),
        "shared_equipment_risks": list(d.shared_equipment_risks or []),
        "kitchen_certified": bool(d.kitchen_certified),
        "certificate_ref": d.certificate_ref,
        "declaration_verified": bool(d.declaration_verified),
        "safety_status": safety["status"],
        "cross_contamination_status": safety["cross_contamination_status"],
        "safety_reason": safety["reason"],
        "updated_at": d.updated_at.isoformat(),
    }


def register_pilot_merchant(db: Session, user: User, req: PilotRegisterRequest) -> dict[str, Any]:
    has_inj, patterns, sanitized_desc = inspect_untrusted_text(req.description or "")
    if has_inj:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Merchant description contains disallowed prompt-injection patterns: {patterns}",
        )

    city_clean = req.city.strip()
    city_lat, city_lng = CITY_CENTROIDS.get(city_clean, CITY_CENTROIDS["Bengaluru"])
    merchant_id = f"PM-{uuid.uuid4().hex[:8].upper()}"

    m = PilotMerchant(
        id=merchant_id,
        owner_user_id=user.id,
        name=req.name.strip(),
        legal_entity_name=req.legal_entity_name.strip(),
        fssai_license=req.fssai_license.strip(),
        gstin=req.gstin.strip().upper() if req.gstin else None,
        contact_phone=req.contact_phone.strip(),
        city=city_clean,
        cuisine=req.cuisine.strip(),
        address_line=req.address_line.strip(),
        description=sanitized_desc,
        lat=req.lat if req.lat is not None else city_lat,
        lng=req.lng if req.lng is not None else city_lng,
        open_hours=req.open_hours,
        is_open=True,
        price_band=req.price_band,
        merchant_classification="commercial_pilot_merchant",
        verification_status="PENDING_VERIFICATION",
        is_commercial_verified=False,
    )
    with locked_transaction(db):
        db.add(m)
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_merchant_registered",
            resource_type="pilot_merchant",
            resource_id=merchant_id,
            details={"city": city_clean, "fssai_last4": req.fssai_license[-4:], "status": "PENDING_VERIFICATION"},
        )
        db.commit()
        db.refresh(m)
    return _merchant_to_dict(m)


def verify_pilot_merchant(
    db: Session, admin_user: User, merchant_id: str, req: PilotVerifyRequest
) -> dict[str, Any]:
    if not admin_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privilege required for commercial verification.",
        )
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")

    prev = m.verification_status
    m.verification_status = req.verification_status
    m.is_commercial_verified = req.verification_status == "COMMERCIAL_VERIFIED"
    m.verified_by_user_id = admin_user.id
    m.verified_at = datetime.now(timezone.utc)
    m.verification_notes = req.verification_notes.strip()

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=admin_user.id,
            action="pilot_merchant_verified",
            resource_type="pilot_merchant",
            resource_id=merchant_id,
            details={"from_status": prev, "to_status": req.verification_status, "is_commercial_verified": m.is_commercial_verified},
        )
        db.commit()
        db.refresh(m)
    return _merchant_to_dict(m)


def list_pilot_merchants(
    db: Session, user: User, verified_only: bool = False, mine_only: bool = False
) -> list[dict[str, Any]]:
    q = db.query(PilotMerchant)
    if mine_only and not user.is_admin:
        q = q.filter(PilotMerchant.owner_user_id == user.id)
    elif verified_only:
        q = q.filter(PilotMerchant.is_commercial_verified == True)  # noqa: E712
    elif not user.is_admin:
        q = q.filter(
            (PilotMerchant.is_commercial_verified == True) | (PilotMerchant.owner_user_id == user.id)  # noqa: E712
        )
    rows = q.order_by(PilotMerchant.created_at.desc()).all()
    return [_merchant_to_dict(m) for m in rows]


def _parse_csv_dishes(csv_text: str) -> list[PilotDishInput]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    parsed: list[PilotDishInput] = []
    for row in reader:
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        veg_raw = str(row.get("veg_type", "veg")).strip().lower()
        veg_type = veg_raw if veg_raw in {"veg", "nonveg", "egg", "eggetarian"} else "veg"
        ingredients = [x.strip() for x in re.split(r"[;|,]", str(row.get("ingredients", ""))) if x.strip()]
        allergens = [x.strip() for x in re.split(r"[;|,]", str(row.get("allergens", ""))) if x.strip()]
        equip = [x.strip() for x in re.split(r"[;|,]", str(row.get("shared_equipment_risks", ""))) if x.strip()]
        parsed.append(
            PilotDishInput(
                name=name,
                veg_type=veg_type,  # type: ignore[arg-type]
                jain_friendly=str(row.get("jain_friendly", "false")).strip().lower() in {"true", "1", "yes"},
                spice_level=min(5, max(0, int(row.get("spice_level") or 2))),
                price=max(1, int(row.get("price") or 100)),
                prep_minutes=min(120, max(5, int(row.get("prep_minutes") or 20))),
                is_available=str(row.get("is_available", "true")).strip().lower() in {"true", "1", "yes"},
                ingredients=ingredients,
                allergens=allergens,
                shared_equipment_risks=equip,
                kitchen_certified=str(row.get("kitchen_certified", "false")).strip().lower() in {"true", "1", "yes"},
                certificate_ref=str(row.get("certificate_ref") or "").strip() or None,
            )
        )
    return parsed


def import_pilot_menu(
    db: Session, user: User, merchant_id: str, req: PilotMenuImportRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)

    items = list(req.items)
    if req.csv_text and req.csv_text.strip():
        items.extend(_parse_csv_dishes(req.csv_text))
    if not items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid menu dishes provided")

    created: list[PilotDish] = []
    with locked_transaction(db):
        for item in items:
            has_inj, patterns, clean_name = inspect_untrusted_text(item.name)
            if has_inj:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Dish name blocked for prompt injection ({patterns}): {item.name}",
                )
            ing_list = _normalize_str_list(item.ingredients)
            alg_list = _normalize_str_list(item.allergens)
            equip_list = _normalize_str_list(item.shared_equipment_risks)
            if item.kitchen_certified and not item.certificate_ref:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Dish '{item.name}' cannot mark kitchen_certified without certificate_ref.",
                )
            d = PilotDish(
                merchant_id=merchant_id,
                name=clean_name,
                veg_type=item.veg_type,
                jain_friendly=item.jain_friendly,
                spice_level=item.spice_level,
                price=item.price,
                prep_minutes=item.prep_minutes,
                is_available=item.is_available,
                ingredients=ing_list,
                allergens=alg_list,
                shared_equipment_risks=equip_list,
                kitchen_certified=bool(item.kitchen_certified and item.certificate_ref),
                certificate_ref=item.certificate_ref,
                declaration_verified=len(ing_list) > 0,
            )
            db.add(d)
            created.append(d)
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_menu_imported",
            resource_type="pilot_merchant",
            resource_id=merchant_id,
            details={"dishes_imported": len(created)},
        )
        db.commit()
        for d in created:
            db.refresh(d)
    return {"merchant_id": merchant_id, "imported_count": len(created), "dishes": [_dish_to_dict(d) for d in created]}


def list_pilot_menu(db: Session, user: User, merchant_id: str) -> list[dict[str, Any]]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    if not m.is_commercial_verified and m.owner_user_id != user.id and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Merchant is pending commercial verification")
    diet, allergens = get_user_restrictions(db, user)
    dishes = db.query(PilotDish).filter(PilotDish.merchant_id == merchant_id).order_by(PilotDish.created_at.asc()).all()
    return [_dish_to_dict(d, user_diet=diet, user_allergens=allergens) for d in dishes]


def update_dish_safety_declaration(
    db: Session, user: User, merchant_id: str, dish_id: str, req: PilotSafetyDeclarationRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)
    d = db.get(PilotDish, dish_id)
    if not d or d.merchant_id != merchant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot dish not found")
    if req.kitchen_certified and not (req.certificate_ref and req.certificate_ref.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assert kitchen cross-contamination certification without a certificate reference.",
        )

    d.ingredients = _normalize_str_list(req.ingredients)
    d.allergens = _normalize_str_list(req.allergens)
    d.shared_equipment_risks = _normalize_str_list(req.shared_equipment_risks)
    d.kitchen_certified = bool(req.kitchen_certified and req.certificate_ref)
    d.certificate_ref = req.certificate_ref.strip() if req.certificate_ref else None
    d.declaration_verified = len(d.ingredients) > 0

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_dish_safety_declared",
            resource_type="pilot_dish",
            resource_id=dish_id,
            details={"merchant_id": merchant_id, "ingredients_count": len(d.ingredients), "allergens": d.allergens, "kitchen_certified": d.kitchen_certified},
        )
        db.commit()
        db.refresh(d)
    return _dish_to_dict(d)


def update_merchant_availability(
    db: Session, user: User, merchant_id: str, req: PilotAvailabilityRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)

    m.is_open = req.is_open
    if req.open_hours:
        m.open_hours = req.open_hours

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_merchant_availability_updated",
            resource_type="pilot_merchant",
            resource_id=merchant_id,
            details={"is_open": m.is_open, "open_hours": m.open_hours},
        )
        db.commit()
        db.refresh(m)
    return _merchant_to_dict(m)


def update_pilot_dish(
    db: Session, user: User, merchant_id: str, dish_id: str, req: PilotDishUpdateRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)
    d = db.get(PilotDish, dish_id)
    if not d or d.merchant_id != merchant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot dish not found")

    changes: dict[str, Any] = {}
    if req.price is not None and req.price != d.price:
        d.previous_price = d.price
        d.price = req.price
        changes["price"] = {"from": d.previous_price, "to": d.price}
    if req.is_available is not None:
        d.is_available = req.is_available
        changes["is_available"] = d.is_available
    if req.prep_minutes is not None:
        d.prep_minutes = req.prep_minutes
        changes["prep_minutes"] = d.prep_minutes

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_dish_updated",
            resource_type="pilot_dish",
            resource_id=dish_id,
            details={"merchant_id": merchant_id, **changes},
        )
        db.commit()
        db.refresh(d)
    cache_bus.invalidate_prefix_sync("pilot:")
    return _dish_to_dict(d)


def _sign_pilot_preview_token(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(settings.CONFIRMATION_HMAC_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    import base64
    b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    return f"{b64}.{sig}"


def _verify_pilot_preview_token(token: str) -> dict[str, Any]:
    import base64
    if "." not in token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Malformed pilot confirmation token")
    b64, sig = token.rsplit(".", 1)
    try:
        raw = base64.urlsafe_b64decode(b64.encode("ascii"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid pilot confirmation encoding") from exc
    expected = hmac.new(settings.CONFIRMATION_HMAC_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pilot confirmation signature mismatch")
    data = json.loads(raw.decode("utf-8"))
    exp = datetime.fromisoformat(data["expires_at"])
    if datetime.now(timezone.utc) > exp:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Pilot confirmation token expired")
    return data


def preview_pilot_order(db: Session, customer: User, req: PilotOrderPreviewRequest) -> dict[str, Any]:
    m = db.get(PilotMerchant, req.merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    if not m.is_commercial_verified or m.verification_status != "COMMERCIAL_VERIFIED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Pilot merchant status '{m.verification_status}' is not commercially verified to accept customer orders.",
        )
    if not m.is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pilot merchant is currently closed.")

    prof = db.get(UserProfile, customer.id)
    diet, allergens = get_user_restrictions(db, customer)
    del_city = (req.delivery_city or (prof.city if prof else m.city)).strip()
    del_addr = (req.delivery_address or (prof.address_line if prof else "Pilot Delivery Address")).strip()

    snapshot_items: list[dict[str, Any]] = []
    subtotal = 0
    max_prep = 15
    overall_safety = "PASS"
    overall_cc = "SAFE"

    for row in req.items:
        did = str(row.get("dish_id", ""))
        qty = int(row.get("quantity", 1))
        if qty <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantity must be >= 1")
        d = db.get(PilotDish, did)
        if not d or d.merchant_id != m.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Pilot dish '{did}' not found at {m.id}")
        if not d.is_available:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Dish '{d.name}' is currently out of stock.")

        safety = _evaluate_pilot_dish_safety(d, user_diet=diet, user_allergens=allergens)
        if safety["status"] == "BLOCKED":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=safety["reason"])
        if safety["status"] == "UNKNOWN":
            overall_safety = "UNKNOWN"
            if not req.acknowledge_unknown_allergen:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Dish allergen/ingredient declaration incomplete (UNKNOWN); set acknowledge_unknown_allergen=true after review.",
                )
        if safety["cross_contamination_status"] == "UNKNOWN":
            overall_cc = "UNKNOWN"

        line_total = d.price * qty
        subtotal += line_total
        max_prep = max(max_prep, d.prep_minutes)
        snapshot_items.append(
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "quantity": qty,
                "unit_price": d.price,
                "line_total": line_total,
                "allergens": list(d.allergens or []),
                "ingredients": list(d.ingredients or []),
            }
        )

    eta_info = compute_eta_and_delivery_fee(
        prep_minutes=max_prep,
        rest_lat=m.lat,
        rest_lng=m.lng,
        user_lat=prof.lat if prof else None,
        user_lng=prof.lng if prof else None,
        user_city=del_city,
    )
    tax_amount = round(subtotal * (settings.TAX_RATE_PERCENT / 100.0))
    delivery_fee = int(eta_info["delivery_fee"])
    total_amount = subtotal + tax_amount + delivery_fee
    conf_id = f"pcnf_{uuid.uuid4().hex[:18]}"
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)).isoformat()

    token_payload = {
        "confirmation_id": conf_id,
        "user_id": customer.id,
        "merchant_id": m.id,
        "items": snapshot_items,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "delivery_fee": delivery_fee,
        "total_amount": total_amount,
        "safety_status": overall_safety,
        "cross_contamination_status": overall_cc,
        "delivery_city": del_city,
        "delivery_address": del_addr,
        "requires_high_value_ack": total_amount > PILOT_HIGH_VALUE,
        "expires_at": expires_at,
    }
    return {**token_payload, "confirmation_token": _sign_pilot_preview_token(token_payload)}


def _pilot_order_to_dict(o: PilotOrder) -> dict[str, Any]:
    return {
        "id": o.id,
        "merchant_id": o.merchant_id,
        "customer_user_id": o.customer_user_id,
        "confirmation_id": o.confirmation_id,
        "status": o.status,
        "subtotal": o.subtotal,
        "tax_amount": o.tax_amount,
        "delivery_fee": o.delivery_fee,
        "total_amount": o.total_amount,
        "safety_status": o.safety_status,
        "cross_contamination_status": o.cross_contamination_status,
        "delivery_city": o.delivery_city,
        "delivery_address": o.delivery_address,
        "items_snapshot": list(o.items_snapshot or []),
        "status_history": list(o.status_history or []),
        "rejection_reason": o.rejection_reason,
        "created_at": o.created_at.isoformat(),
        "updated_at": o.updated_at.isoformat(),
    }


def place_pilot_order(db: Session, customer: User, req: PilotOrderPlaceRequest) -> dict[str, Any]:
    if not req.approved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Explicit customer approval required")
    data = _verify_pilot_preview_token(req.confirmation_token)
    if data["user_id"] != customer.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Confirmation belongs to a different user")
    if data.get("requires_high_value_ack") and not req.high_value_approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Orders above INR {PILOT_HIGH_VALUE} require explicit high_value_approved=true.",
        )

    with locked_transaction(db):
        if db.query(PilotOrder).filter(PilotOrder.confirmation_id == data["confirmation_id"]).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pilot confirmation already consumed")
        m = db.get(PilotMerchant, data["merchant_id"])
        if not m or not m.is_commercial_verified or not m.is_open:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Merchant is no longer open or verified")

        # Revalidate live price & availability against current merchant catalog before capturing order
        for snap in data["items"]:
            d = db.get(PilotDish, snap["dish_id"])
            if not d or not d.is_available:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Dish '{snap['dish_name']}' became unavailable")
            if d.price != snap["unit_price"]:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Price changed for '{d.name}'; generate a fresh preview.")

        now_iso = datetime.now(timezone.utc).isoformat()
        order_id = str(uuid.uuid4())
        order = PilotOrder(
            id=order_id,
            merchant_id=m.id,
            customer_user_id=customer.id,
            confirmation_id=data["confirmation_id"],
            status="PLACED",
            subtotal=data["subtotal"],
            tax_amount=data["tax_amount"],
            delivery_fee=data["delivery_fee"],
            total_amount=data["total_amount"],
            safety_status=data["safety_status"],
            cross_contamination_status=data["cross_contamination_status"],
            delivery_city=data["delivery_city"],
            delivery_address=data["delivery_address"],
            items_snapshot=data["items"],
            status_history=[{"status": "PLACED", "actor": "customer", "at": now_iso, "note": "Customer confirmed pilot order"}],
        )
        db.add(order)
        _audit(
            db,
            actor_user_id=customer.id,
            action="pilot_order_placed",
            resource_type="pilot_order",
            resource_id=order_id,
            details={"merchant_id": m.id, "total_amount": order.total_amount},
        )
        db.commit()
        db.refresh(order)
    return _pilot_order_to_dict(order)


def list_merchant_orders(db: Session, user: User, merchant_id: str) -> list[dict[str, Any]]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)
    orders = db.query(PilotOrder).filter(PilotOrder.merchant_id == merchant_id).order_by(PilotOrder.created_at.desc()).all()
    return [_pilot_order_to_dict(o) for o in orders]


def decide_merchant_order(
    db: Session, user: User, merchant_id: str, order_id: str, req: PilotOrderDecisionRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)
    order = db.get(PilotOrder, order_id)
    if not order or order.merchant_id != merchant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot order not found")
    if order.status != "PLACED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Order already in status {order.status}")

    now_iso = datetime.now(timezone.utc).isoformat()
    history = list(order.status_history or [])
    if req.decision == "ACCEPT":
        order.status = "ACCEPTED"
        history.append({"status": "ACCEPTED", "actor": "merchant", "at": now_iso, "note": req.reason or "Merchant accepted order"})
    else:
        order.status = "REJECTED"
        order.rejection_reason = req.reason or "Rejected by merchant"
        history.append({"status": "REJECTED", "actor": "merchant", "at": now_iso, "note": order.rejection_reason})
    order.status_history = history

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_order_decision",
            resource_type="pilot_order",
            resource_id=order_id,
            details={"merchant_id": merchant_id, "decision": req.decision, "status": order.status},
        )
        db.commit()
        db.refresh(order)
    return _pilot_order_to_dict(order)


def update_merchant_order_status(
    db: Session, user: User, merchant_id: str, order_id: str, req: PilotOrderStatusUpdateRequest
) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)
    order = db.get(PilotOrder, order_id)
    if not order or order.merchant_id != merchant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot order not found")

    allowed_next = PILOT_ORDER_TRANSITIONS.get(order.status, set())
    if req.to_status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid lifecycle transition from {order.status} to {req.to_status}",
        )

    order.status = req.to_status
    history = list(order.status_history or [])
    history.append(
        {
            "status": req.to_status,
            "actor": "merchant",
            "at": datetime.now(timezone.utc).isoformat(),
            "note": req.note or f"Merchant updated status to {req.to_status}",
        }
    )
    order.status_history = history

    with locked_transaction(db):
        _audit(
            db,
            actor_user_id=user.id,
            action="pilot_order_status_updated",
            resource_type="pilot_order",
            resource_id=order_id,
            details={"merchant_id": merchant_id, "to_status": req.to_status},
        )
        db.commit()
        db.refresh(order)
    return _pilot_order_to_dict(order)


def get_merchant_analytics(db: Session, user: User, merchant_id: str) -> dict[str, Any]:
    m = db.get(PilotMerchant, merchant_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pilot merchant not found")
    _assert_merchant_owner_or_admin(user, m)

    dishes = db.query(PilotDish).filter(PilotDish.merchant_id == merchant_id).all()
    orders = db.query(PilotOrder).filter(PilotOrder.merchant_id == merchant_id).all()

    status_counts = dict(Counter(o.status for o in orders))
    accepted_or_later = sum(1 for o in orders if o.status in {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"})
    gross_revenue = sum(o.total_amount for o in orders if o.status not in {"REJECTED", "CANCELLED"})
    decided = accepted_or_later + status_counts.get("REJECTED", 0)
    acceptance_rate = round((accepted_or_later / max(1, decided)) * 100.0, 2) if decided else 100.0

    dish_qty: Counter[str] = Counter()
    for o in orders:
        if o.status not in {"REJECTED", "CANCELLED"}:
            for item in (o.items_snapshot or []):
                dish_qty[item["dish_name"]] += int(item.get("quantity", 1))

    total_d = len(dishes)
    declared_ing = sum(1 for d in dishes if d.declaration_verified)
    cert_cc = sum(1 for d in dishes if d.kitchen_certified and d.certificate_ref)
    price_updates = sum(1 for d in dishes if d.previous_price is not None)

    return {
        "merchant_id": m.id,
        "merchant_name": m.name,
        "merchant_classification": m.merchant_classification,
        "verification_status": m.verification_status,
        "is_commercial_verified": bool(m.is_commercial_verified),
        "is_open": bool(m.is_open),
        "menu_metrics": {
            "total_dishes": total_d,
            "available_dishes": sum(1 for d in dishes if d.is_available),
            "ingredient_declared_count": declared_ing,
            "ingredient_coverage_percent": round((declared_ing / max(1, total_d)) * 100.0, 2) if total_d else 0.0,
            "cross_contamination_certified_count": cert_cc,
            "price_updates_recorded": price_updates,
        },
        "order_metrics": {
            "total_orders": len(orders),
            "accepted_or_progressed": accepted_or_later,
            "delivered_orders": status_counts.get("DELIVERED", 0),
            "rejected_orders": status_counts.get("REJECTED", 0),
            "gross_revenue_inr": gross_revenue,
            "acceptance_rate_percent": acceptance_rate,
            "status_breakdown": status_counts,
            "top_dishes": [{"name": k, "units_sold": v} for k, v in dish_qty.most_common(5)],
        },
    }

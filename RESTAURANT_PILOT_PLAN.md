# Twiggy Genie — Phase 6 Real Restaurant Pilot Plan & Implemented System

## 1. Strict Boundary: Synthetic Dataset vs. Commercial Verified Merchants
Twiggy Genie preserves all **120 synthetic evaluation restaurants (`R001`–`R120`)** and **3,000 synthetic dishes (`D0001`–`D3000`)** completely untouched, while enforcing an explicit classification separation:
- **Synthetic Catalog (`R001`–`R120`)**: Every row returned from `/api/restaurants`, `/api/v1/restaurants`, and `/api/trust/evaluate` exposes `merchant_classification: "synthetic_evaluation_dataset"` and **`is_commercial_verified: false`**. Trust review resolution marks synthetic rows `"dataset_reviewed_safe"` (never `"merchant_verified"`).
- **Commercial Pilot Merchants (`PM-*`)**: Reside in isolated relational extension tables (`pilot_merchants`, `pilot_dishes`, `pilot_orders` added in Alembic revision [a1b2c3d4e5f6_phase6_pilot_merchants.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/alembic/versions/a1b2c3d4e5f6_phase6_pilot_merchants.py)). Customer checkout strictly requires `verification_status == "COMMERCIAL_VERIFIED"` and `is_commercial_verified == True` (HTTP `403` fail-closed otherwise).

## 2. Implemented Pilot Architecture & Capabilities ([pilot_service.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/services/pilot_service.py), [pilot.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/routers/pilot.py))

| Capability | Endpoint | Authorization & Safety Guarantees |
|---|---|---|
| **Classification Policy** | `GET /api/v1/pilot/merchants/classification` | Explicitly separates `R001`–`R120` unverified fixtures from `PM-*` `COMMERCIAL_VERIFIED` merchants |
| **1. Restaurant Registration** | `POST /api/v1/pilot/merchants` | Authenticated owner submits brand name, legal entity, 14-digit FSSAI license regex-validated (`^\d{14}$`), GSTIN, phone, city, cuisine, address, `open_hours`; description scanned against prompt injection (`400` reject); starts in `PENDING_VERIFICATION` |
| **2. Commercial Verification** | `POST /api/v1/pilot/merchants/{merchant_id}/verify` | **Admin-only (`403` for non-admin)**: promotes `PENDING_VERIFICATION -> DOCS_REVIEW -> COMMERCIAL_VERIFIED \| SUSPENDED \| REJECTED`, records verifier user ID, timestamp, and `AuditLog` |
| **3. Structured Menu Import** | `POST /api/v1/pilot/merchants/{merchant_id}/menu/import` | **Owner or Admin only (`403` BOLA guard)**: imports JSON or CSV dish catalogs, scans dish names for injection, validates prices & prep minutes |
| **4. Ingredient, Allergen & Cross-Contamination Declarations** | `POST /api/v1/pilot/merchants/{merchant_id}/dishes/{dish_id}/safety-declarations` | Owner/Admin declares exact `ingredients`, `allergens`, `shared_equipment_risks`, and kitchen certs; requires `certificate_ref` before marking `cross_contamination_status="SAFE"`, otherwise stays `UNKNOWN` |
| **5. Store Availability & Hours** | `PATCH /api/v1/pilot/merchants/{merchant_id}/availability` | Owner/Admin toggles `is_open` & `open_hours`; closed storefronts reject customer previews (`409 Conflict`) |
| **6. Live Pricing & Item Stock Updates** | `PATCH /api/v1/pilot/merchants/{merchant_id}/dishes/{dish_id}` | Updates `price` (recording `previous_price` without altering existing order snapshots), `is_available`, and `prep_minutes`; price changes invalidate stale previews (`409 Conflict`) |
| **7. Customer Pilot Two-Stage Order & Safety Gate** | `POST /api/v1/pilot/orders/preview` & `POST /api/v1/pilot/orders` | Requires `COMMERCIAL_VERIFIED` + open merchant + in-stock dish + Allergy Shield check (blocks allergen/diet conflicts `422`, requires explicit `acknowledge_unknown_allergen` when incomplete) + HMAC-SHA256 preview token + single-use replay guard (`409`) |
| **8. Order Acceptance & Status Lifecycle** | `GET .../orders`, `POST .../decision`, `POST .../status` | Owner/Admin accepts (`PLACED -> ACCEPTED`) or rejects (`REJECTED` with reason), then advances valid stages `ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` |
| **9. Real-Time Merchant Analytics** | `GET /api/v1/pilot/merchants/{merchant_id}/analytics` | Computes real revenue, acceptance rate %, menu ingredient coverage %, certified cross-contamination counts, price update count, status distribution, and top dishes |

## 3. Frontend UI & Automated Test Verification
- **Frontend Console**: Added [frontend/src/app/pilot/page.tsx](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/src/app/pilot/page.tsx) and sidebar entry in [frontend/src/components/AppShell.tsx](file:///c:/Users/sarveshwaran/Downloads/twiggy/frontend/src/components/AppShell.tsx); compiled in Next.js `15.5.31` build (`26` routes) and verified HTTP `200` on live `next start`.
- **Automated Tests**: `2 / 2` tests passed in [backend/tests/test_phase6_pilot_merchants.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase6_pilot_merchants.py), proving synthetic/commercial separation, FSSAI & prompt-injection guards, cross-owner BOLA blocking (`403`), pre-verification checkout blocking (`403`), allergen/diet blocks (`422`), confirmation replay rejection (`409`), full delivery lifecycle, analytics accuracy, and preservation of `restaurant_count == 120` & `dish_count == 3000`.

## 4. Controlled Merchant Rollout SOP (Post-Staging Deployment)
1. **Cohort**: Onboard 3–5 partner kitchens in Bengaluru (`Koramangala` / `Indiranagar`) after staging HTTPS & live PostgreSQL/Redis are live.
2. **Pre-Go-Live Compliance Gate**: Admin verifies FSSAI registration certificate, menu ingredient declarations (`>= 90%` coverage), and sandbox payment settlement before setting `COMMERCIAL_VERIFIED`.
3. **Hypercare Guardrails**: Cap initial daily order volume per pilot store (`25/day`), enforce `<= 5 min` merchant decision SLA (`PLACED -> ACCEPTED`), and trigger Autonomous Order Recovery + instant `local_sandbox`/payment refund upon rejection.

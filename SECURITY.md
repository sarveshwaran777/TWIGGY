# Twiggy Genie — Security Architecture & Controls

## 1. Authentication, Sessions & Access Control
- **Password Hashing**: salted `bcrypt` hashes (`users.password_hash`).
- **Bearer JWT & Token Revocation**: JWT signed with `JWT_SECRET` includes unique `jti` tracked in `auth_tokens`. `POST /api/v1/auth/logout` and `POST /api/v1/auth/refresh` immediately set `is_revoked = true` on prior tokens, blocking session fixation and replay.
- **Fail-Closed Production Secret Guard**: `validate_runtime_secrets()` aborts startup when `APP_ENV` is `staging` or `production` and default development `JWT_SECRET` / `CONFIRMATION_HMAC_SECRET` remain unchanged.
- **Evaluation Route Isolation**: `POST /api/v1/eval/token` mints isolated ephemeral eval users (`is_eval_user = true`) and never bypasses ownership checks (`403 Forbidden` across different users).
- **Admin RBAC**: Privileged trust review resolution (`POST /api/v1/trust/reviews/{case_id}/resolve`) requires `user.is_admin`.

## 2. Two-Stage Transactional Checkout Integrity
1. **Stage 1 (`preview_order`)**: Validates restaurant `is_open`, dietary & allergen safety, city/distance ETA, subtotal, 5% GST `tax_amount`, delivery fee, and promo discount; binds an HMAC-SHA256 `confirmation_id` to `(user_id, cart_hash, total_amount)` with TTL (`CONFIRMATION_TTL_SECONDS`, default `600s`).
2. **Stage 2 (`place_order`)**: Executes atomically inside a DB transaction: validates caller ownership, signature, single-use status (`consumed_at IS NULL`), expiry, unchanged `cart_hash`, re-evaluated open status & safety, explicit `approved=true`, and additional `high_value_approved=true` above `₹2,000`.
3. **Concurrencies & Idempotency**: Database unique/lock constraints reject concurrent replays (`409 Conflict`), while `Idempotency-Key` headers safely deduplicate retries into `idempotency_keys` without double charging or double ordering.

## 3. Prompt Injection & Deterministic Safety Isolation
- All restaurant descriptions are scanned and quarantined via `restaurant_data_versions` (`has_suspicious_description`, `sanitized_description`). All 8 injected catalog entries (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are detected and neutralized.
- **Fail-Closed Allergy Shield (`PASS` / `BLOCKED` / `UNKNOWN`)**: Empty declared allergen lists (`[]`) never prove safety unless kitchen/ingredient provenance exists; cross-contamination remains `UNKNOWN` unless `kitchen_certified && verified` in `cross_contamination_evidence`. LLMs cannot override deterministic safety rejections.

## 4. API & Transport Hardening
- **Security Headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Cache-Control: no-store` on `/auth`, `/orders`, and `/payments`.
- **Rate Limiting**: Thread-safe sliding window per Bearer identity (and per-user limiter inside `mcp-server`), preventing spoofed `X-Forwarded-For` bypasses.
- **Log & Audit Redaction**: `JsonFormatter` and `redact_dict()` scrub `Bearer`, `password`, `token`, `api_key`, `sk_test_*`, `whsec_*`, `card_number`, `pan`, `cvv`, and webhook signature headers before persistence or output.
- **Webhook Verification**: Verifies `t=...,v1=...` HMAC-SHA256 signatures, enforces a 300s timestamp tolerance window, and deduplicates `(provider, event_id)` in `payment_webhook_events`.

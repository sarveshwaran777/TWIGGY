# Twiggy Genie — Phase 4 Final Security Report

## 1. Security Test Suites Executed Post-Final Edits

| Suite | Command | Result | Scope Verified |
|---|---|---|---|
| **Backend Pytest Suite** | `pytest -p no:cacheprovider -v --tb=short` | **30 / 30 passed** (`37.53s`) | Auth/RBAC, Phase 1–6 security, Phase 4 `validate_runtime_secrets()` & eval-account password login lock (`user.is_eval_user`), SQLi/XSS, BOLA, rate-limit `XFF` spoof protection, stale webhook replay, concurrent `place_order` lock, secret redaction |
| **Adversarial Suite** | `python eval/adversarial_suite.py` | **12 / 12 passed** | All 8 prompt-injected descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`), declared & lexical allergens, veg/jain diet locks, replay/expiry/cart-tamper, BOLA, closed restaurants, `UNKNOWN` safety, group privacy, non-auto recovery |
| **40-Intent Evaluation** | `python eval/run_eval.py` | **E4 40 / 40 (100.0%)** | `0` allergen, dietary, constraint, unauthorized-order, or bypass violations; `100.0%` recovery (`0.0` violations vs `26` in E1 baseline) |
| **Live Multi-Process HTTP E2E** | `python eval/live_http_e2e.py` | **10 / 10 passed** | Cross-process token rotation (`jti` revocation), Allergy Shield blocks, webhook HMAC verification, cross-user `mcp-session-id` `403` hijack guard |
| **Remote MCP Server Suite** | `cd mcp-server ; npm test` | **5 / 5 passed** | All 8 tools (`v1.0.0`), Bearer token isolation, `Idempotency-Key`, distributed TCP RESP2 throttling (`429`) |

## 2. Phase 4 Security Invariants Verified
1. **Ephemeral Eval Account Lock** (`backend/app/services/auth_service.py` + `test_phase4_cloud_and_checkout.py`):
   - `POST /api/v1/eval/token` creates isolated accounts with `is_eval_user=True` and non-bcrypt password marker `!eval_token_only:<hex>`.
   - HTTP login attempts reject `eval_*@eval.twiggy.local` (`422` via `EmailStr` / `min_length`), and `login_user()` enforces `401 Unauthorized` whenever `user.is_eval_user` is true, while normal accounts continue using `bcrypt` (`rounds=12`).
2. **Fail-Closed Secret Validation** (`backend/app/config.py`):
   - `validate_runtime_secrets()` raises `RuntimeError` when `APP_ENV` is `staging` or `production` and `JWT_SECRET`, `CONFIRMATION_HMAC_SECRET`, or `LOCAL_WEBHOOK_SECRET` contains `"dev-only"` or `< 32` characters.
3. **Deterministic Allergy Shield & Un-Cached Checkout Safety**:
   - Cart checkout (`evaluate_cart_safety(..., use_cache=False)`) reads live un-cached SQL ingredients, allergen tags, and cross-contamination tables; missing evidence stays `UNKNOWN`, and LLMs cannot override safety denials.
4. **Two-Stage HMAC Checkout & Webhook Replay Guards**:
   - Confirmations bind `(user_id, cart_hash, total_amount)` with TTL (`600s` default) and `> ₹2,000` extra approval; concurrent `place_order` calls allow only 1 order; webhook handler validates `t=...,v1=...` (`300s` tolerance) and deduplicates `(provider, event_id)`.
5. **Untrusted Data & Injection Quarantine**:
   - All 8 injected restaurant descriptions are scrubbed and stored safely in `restaurant_data_versions`; `JsonFormatter` and `redact_dict()` scrub secrets, Bearer tokens, card details, and webhook signatures.

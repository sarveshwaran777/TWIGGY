# Twiggy Genie — Phase 5 Payment & Commerce Sandbox Verification

## 1. Payment Provider Scope ([backend/app/integrations/payment_provider.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/integrations/payment_provider.py))
No external payment gateway credentials (`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`) are configured in the environment. Zero fake external payment successes are generated.

## 2. Verified Sandbox & Fail-Closed Integration Matrix

| Integration | Status | Post-Edit Verification Run | Key Behaviors Proven |
|---|---|---|---|
| **`local_sandbox` Payment Adapter** | **Active Test Sandbox** | Verified live over TCP HTTP in `eval/live_http_e2e.py` (`checkout_payment_webhook_refund`, `failed_payment_and_order_recovery`) + `test_phase2_integrations.py` (`35/35` Pytest) | Intent creation, `Idempotency-Key` deduplication, capture, `simulate_fail` (`FAILED`), HMAC `t=...,v1=...` webhook validation (`300s` replay guard), forged webhook `401` rejection, duplicate `event_id` deduplication, refund creation (`REFUNDED`), and safe recovery (`PAYMENT_FAILURE`, `auto_placed: false`) |
| **`stripe_test` Adapter** | **Unconfigured (`credentials_required_not_live`)** | `test_phase_f_providers.py` (`35/35` Pytest) | Returns `HTTP 503` when `STRIPE_SECRET_KEY` is unset; `StripeTestPaymentAdapter.verify_webhook_signature` verified against `t=...,v1=...` HMAC vectors |
| **`razorpay_test` Adapter** | **Unconfigured (`credentials_required_not_live`)** | `test_phase_f_providers.py` (`35/35` Pytest) | Returns `HTTP 503` when Razorpay keys are unset; `RazorpayTestPaymentAdapter.verify_webhook_signature` HMAC verification tested |
| **Restaurant POS Integrations** | **Internal `dataset_catalog` Only (`external_pos_sync.available: false`)** | `/api/v1/integrations/capabilities` & `/api/v1/providers/health` verified in `test_phase2_integrations.py` & `test_phase_f_providers.py` | External Swiggy/Zomato/Petpooja/UrbanPiper POS sync explicitly marked unavailable without commercial API agreements |
| **Delivery Fleet Integrations** | **Internal `geo_haversine` Only (`external_fleet_api.available: false`)** | `/api/v1/delivery/validate-address` & `/api/v1/delivery/orders/{id}` verified in `test_phase2_integrations.py` | Address city eligibility (`Atlantis` rejected), coordinate/city ETA computation, and background simulator lifecycle work locally; third-party couriers remain cleanly unconfigured |
| **LLM Adapters (`openai` / `gemini`)** | **Credentials Unset -> `deterministic_local`** | `test_phase_f_providers.py` & 40-intent `eval/run_eval.py` | Missing API keys cleanly route to `$0.00` deterministic planner without HTTP errors |

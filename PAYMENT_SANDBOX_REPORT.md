# Twiggy Genie — Phase 6 Payment & Provider Sandbox Report

## 1. Credential & Gateway Scope (Honest Disclosure)
External payment and LLM API credentials (`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `OPENAI_API_KEY`, `GEMINI_API_KEY`) are **not configured** in the environment. No external payment transactions were faked, and no raw card details are ever accepted or stored.

## 2. Post-Edit Verified Payment, Webhook & Recovery Matrix

| Provider / Adapter | Runtime State | Verified Checks (Post-Final Edits) | Outcome |
|---|---|---|---|
| **`local_sandbox`** | **Active Test Sandbox** | Live HTTP (`eval/live_http_e2e.py` `checkout_payment_webhook_refund` + `failed_payment_and_order_recovery`) and Pytest (`test_phase2_integrations.py`, `test_phase6_security_reliability.py`) | Intents created with `Idempotency-Key`, capture & fail simulation verified, HMAC `t=...,v1=...` webhooks (`300s` replay guard) enforced, forged signatures rejected (`401`), duplicate `(provider, event_id)` deduplicated, automatic refunds + `PAYMENT_FAILURE` safe recovery verified |
| **`stripe_test`** | **`credentials_required_not_live`** | `test_phase_f_providers.py` (`37/37` Pytest) | Fails closed with `HTTP 503` when `STRIPE_SECRET_KEY` is unset; `StripeTestPaymentAdapter.verify_webhook_signature` verified with HMAC-SHA256 vectors |
| **`razorpay_test`** | **`credentials_required_not_live`** | `test_phase_f_providers.py` (`37/37` Pytest) | Fails closed with `HTTP 503` when Razorpay keys are unset; `RazorpayTestPaymentAdapter.verify_webhook_signature` HMAC verified |
| **Commercial Restaurant POS** | **`dataset_catalog` + New Pilot Portal (Phase 6)** | `/api/v1/integrations/capabilities` & `/api/v1/pilot/merchants/*` | Swiggy/Zomato/Petpooja/UrbanPiper webhooks stay honestly `available: false`; manual merchant portal registration, menu import, order acceptance, and status updates are fully operational locally |
| **Courier Fleet** | **`geo_haversine` (`external_fleet_api.available: false`)** | `test_phase2_integrations.py` | Haversine distance/city ETA & validation active; external courier partner APIs require commercial credentials |
| **LLM (`openai` / `gemini`)** | **Unconfigured -> `deterministic_local`** | `test_phase_f_providers.py` + `eval/run_eval.py` (`$0.00`) | Deterministic safety-first orchestrator active locally |

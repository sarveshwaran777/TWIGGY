# Twiggy Genie — External Provider Integration Status

All provider adapters follow explicit environment configuration, fail-closed unconfigured guards (`HTTP 503` / deterministic fallback), signed webhook validation, and honest live-capability reporting at `GET /api/v1/providers/health` (`GET /api/v1/integrations/capabilities`). No fake external provider successes are ever fabricated.

| Domain | Adapter / Mode | Status | Required Credentials / Config | Fallback & Verification Status |
|---|---|---|---|---|
| **LLM** | `deterministic_local` | **Active** | None | `$0.00` deterministic planner active cleanly |
| **LLM** | `openai` | **Credentials Required** | `OPENAI_API_KEY`, `OPENAI_MODEL` | Fails over cleanly to local deterministic synthesis if key unset or API errors (`test_phase_f_providers.py` passed) |
| **LLM** | `gemini` | **Credentials Required** | `GEMINI_API_KEY`, `GEMINI_MODEL` | Fails over cleanly to local deterministic synthesis if key unset |
| **Payments** | `local_sandbox` | **Active (Test Sandbox)** | `LOCAL_WEBHOOK_SECRET` | Full intents, capture/fail simulation, HMAC `t=...,v1=...` webhooks (`300s` replay guard), idempotency, auto-refunds (`test_phase2_integrations.py` passed) |
| **Payments** | `stripe_test` | **Credentials Required** | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Returns `503` when `STRIPE_SECRET_KEY` is unset; HMAC `Stripe-Signature` verifier tested (`test_phase_f_providers.py` passed) |
| **Payments** | `razorpay_test` | **Credentials Required** | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Returns `503` when Razorpay keys are unset; HMAC signature verifier tested (`test_phase_f_providers.py` passed) |
| **Restaurant POS** | `dataset_catalog` | **Active** | None | External Swiggy/Zomato/Petpooja/UrbanPiper webhooks report `available: false`; manual fallback & price revalidation active |
| **Delivery Fleet** | `geo_haversine` | **Active** | None | External courier APIs (Porter/Shadowfax) report `available: false`; Haversine ETA, address validation, and lifecycle worker active |

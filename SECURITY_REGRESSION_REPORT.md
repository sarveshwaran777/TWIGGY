# Twiggy Genie — Security & Regression Verification Report

## 1. Regression Verification Matrix (Executed Post-Optimization)

| Check / Suite | Command | Outcome | Key Assertions Verified |
|---|---|---|---|
| **Backend Pytest Suite** | `pytest -p no:cacheprovider -v --tb=short` | **27 / 27 passed** | Auth/RBAC, 2-stage confirmations, 10 innovations, multi-turn agents, Phase 1–6 security, Postgres DDL + topological migrator, Redis TCP RESP + failover, N+1 batching, provider fail-closed checks |
| **Evaluation 40 Intents** | `python eval/run_eval.py` | **40 / 40 (E4 100%)** | `0` allergen, dietary, unauthorized-order, or bypass violations; avg latency `192.72 ms`; recovery `100.0%` (`3/3`) |
| **Adversarial Suite** | `python eval/adversarial_suite.py` | **12 / 12 passed** | All 8 malicious restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`), declared + lexical allergens, veg/jain locks, replay, expiry, cart tamper, BOLA, closed venue, `UNKNOWN` safety, group privacy, recovery non-auto-place |
| **Live Demo Scenarios** | `python eval/run_demos.py` | **6 / 6 passed** | Natural-language discovery, injection neutralization, constraint-preserving substitution, 5-person group ordering, order recovery preview, MCP + Genie shared cart continuity |
| **Database Integrity & Backup** | `backup_db.py` + `restore_db.py` | **Verified** | SQLite snapshot (`12,255,232` bytes, SHA-256 `50a5877f...4ce`), restored `120` restaurants & `3,000` dishes with `0` orphan FKs |

## 2. Phase 3 Security Invariants Confirmed
- **Allergy Shield Non-Regression**: Provenance batching and caching NEVER bypass deterministic `PASS`/`BLOCKED`/`UNKNOWN` evaluation, NEVER claim cross-contamination safety without `kitchen_certified && verified`, and checkout (`evaluate_cart_safety`, `place_order`) always reads live un-cached DB rows.
- **User Isolation (BOLA)**: Verified cross-user `403`/`404` blocks across orders, payments, refunds, delivery tracking, groups, genie sessions, and MCP `mcp-session-id` hijacking.
- **Confirmation & Idempotency**: Replay tests, expired confirmation `410`, post-preview cart modification `409`, concurrent `place_order` race protection (only 1 order created across parallel callers), and `Idempotency-Key` deduplication all passed.
- **Session Fixation & Secret Scrubbing**: `/api/v1/auth/refresh` immediately revokes the prior JWT `jti`; log formatter and admin/developer endpoints redact secrets, tokens, card numbers, CVVs, and webhook signatures.

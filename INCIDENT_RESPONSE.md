# Twiggy Genie — Incident Response & Recovery Runbook

## 1. Severity Classification & Immediate Triage
- **SEV-1 (Safety / Confirmation / Auth Breach)**: Any bypass of Allergy Shield, leaked credential, or duplicate order charge.
  1. Immediately toggle `RATE_LIMIT_ENABLED=true`, rotate `JWT_SECRET` and `CONFIRMATION_HMAC_SECRET` in the secret manager, and restart backend workers (all existing tokens/confirmations invalidate immediately).
  2. Inspect `GET /api/v1/admin/analytics` alerts and correlation IDs in structured JSON logs (`X-Correlation-ID`).
  3. Query `safety_assessments`, `order_confirmations`, and `mcp_tool_audit` for affected `correlation_id` or `user_id` (never logging raw secrets).
- **SEV-2 (Database / Payment Webhook / Restaurant Discrepancy)**:
  1. Check `GET /api/health/ready`. If DB corruption is suspected, run verified restore from the latest SHA-256 snapshot via `python scripts/restore_db.py backups/<snapshot>`.
  2. For payment webhook delivery failures or replay spikes, inspect `payment_webhook_events` and reconcile pending intents safely using idempotent calls.
  3. For flagged restaurant price mismatches or prompt-injection attempts, review `GET /api/v1/trust/reviews?status_filter=OPEN` and mark offending merchants `RESTRICTED` via admin resolution.
- **SEV-3 (Redis Outage or External LLM Timeout)**:
  - Both Redis and LLM providers degrade gracefully without outage: `SlidingWindowRateLimiter` continues in-process, and Genie orchestrator falls back automatically to deterministic local intelligence.

## 2. Post-Incident Verification Checklist
1. Execute full regression, adversarial, and Phase 6 security suites (`pytest -v` in `backend/`, `npm test` in `mcp-server/`, `npm test` in `frontend/`).
2. Confirm zero constraint violations in `python eval/run_eval.py` and `python eval/adversarial_suite.py`.
3. Verify backup integrity with `python scripts/backup_db.py` before closing the incident.

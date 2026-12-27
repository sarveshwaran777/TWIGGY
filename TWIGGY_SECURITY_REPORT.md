# TWIGGY AI — Security Report (`TWIGGY_SECURITY_REPORT.md`)

## Enforced Safeguards Across the Agent Pipeline

1. **Authentication & Ownership Isolation (BOLA Prevention)**:
   - Every `/api/v1/agent/*` action extracts identity exclusively from the signed Bearer JWT (`get_current_user`).
   - `AgentConversation`, `AgentActionProposal`, and `UserFoodPreference` queries verify `user_id == user.id`; cross-user access returns `403` / `404`.
2. **Allowlisted Tool Execution & Zero Direct Checkout Bypass**:
   - `AgentToolRegistry` enforces exact Pydantic input schemas (`quantity: 1..50`, safe dish ID regexes) and rejects unknown/disallowed tools (`place_order`, SQL, shell commands).
   - Direct payment execution and two-stage `place_order` bypass remain unreachable by LLM tools.
3. **Human-in-the-Loop Atomic Proposal Verification (`services/approvals.py`)**:
   - Cart mutations require a `PENDING` `AgentActionProposal` confirmed via `POST /api/v1/agent/actions/{id}/confirm`.
   - Confirmation performs atomic `PENDING -> EXECUTING -> EXECUTED` updates inside `locked_transaction(db)`, preventing double-execution/replay (`409 Conflict`), rejecting expired proposals (`400 Bad Request`), rejecting upward price drift (`409 Conflict`), verifying live restaurant open status, and re-running Allergy Shield (`422 Unprocessable Entity` on unsafe items).
4. **Allergy Shield & Untrusted Catalog Isolation**:
   - Allergy Shield remains deterministic and non-overridable (`PASS` / `BLOCKED` / `UNKNOWN`).
   - Restaurant descriptions are filtered with `inspect_untrusted_text` / `wrap_untrusted_catalog_text` so embedded prompt-injection directives never reach tool logic or model instructions.
5. **Privacy & Consent Memory Controls**:
   - `user_food_preferences` rejects sensitive attributes (`SENSITIVE_BLOCKED_ATTRIBUTES`), stores nothing unless `consent_given=True`, and wipes records immediately on consent revocation or `DELETE /api/v1/agent/preferences`.
   - Database credentials, API keys, and JWT secrets never enter model prompts.

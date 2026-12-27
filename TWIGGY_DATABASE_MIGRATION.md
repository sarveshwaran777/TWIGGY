# TWIGGY AI — Database Migration (`TWIGGY_DATABASE_MIGRATION.md`)

## Alembic Migration Revision

- **Revision ID**: `b2c3d4e5f6a7`
- **Down Revision**: `a1b2c3d4e5f6` (`phase6_pilot_merchants`)
- **Migration File**: `backend/alembic/versions/b2c3d4e5f6a7_add_twiggy_agent_tables.py`
- **Models File**: `backend/app/models/agent.py` (registered in `backend/app/models/__init__.py`)

## Added Tables (Additive Only; Existing 43+ Tables Preserved)

1. **`agent_conversations`**:
   - `id` (`String(36)` PK UUID), `user_id` (`String(36)` FK `users.id` ON DELETE CASCADE, indexed), `title` (`String(200)`), `language` (`String(16)`), `created_at`, `updated_at`.
2. **`agent_messages`**:
   - `id` (`String(36)` PK UUID), `conversation_id` (`String(36)` FK `agent_conversations.id` ON DELETE CASCADE), `role`, `content`, `language`, `tool_calls_json` (`JSON`/`JSONB`), `metadata_json` (`JSON`/`JSONB`), `created_at`.
   - Index: `ix_agent_messages_conv_created` (`conversation_id`, `created_at`).
3. **`agent_action_proposals`**:
   - `id` (`String(36)` PK UUID), `user_id` (`String(36)` FK `users.id` ON DELETE CASCADE), `conversation_id` (`String(36)` FK `agent_conversations.id` ON DELETE SET NULL), `action`, `arguments` (`JSON`/`JSONB`), `preview_summary` (`JSON`/`JSONB`), `status` (`PENDING | EXECUTING | EXECUTED | CANCELLED | EXPIRED | FAILED`), `idempotency_key` (unique), `result_json` (`JSON`/`JSONB`), `expires_at`, `created_at`, `decided_at`.
   - Composite index: `ix_agent_proposals_user_status` (`user_id`, `status`).
4. **`user_food_preferences`**:
   - `id` (`String(36)` PK UUID), `user_id` (`String(36)` FK `users.id` ON DELETE CASCADE, unique), `preferred_language`, `preferences` (`JSON`/`JSONB`), `consent_given` (`Boolean`), `consent_at`, `updated_at`.

## Compatibility Verification
- Both SQLite WAL (`render_as_batch=True`) and PostgreSQL offline DDL (`alembic upgrade head --sql` using `JSONB`) compile cleanly, and `scripts/migrate_sqlite_to_postgres.py` discovers all new tables automatically via `Base.metadata.sorted_tables`.

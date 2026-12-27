# Twiggy Genie — PostgreSQL Migration Report

## 1. SQLAlchemy Connection Pooling & Concurrency Architecture
Updated [backend/app/database.py](backend/app/database.py) and [backend/app/config.py](backend/app/config.py) to support production PostgreSQL connections while retaining clean SQLite WAL fallback for standalone dev:
- **PostgreSQL `QueuePool` Settings**: `DB_POOL_SIZE=20`, `DB_MAX_OVERFLOW=30`, `DB_POOL_TIMEOUT=30`, `DB_POOL_RECYCLE=1800`, `pool_pre_ping=True`.
- **SQLite Optimization Preserved as Dev Fallback**: `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`, `cache_size=-32000`, `temp_store=MEMORY`.
- **Pool Telemetry**: `pool_status()` exposes `dialect`, `pool_class`, `size`, `checkedin`, `checkedout`, and `overflow` on `/api/v1/health` and `/api/v1/admin/analytics`.

## 2. Schema, Migrations & Performance Indexes (`alembic`)
- `760e19bb3330`: Core 32-table foundation (`restaurants`, `dishes`, `users`, `order_confirmations`, `orders`, etc.).
- `d7f8dc44fb9a`: Phase 2 integrations & provenance (+11 tables, `tax_amount` column).
- `5226d86df5fa` (`phase3_postgres_indexes`): Added 9 composite query indexes targeting hot paths:
  - `ix_restaurants_city_open_rating` on `restaurants(city, is_open, rating)`
  - `ix_dishes_rest_rating_price` on `dishes(restaurant_id, rating, price)`
  - `ix_rdv_rest_imported` on `restaurant_data_versions(restaurant_id, imported_at)`
  - `ix_trust_rest_assessed` on `trust_assessments(restaurant_id, assessed_at)`
  - `ix_orders_user_placed` on `orders(user_id, placed_at)` and `ix_orders_rest_status` on `orders(restaurant_id, status)`
  - `ix_carts_user_status` on `carts(user_id, status)`
  - `ix_agent_events_sess_created` on `agent_events(session_id, created_at)`
  - `ix_safety_user_eval` on `safety_assessments(user_id, evaluated_at)`

## 3. Database Container Initialization (`docker/postgres/init.sql`)
- Installs `vector` (`pgvector`) and `pg_trgm` extensions automatically on container init.
- Configured in `docker-compose.yml` with `max_connections=200`, `shared_buffers=256MB`, `effective_cache_size=512MB`, persistent `pgdata` volume, and `pg_isready` health check.

## 4. Data Migration Script & Verification (`scripts/migrate_sqlite_to_postgres.py`)
- Preserves original SQLite DB untouched (`backend/twiggy_genie.db` — verified `120` restaurants, `3,000` dishes).
- Iterates `Base.metadata.sorted_tables` in foreign-key dependency order with batched idempotent inserts (`batch_size=500`) and SHA-256 dataset ID verification (`restaurant_ids_sha256: 31189f7b0835829e`, `dish_ids_sha256: 08f8f08450c5ad1e`).
- **Verification Executed**:
  1. `pytest tests/test_phase_a_postgres_migration.py`: **3 / 3 passed** — verified PostgreSQL `alembic upgrade head --sql` offline DDL compilation (`JSONB`, foreign keys, unique constraints, and all 9 new indexes), topological DB migration & second-run idempotency (`inserted == 0` on all 43 tables), and `/api/v1/health/ready`.
  2. `python scripts/migrate_sqlite_to_postgres.py --dry-run --target-url "postgresql+psycopg://..."`: **43 tables verified**, `restaurants=120`, `dishes=3000`, `orphan_dishes=0`.
- **Unresolved Limitation**: Live execution against a running PostgreSQL server instance has not been performed yet because PostgreSQL and Docker are not installed on the local Windows host.

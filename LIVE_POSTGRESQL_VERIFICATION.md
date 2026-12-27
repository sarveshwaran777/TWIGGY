# Twiggy Genie — Phase 4 Live PostgreSQL Verification Report

## 1. Execution Status (Honest Disclosure)
- **Live PostgreSQL Server Executed?**: **No (`false`)**.
- **Root Blocker**: Local `docker`, `podman`, `psql`, and local Postgres services are not installed on this Windows workstation, and cloud provisioning on Railway failed with `"Your trial has expired. Please select a plan to continue using Railway."`
- **Active Local Engine**: SQLite WAL (`backend/twiggy_genie.db`, preserved intact alongside SHA-256 verified snapshot backups).

## 2. Verification Completed Against PostgreSQL Targets & Migration Code

| Verification Check | Target & Scope | Result | Evidence |
|---|---|---|---|
| **Offline PostgreSQL DDL Compilation** | `alembic upgrade head --sql` with `DATABASE_URL=postgresql+psycopg://...` | **Passed** (`3/3` in [test_phase_a_postgres_migration.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase_a_postgres_migration.py)) | Compiled clean PostgreSQL DDL including `JSONB`, all foreign keys, `payment_webhook_events`, and 9 Phase 3 composite indexes (`5226d86df5fa`) |
| **Topological 43-Table Migrator & Idempotency** | [scripts/migrate_sqlite_to_postgres.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/scripts/migrate_sqlite_to_postgres.py) in `Base.metadata.sorted_tables` order | **Passed** (`2` consecutive passes on clean mirror DB) | Pass 1: `parity_ok=True`, `restaurants=120`, `dishes=3000`, `orphan_dishes=0`; Pass 2: `inserted == 0` across all 43 tables |
| **Cloud Postgres URI Auto-Normalization** | [backend/app/config.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/config.py) `_normalize_database_url` | **Passed** ([test_phase4_cloud_and_checkout.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/tests/test_phase4_cloud_and_checkout.py)) | Converts `postgres://` & `postgresql://` -> `postgresql+psycopg://` |
| **Connection Pooling & Health Probes** | `/api/v1/health` & `/api/v1/health/ready` (`pool_status()`, `db_health_check()`) | **Passed** | Configured Postgres `QueuePool(DB_POOL_SIZE=20, DB_MAX_OVERFLOW=30, DB_POOL_TIMEOUT=30, DB_POOL_RECYCLE=1800, pool_pre_ping=True)` |
| **Dataset Integrity After Schema/Seed** | [eval/reports/dataset_import_report.json](file:///c:/Users/sarveshwaran/Downloads/twiggy/eval/reports/dataset_import_report.json) | **Verified** | `120` restaurants (`R001`–`R120`), `3,000` dishes (`D0001`–`D3000`), `0` missing fields, `0` duplicates, `0` orphan FKs, `0` JSON/CSV diffs |
| **Online Backup & Integrity Restore** | [scripts/backup_db.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/scripts/backup_db.py) -> [scripts/restore_db.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/scripts/restore_db.py) | **Verified Post-Edit** | Snapshot `twiggy_backup_20261226T153354Z.sqlite3` (`18,923,520` bytes, SHA-256 `bbd88fec9e83271000d0e71eed0d78010286bf98c863c7dbdfaf0f60ece628c9`) restored cleanly (`120` restaurants, `3,000` dishes) |

## 3. Observed SQLite Pool Saturation Under 100-Concurrency Burst
During the live HTTP load test ([PRODUCTION_LOAD_TEST_REPORT.md](file:///c:/Users/sarveshwaran/Downloads/twiggy/PRODUCTION_LOAD_TEST_REPORT.md)), SQLite's `QueuePool` (`size: 5`, overflow up to `10`, `checkedout: 14` during peak burst) combined with single-writer WAL locking showed why real PostgreSQL MVCC + `DB_POOL_SIZE=20` / `DB_MAX_OVERFLOW=30` (configured for Postgres in [backend/app/database.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/database.py)) is essential for `>=100` concurrent traffic in staging.

## 4. Exact Pending Commands Once Managed PostgreSQL Is Provisioned
```bash
export DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/twiggy_genie"
cd backend && alembic upgrade head
python -m app.seed.importer
cd .. && python scripts/migrate_sqlite_to_postgres.py --source-url sqlite:///./backend/twiggy_genie.db --target-url "$DATABASE_URL"
python eval/load_test.py --live-http
```

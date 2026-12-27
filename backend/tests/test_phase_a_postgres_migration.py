from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import db_health_check, engine, pool_status
from app.main import app


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.migrate_sqlite_to_postgres import migrate_database  # noqa: E402


def test_alembic_postgresql_offline_ddl_compiles_cleanly():
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://twiggy:secret@localhost:5432/twiggy_genie",
    }
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    ddl = proc.stdout
    assert "CREATE TABLE restaurants" in ddl
    assert "CREATE TABLE dishes" in ddl
    assert "CREATE TABLE payment_webhook_events" in ddl
    assert "CREATE TABLE pilot_merchants" in ddl
    assert "CREATE TABLE pilot_orders" in ddl
    assert "JSONB" in ddl
    assert "ix_restaurants_city_open_rating" in ddl
    assert "ix_agent_events_sess_created" in ddl
    assert "ix_orders_user_placed" in ddl


def test_topological_database_migration_and_idempotency(tmp_path: Path):
    target_db = tmp_path / "pg_mirror_verify.db"
    target_url = f"sqlite:///{target_db.as_posix()}"
    source_url = str(engine.url)

    res1 = migrate_database(source_url=source_url, target_url=target_url)
    assert res1["parity_ok"] is True
    assert res1["source_integrity"]["restaurants"] == 120
    assert res1["target_integrity"]["restaurants"] == 120
    assert res1["target_integrity"]["dishes"] == 3000
    assert res1["target_integrity"]["orphan_dishes"] == 0

    # Second execution must be idempotent (0 new rows inserted)
    res2 = migrate_database(source_url=source_url, target_url=target_url)
    assert res2["parity_ok"] is True
    assert all(t["inserted"] == 0 for t in res2["tables"])


def test_pool_status_and_health_ready():
    info = pool_status()
    assert "dialect" in info and "pool_class" in info
    hc = db_health_check()
    assert hc["status"] == "ok"

    with TestClient(app) as client:
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200
        assert r.json()["status"] == "ready"
        assert r.json()["restaurants_seeded"] == 120

        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.json()["database"]["status"] == "ok"

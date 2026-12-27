from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import Base  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402


def _verify_integrity(conn) -> dict[str, Any]:
    r_count = conn.execute(select(func.count()).select_from(Restaurant)).scalar_one()
    d_count = conn.execute(select(func.count()).select_from(Dish)).scalar_one()
    orphan_dishes = conn.execute(
        text(
            "SELECT COUNT(*) FROM dishes d LEFT JOIN restaurants r ON d.restaurant_id = r.id WHERE r.id IS NULL"
        )
    ).scalar_one()
    r_ids = [row[0] for row in conn.execute(text("SELECT id FROM restaurants ORDER BY id")).fetchall()]
    d_ids = [row[0] for row in conn.execute(text("SELECT id FROM dishes ORDER BY id")).fetchall()]
    r_hash = hashlib.sha256(",".join(r_ids).encode("utf-8")).hexdigest()[:16]
    d_hash = hashlib.sha256(",".join(d_ids).encode("utf-8")).hexdigest()[:16]
    return {
        "restaurants": int(r_count),
        "dishes": int(d_count),
        "orphan_dishes": int(orphan_dishes),
        "restaurant_id_range": [r_ids[0], r_ids[-1]] if r_ids else [],
        "dish_id_range": [d_ids[0], d_ids[-1]] if d_ids else [],
        "restaurant_ids_sha256": r_hash,
        "dish_ids_sha256": d_hash,
    }


def migrate_database(
    source_url: str,
    target_url: str,
    batch_size: int = 500,
    dry_run: bool = False,
    verify_only: bool = False,
) -> dict[str, Any]:
    """Idempotently migrate SQLite data into PostgreSQL (or target SQLAlchemy DB) in topological FK order."""
    if source_url == target_url:
        raise ValueError("Source and target database URLs must differ.")

    src_engine = create_engine(source_url, future=True)
    with src_engine.connect() as s_conn:
        src_integrity = _verify_integrity(s_conn)

    if dry_run:
        table_report: list[dict[str, Any]] = []
        for table in Base.metadata.sorted_tables:
            with src_engine.connect() as s_conn:
                cnt = int(s_conn.execute(select(func.count()).select_from(table)).scalar_one())
            table_report.append({"table": table.name, "source_rows": cnt, "target_rows": None, "mode": "dry_run"})
        return {
            "source_url": source_url.split("@")[-1],
            "target_url": target_url.split("@")[-1],
            "dry_run": True,
            "verify_only": False,
            "tables_checked": len(table_report),
            "source_integrity": src_integrity,
            "target_integrity": None,
            "parity_ok": True,
            "tables": table_report,
        }

    try:
        dst_engine = create_engine(target_url, future=True)
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"Missing database driver ({exc.name}). Install backend/requirements.txt (`pip install psycopg[binary]`) before connecting to PostgreSQL."
        ) from exc

    if not verify_only:
        Base.metadata.create_all(bind=dst_engine)

    table_report = []
    dst_insp = inspect(dst_engine)

    for table in Base.metadata.sorted_tables:
        with src_engine.connect() as s_conn:
            src_rows = s_conn.execute(select(table)).mappings().all()

        if verify_only:
            dst_count = 0
            if dst_insp.has_table(table.name):
                with dst_engine.connect() as d_conn:
                    dst_count = int(d_conn.execute(select(func.count()).select_from(table)).scalar_one())
            table_report.append(
                {
                    "table": table.name,
                    "source_rows": len(src_rows),
                    "target_rows": dst_count,
                    "mode": "verify_only",
                }
            )
            continue

        # Clear existing target rows in reverse order ONLY per requested full refresh, or merge via PK lookup
        pk_cols = [c.name for c in table.primary_key.columns]
        inserted = 0
        updated = 0
        with Session(dst_engine) as d_sess:
            existing_pks: set[tuple[Any, ...]] = set()
            if pk_cols:
                pk_select = select(*(table.c[c] for c in pk_cols))
                existing_pks = {tuple(row) for row in d_sess.execute(pk_select).fetchall()}

            to_insert: list[dict[str, Any]] = []
            for row in src_rows:
                row_dict = dict(row)
                pk_tuple = tuple(row_dict[c] for c in pk_cols)
                if pk_tuple in existing_pks:
                    updated += 1
                    continue
                to_insert.append(row_dict)
                inserted += 1
                if len(to_insert) >= batch_size:
                    d_sess.execute(table.insert(), to_insert)
                    to_insert.clear()
            if to_insert:
                d_sess.execute(table.insert(), to_insert)
            d_sess.commit()

        with dst_engine.connect() as d_conn:
            dst_count = int(d_conn.execute(select(func.count()).select_from(table)).scalar_one())

        table_report.append(
            {
                "table": table.name,
                "source_rows": len(src_rows),
                "target_rows": dst_count,
                "inserted": inserted,
                "already_present": updated,
            }
        )

    dst_integrity = None
    if not dry_run and dst_insp.has_table("restaurants") and dst_insp.has_table("dishes"):
        with dst_engine.connect() as d_conn:
            dst_integrity = _verify_integrity(d_conn)

    parity_ok = True
    if dst_integrity is not None:
        parity_ok = (
            src_integrity["restaurants"] == dst_integrity["restaurants"] == 120
            and src_integrity["dishes"] == dst_integrity["dishes"] == 3000
            and dst_integrity["orphan_dishes"] == 0
            and src_integrity["restaurant_ids_sha256"] == dst_integrity["restaurant_ids_sha256"]
            and src_integrity["dish_ids_sha256"] == dst_integrity["dish_ids_sha256"]
        )

    return {
        "source_url": source_url.split("@")[-1],
        "target_url": target_url.split("@")[-1],
        "dry_run": dry_run,
        "verify_only": verify_only,
        "tables_checked": len(table_report),
        "source_integrity": src_integrity,
        "target_integrity": dst_integrity,
        "parity_ok": parity_ok,
        "tables": table_report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Twiggy Genie SQLite database into PostgreSQL cleanly.")
    parser.add_argument(
        "--source-url",
        default=f"sqlite:///{(BACKEND_DIR / 'twiggy_genie.db').as_posix()}",
        help="Source SQLAlchemy SQLite URL",
    )
    parser.add_argument(
        "--target-url",
        default=os.environ.get("TARGET_DATABASE_URL") or os.environ.get("DATABASE_URL", ""),
        help="Target PostgreSQL SQLAlchemy URL (postgresql+psycopg://...)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Inspect source tables without writing target")
    parser.add_argument("--verify-only", action="store_true", help="Compare source and target integrity counts")
    args = parser.parse_args()

    if not args.target_url or args.target_url.startswith("sqlite") and not (args.dry_run or args.verify_only or "mirror" in args.target_url):
        if not args.target_url:
            print(json.dumps({"error": "Provide --target-url or set DATABASE_URL/TARGET_DATABASE_URL to PostgreSQL."}, indent=2))
            sys.exit(2)

    try:
        out = migrate_database(
            source_url=args.source_url,
            target_url=args.target_url,
            dry_run=args.dry_run,
            verify_only=args.verify_only,
        )
        print(json.dumps(out, indent=2))
        if not out["parity_ok"] and not args.dry_run:
            sys.exit(1)
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        sys.exit(2)


if __name__ == "__main__":
    main()

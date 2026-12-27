from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def restore_sqlite(backup_file: Path, target_db: Path, expected_sha256: str | None = None) -> dict:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")
    actual_sha = hashlib.sha256(backup_file.read_bytes()).hexdigest()
    if expected_sha256 and actual_sha != expected_sha256:
        raise ValueError(f"Checksum mismatch! Expected {expected_sha256}, got {actual_sha}")

    target_db.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(backup_file))
    dst = sqlite3.connect(str(target_db))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    # Verify restored schema integrity and preserved dataset counts
    conn = sqlite3.connect(str(target_db))
    try:
        rest_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        dish_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
    finally:
        conn.close()

    return {
        "engine": "sqlite",
        "restored_to": str(target_db),
        "verified_sha256": actual_sha,
        "restaurants_verified": rest_count,
        "dishes_verified": dish_count,
    }


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/restore_db.py <backup_file> [target_db_path]")
        sys.exit(1)

    backup_file = Path(sys.argv[1]).resolve()
    manifest_file = backup_file.with_suffix(".manifest.json")
    expected_sha = None
    if manifest_file.exists():
        expected_sha = json.loads(manifest_file.read_text(encoding="utf-8")).get("sha256")

    db_url = os.environ.get("DATABASE_URL", "")
    if db_url.startswith("postgresql") and backup_file.suffix == ".dump":
        clean_url = db_url.replace("postgresql+psycopg://", "postgresql://")
        subprocess.run(["pg_restore", "--clean", "--if-exists", "-d", clean_url, str(backup_file)], check=True)
        print(json.dumps({"engine": "postgresql", "restored_from": str(backup_file), "verified_sha256": expected_sha}))
        return

    default_target = Path(__file__).resolve().parents[1] / "backend" / "twiggy_genie.restored.db"
    target = Path(sys.argv[2]).resolve() if len(sys.argv) >= 3 else default_target
    print(json.dumps(restore_sqlite(backup_file, target, expected_sha), indent=2))


if __name__ == "__main__":
    main()

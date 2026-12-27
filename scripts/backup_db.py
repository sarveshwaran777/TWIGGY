from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
BACKUP_DIR = ROOT_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def backup_sqlite(db_path: Path, out_dir: Path = BACKUP_DIR) -> dict:
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite database not found at {db_path}")
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_file = out_dir / f"twiggy_backup_{ts}.sqlite3"

    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(out_file))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    digest = hashlib.sha256(out_file.read_bytes()).hexdigest()
    meta = {
        "engine": "sqlite",
        "source": str(db_path),
        "backup_file": str(out_file),
        "size_bytes": out_file.stat().st_size,
        "sha256": digest,
        "created_at": ts,
    }
    manifest = out_file.with_suffix(".manifest.json")
    manifest.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def backup_postgres(database_url: str, out_dir: Path = BACKUP_DIR) -> dict:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_file = out_dir / f"twiggy_pg_{ts}.dump"
    clean_url = database_url.replace("postgresql+psycopg://", "postgresql://")
    subprocess.run(["pg_dump", "--format=custom", "--file", str(out_file), clean_url], check=True)
    digest = hashlib.sha256(out_file.read_bytes()).hexdigest()
    meta = {
        "engine": "postgresql",
        "backup_file": str(out_file),
        "size_bytes": out_file.stat().st_size,
        "sha256": digest,
        "created_at": ts,
    }
    out_file.with_suffix(".manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    db_url = os.environ.get("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'twiggy_genie.db'}")
    if db_url.startswith("sqlite:///"):
        raw = db_url.replace("sqlite:///", "", 1)
        p = Path(raw) if Path(raw).is_absolute() else (BACKEND_DIR / raw).resolve()
        result = backup_sqlite(p)
    elif db_url.startswith("postgresql"):
        result = backup_postgres(db_url)
    else:
        raise ValueError(f"Unsupported DATABASE_URL scheme for backup: {db_url}")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

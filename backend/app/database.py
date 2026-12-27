from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def _build_engine():
    if settings.is_sqlite:
        kwargs: dict[str, Any] = {
            "connect_args": {"check_same_thread": False, "timeout": 30},
            "pool_pre_ping": True,
            "future": True,
        }
        if ":memory:" not in settings.DATABASE_URL:
            kwargs.update(
                {
                    "pool_size": settings.DB_POOL_SIZE,
                    "max_overflow": settings.DB_MAX_OVERFLOW,
                    "pool_timeout": settings.DB_POOL_TIMEOUT,
                    "pool_recycle": settings.DB_POOL_RECYCLE,
                }
            )
        eng = create_engine(settings.DATABASE_URL, **kwargs)

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA cache_size=-32000")
            cursor.execute("PRAGMA temp_store=MEMORY")
            cursor.close()

        return eng

    # PostgreSQL production QueuePool configuration
    return create_engine(
        settings.DATABASE_URL,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        future=True,
    )


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
_sqlite_write_lock = threading.RLock()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a clean SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def locked_transaction(db: Session):
    """Acquire serialized write transaction lock (in-process lock on SQLite, FOR UPDATE on Postgres)."""
    if settings.is_sqlite:
        with _sqlite_write_lock:
            yield db
    else:
        yield db


def pool_status() -> dict[str, Any]:
    """Inspect real SQLAlchemy pool metrics."""
    pool = engine.pool
    info: dict[str, Any] = {
        "dialect": engine.dialect.name,
        "pool_class": type(pool).__name__,
    }
    for attr in ("size", "checkedin", "checkedout", "overflow"):
        fn = getattr(pool, attr, None)
        if callable(fn):
            try:
                info[attr] = fn()
            except Exception:
                pass
    return info


def db_health_check() -> dict[str, Any]:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", **pool_status()}
    except Exception as exc:
        return {"status": "error", "dialect": engine.dialect.name, "detail": str(exc)}

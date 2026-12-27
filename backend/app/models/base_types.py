from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import JSON, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base declarative class for all Twiggy Genie ORM models."""


JSONBCompat = JSON().with_variant(postgresql.JSONB(astext_type=Text()), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())

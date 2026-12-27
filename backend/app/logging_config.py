from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any


correlation_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")

SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]+", re.IGNORECASE),
    re.compile(r"(password[\"']?\s*[:=]\s*[\"']?)[^\"',\s\}]+", re.IGNORECASE),
    re.compile(r"(token[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9\-_\.=]{8,}", re.IGNORECASE),
    re.compile(r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9\-_\.=]{8,}", re.IGNORECASE),
    re.compile(r"((?:card_number|pan|cvv)[\"']?\s*[:=]\s*[\"']?)[0-9\-]+", re.IGNORECASE),
    re.compile(r"((?:stripe-signature|x-razorpay-signature|x-twiggy-signature)[\"']?\s*[:=]\s*[\"']?)[^\"',\s\}]+", re.IGNORECASE),
    re.compile(r"(sk_(?:test|live)_[A-Za-z0-9]+)", re.IGNORECASE),
    re.compile(r"(whsec_[A-Za-z0-9]+)", re.IGNORECASE),
]


def redact_sensitive(text: str) -> str:
    """Mask bearer tokens, passwords, payment secrets, and API keys from log strings."""
    result = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups >= 1 and pattern.pattern.startswith("(sk_") or pattern.pattern.startswith("(whsec_"):
            result = pattern.sub("[REDACTED_SECRET]", result)
        else:
            result = pattern.sub(r"\1[REDACTED]", result)
    return result


def redact_dict(payload: Any) -> Any:
    """Recursively mask secret keys in structured objects before persisting or logging."""
    sensitive_keys = {
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "bearer",
        "api_key",
        "secret",
        "signature_hmac",
        "stripe-signature",
        "x-razorpay-signature",
        "x-twiggy-signature",
        "card_number",
        "cvv",
        "pan",
    }
    if isinstance(payload, dict):
        clean: dict[str, Any] = {}
        for k, v in payload.items():
            if str(k).lower() in sensitive_keys:
                clean[k] = "[REDACTED]"
            else:
                clean[k] = redact_dict(v)
        return clean
    if isinstance(payload, list):
        return [redact_dict(item) for item in payload]
    if isinstance(payload, str):
        return redact_sensitive(payload)
    return payload


class JsonFormatter(logging.Formatter):
    """Structured JSON formatter with correlation IDs and secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get(),
            "message": redact_sensitive(record.getMessage()),
        }
        if record.exc_info:
            log_entry["exc"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(log_entry, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.handlers.clear()
    root.addHandler(handler)

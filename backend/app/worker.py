from __future__ import annotations

import asyncio
import logging
import signal
from datetime import datetime, timezone

from app.cache import cache_bus
from app.config import settings
from app.database import SessionLocal
from app.logging_config import configure_logging
from app.models.commerce import OrderConfirmation
from app.services.simulator import simulate_tick


logger = logging.getLogger(__name__)


async def cleanup_expired_unconsumed_confirmations() -> int:
    """Purge old unconsumed confirmations past retention window (never deletes audit history)."""
    db = SessionLocal()
    try:
        cutoff = datetime.now(timezone.utc)
        rows = (
            db.query(OrderConfirmation)
            .filter(OrderConfirmation.consumed_at.is_(None), OrderConfirmation.expires_at < cutoff)
            .limit(100)
            .all()
        )
        # Keep recent unconsumed rows for expiry diagnostics; prune only older than retention hours
        retention_sec = max(3600, settings.UNCONSUMED_CONFIRMATION_RETENTION_HOURS * 3600)
        removed = 0
        for row in rows:
            exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
            if (cutoff - exp).total_seconds() > retention_sec:
                db.delete(row)
                removed += 1
        if removed:
            db.commit()
        return removed
    finally:
        db.close()


async def run_worker_loop() -> None:
    """Dedicated background worker coordinating simulator ticks and periodic maintenance via Redis lock."""
    configure_logging(settings.LOG_LEVEL)
    settings.validate_runtime_secrets()
    await cache_bus.init()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, sig_name):
            try:
                loop.add_signal_handler(getattr(signal, sig_name), stop_event.set)
            except NotImplementedError:
                pass

    logger.info("Twiggy Genie background worker started (cache_mode=%s)", cache_bus.mode())
    tick_count = 0
    try:
        while not stop_event.is_set():
            tick_count += 1
            if settings.SIMULATOR_ENABLED:
                await simulate_tick()
            if tick_count % 15 == 0:
                await cleanup_expired_unconsumed_confirmations()
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=settings.SIMULATOR_TICK_SECONDS)
            except asyncio.TimeoutError:
                pass
    finally:
        await cache_bus.close()
        logger.info("Twiggy Genie background worker stopped.")


if __name__ == "__main__":
    asyncio.run(run_worker_loop())

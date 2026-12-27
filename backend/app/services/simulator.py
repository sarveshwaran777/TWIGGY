from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.cache import cache_bus
from app.config import settings
from app.database import SessionLocal
from app.models.commerce import Order, OrderEvent
from app.services.order_service import LIFECYCLE_STAGES


logger = logging.getLogger(__name__)


NEXT_STATUS: dict[str, tuple[str, str]] = {
    "PLACED": ("ACCEPTED", "Restaurant accepted the order."),
    "ACCEPTED": ("PREPARING", "Kitchen started preparing your dishes."),
    "PREPARING": ("OUT_FOR_DELIVERY", "Delivery partner picked up your order."),
    "OUT_FOR_DELIVERY": ("DELIVERED", "Order delivered safely."),
}


async def simulate_tick() -> int:
    """Advance eligible active orders by one lifecycle stage under a short distributed coordination lock."""
    lock_token = cache_bus.acquire_lock_sync("lock:simulator_tick", ttl_ms=3500)
    if not lock_token:
        return 0
    advanced = 0
    db = SessionLocal()
    try:
        active_orders = (
            db.query(Order)
            .filter(Order.status.in_(list(NEXT_STATUS.keys())))
            .all()
        )
        now = datetime.now(timezone.utc)
        for order in active_orders:
            updated = order.updated_at
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            if (now - updated).total_seconds() < settings.SIMULATOR_TICK_SECONDS:
                continue
            next_status, msg = NEXT_STATUS[order.status]
            prev = order.status
            order.status = next_status
            db.add(
                OrderEvent(
                    order_id=order.id,
                    from_status=prev,
                    to_status=next_status,
                    actor="simulator",
                    message=msg,
                    metadata_json={"stages": LIFECYCLE_STAGES},
                )
            )
            db.commit()
            advanced += 1
            await cache_bus.publish_event(
                f"order:{order.id}",
                {
                    "type": "order_status",
                    "order_id": order.id,
                    "from_status": prev,
                    "to_status": next_status,
                    "message": msg,
                },
            )
    except Exception as exc:
        logger.warning("Order simulator tick error: %s", exc)
    finally:
        db.close()
        cache_bus.release_lock_sync("lock:simulator_tick", lock_token)
    return advanced


class OrderSimulatorWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_event: asyncio.Event | None = None

    def start(self) -> None:
        if not settings.SIMULATOR_ENABLED or self._task is not None:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is None:
            return
        if self._stop_event is not None:
            self._stop_event.set()
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        self._stop_event = None

    async def _loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            await simulate_tick()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=settings.SIMULATOR_TICK_SECONDS)
            except asyncio.TimeoutError:
                continue


simulator_worker = OrderSimulatorWorker()

from __future__ import annotations

import math
import threading
from collections import Counter, deque
from datetime import datetime, timezone
from typing import Any


class MetricsRegistry:
    """In-process thread-safe observability metrics collector (real measured telemetry)."""

    def __init__(self, max_samples: int = 5000) -> None:
        self._lock = threading.Lock()
        self._started_at = datetime.now(timezone.utc)
        self._latencies_ms: deque[float] = deque(maxlen=max_samples)
        self._request_count = 0
        self._error_5xx_count = 0
        self._error_4xx_count = 0
        self._rate_limit_blocks = 0
        self._payment_failures = 0
        self._order_failures = 0
        self._agent_failures = 0
        self._overload_rejections = 0
        self._status_codes: Counter[int] = Counter()
        self._route_counts: Counter[str] = Counter()

    def record_request(self, method: str, path: str, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self._request_count += 1
            self._status_codes[status_code] += 1
            self._route_counts[f"{method} {path}"] += 1
            self._latencies_ms.append(round(latency_ms, 2))
            if status_code >= 500:
                self._error_5xx_count += 1
            elif status_code >= 400:
                self._error_4xx_count += 1
            if status_code == 429:
                self._rate_limit_blocks += 1

    def inc_payment_failure(self) -> None:
        with self._lock:
            self._payment_failures += 1

    def inc_order_failure(self) -> None:
        with self._lock:
            self._order_failures += 1

    def inc_agent_failure(self) -> None:
        with self._lock:
            self._agent_failures += 1

    def inc_overload_rejection(self) -> None:
        with self._lock:
            self._overload_rejections += 1

    def _percentile(self, sorted_vals: list[float], p: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = min(len(sorted_vals) - 1, max(0, math.ceil((p / 100.0) * len(sorted_vals)) - 1))
        return round(sorted_vals[idx], 2)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            samples = sorted(self._latencies_ms)
            uptime_sec = max(1, int((datetime.now(timezone.utc) - self._started_at).total_seconds()))
            error_rate = round(
                ((self._error_5xx_count + self._error_4xx_count) / max(1, self._request_count)) * 100.0, 2
            )
            server_error_rate = round((self._error_5xx_count / max(1, self._request_count)) * 100.0, 2)
            return {
                "uptime_seconds": uptime_sec,
                "request_volume": self._request_count,
                "error_4xx_count": self._error_4xx_count,
                "error_5xx_count": self._error_5xx_count,
                "error_rate_percent": error_rate,
                "server_error_rate_percent": server_error_rate,
                "rate_limit_blocks": self._rate_limit_blocks,
                "payment_failures": self._payment_failures,
                "order_failures": self._order_failures,
                "agent_failures": self._agent_failures,
                "overload_rejections": self._overload_rejections,
                "latency_ms": {
                    "samples": len(samples),
                    "p50": self._percentile(samples, 50),
                    "p95": self._percentile(samples, 95),
                    "p99": self._percentile(samples, 99),
                },
                "top_routes": dict(self._route_counts.most_common(12)),
                "status_codes": {str(k): v for k, v in self._status_codes.items()},
            }


metrics_registry = MetricsRegistry()

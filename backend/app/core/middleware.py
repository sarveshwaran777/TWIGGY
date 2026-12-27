from __future__ import annotations

import threading
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.core.observability import metrics_registry
from app.core.rate_limit import rate_limiter
from app.logging_config import correlation_id_ctx


_inflight_lock = threading.Lock()
_inflight_requests = 0


class ProductionSecurityAndObservabilityMiddleware(BaseHTTPMiddleware):
    """Attaches correlation IDs, backpressure caps, security headers, rate limiting, and latency metrics."""

    async def dispatch(self, request: Request, call_next):
        global _inflight_requests
        corr_id = request.headers.get("x-correlation-id") or f"req_{uuid.uuid4().hex[:16]}"
        token_ctx = correlation_id_ctx.set(corr_id)
        t0 = time.perf_counter()

        path = request.url.path
        is_health = path in {
            "/api/health",
            "/api/health/live",
            "/api/health/ready",
            "/api/v1/health",
            "/api/v1/health/live",
            "/api/v1/health/ready",
        }
        client_ip = request.client.host if request.client else "unknown"
        auth_header = request.headers.get("authorization", "")
        actor_key = auth_header[-16:] if auth_header else client_ip

        # Backpressure check before consuming database pool or worker slots
        max_inflight = settings.MAX_IN_FLIGHT_REQUESTS
        acquired = False
        if not is_health and max_inflight > 0:
            with _inflight_lock:
                if _inflight_requests >= max_inflight:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    metrics_registry.inc_overload_rejection()
                    metrics_registry.record_request(request.method, path, 503, elapsed_ms)
                    correlation_id_ctx.reset(token_ctx)
                    return JSONResponse(
                        status_code=503,
                        content={
                            "detail": "Service temporarily overloaded — backpressure active. Please retry shortly.",
                            "retry_after": 1,
                            "correlation_id": corr_id,
                        },
                        headers={
                            "Retry-After": "1",
                            "X-Correlation-ID": corr_id,
                            "X-Content-Type-Options": "nosniff",
                            "X-Frame-Options": "DENY",
                            "Referrer-Policy": "strict-origin-when-cross-origin",
                        },
                    )
                _inflight_requests += 1
                acquired = True

        # Rate-limit key buckets
        is_auth_route = path.startswith("/api/auth") or path.startswith("/api/v1/auth") or path.startswith("/api/eval") or path.startswith("/api/v1/eval")
        default_limit = settings.AUTH_RATE_LIMIT_PER_MINUTE if is_auth_route else settings.RATE_LIMIT_PER_MINUTE

        if not is_health:
            bucket = f"{'auth' if is_auth_route else 'api'}:{actor_key}"
            allowed, remaining, retry_after = rate_limiter.check(bucket, limit=default_limit, window_seconds=60)
            if not allowed:
                if acquired:
                    with _inflight_lock:
                        _inflight_requests = max(0, _inflight_requests - 1)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                metrics_registry.record_request(request.method, path, 429, elapsed_ms)
                correlation_id_ctx.reset(token_ctx)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Slow down and retry.", "correlation_id": corr_id},
                    headers={
                        "Retry-After": str(retry_after),
                        "X-RateLimit-Remaining": "0",
                        "X-Correlation-ID": corr_id,
                    },
                )
        else:
            remaining = default_limit

        try:
            response = await call_next(request)
        finally:
            if acquired:
                with _inflight_lock:
                    _inflight_requests = max(0, _inflight_requests - 1)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            correlation_id_ctx.reset(token_ctx)

        metrics_registry.record_request(request.method, path, response.status_code, elapsed_ms)

        response.headers["X-Correlation-ID"] = corr_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        if is_auth_route or "/orders" in path or "/payments" in path:
            response.headers["Cache-Control"] = "no-store"
        return response

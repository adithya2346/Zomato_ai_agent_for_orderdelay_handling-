"""Cross-cutting HTTP middleware for API hardening and observability (Phase 9.9).

Three independent concerns are handled here, each configurable from ``Settings``:

* :class:`RequestContextMiddleware` - assigns or propagates a correlation id and
  emits a structured access-log line (method, path, status, latency, client).
* :class:`RequestBodySizeLimitMiddleware` - rejects oversized request bodies with
  ``413`` before they are buffered by the application.
* :class:`RateLimitMiddleware` - fixed-window per-client throttling, with a stricter
  bucket for credential endpoints to blunt login brute-force attempts.

The rate limiter is intentionally in-process. Zomato OrderPulse runs a single API
worker by default (see ``WEB_CONCURRENCY``), so a shared store would add an external
dependency for no benefit; the single-instance limitation is documented in the README.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.core.logging import request_id_var

access_logger = logging.getLogger("app.access")

RequestHandler = Callable[[Request], Awaitable[Response]]


class RateLimiter:
    """Thread-safe fixed-window counter keyed by an opaque client bucket."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self._limit = limit
        self._window = window_seconds
        self._lock = Lock()
        self._hits: dict[str, tuple[float, int]] = {}

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Record a hit for ``key`` and return ``(allowed, retry_after_seconds)``."""
        current = time.monotonic() if now is None else now
        with self._lock:
            window_start, count = self._hits.get(key, (current, 0))
            if current - window_start >= self._window:
                window_start, count = current, 0
            count += 1
            self._hits[key] = (window_start, count)
            if len(self._hits) > 10_000:  # bound memory on a long-lived process
                self._hits = {
                    k: v for k, v in self._hits.items() if current - v[0] < self._window
                }
            allowed = count <= self._limit
            retry_after = max(1, int(self._window - (current - window_start)) + 1)
            return allowed, retry_after


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a correlation id and emit a structured access log per request."""

    def __init__(self, app: ASGIApp, *, header_name: str = "X-Request-ID") -> None:
        super().__init__(app)
        self._header = header_name

    async def dispatch(self, request: Request, call_next: RequestHandler) -> Response:
        incoming = request.headers.get(self._header, "").strip()
        request_id = incoming or uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[self._header] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            access_logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": status_code,
                        "duration_ms": duration_ms,
                        "client": request.client.host if request.client else "unknown",
                    }
                )
            )
            request_id_var.reset(token)


class RequestBodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests whose declared body exceeds the configured ceiling."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        super().__init__(app)
        self._max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next: RequestHandler) -> Response:
        if self._max_bytes > 0:
            declared = request.headers.get("content-length")
            if declared is not None:
                try:
                    too_large = int(declared) > self._max_bytes
                except ValueError:
                    too_large = False
                if too_large:
                    return JSONResponse(
                        status_code=413, content={"detail": "Request body too large"}
                    )
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window per-client rate limiting with a stricter credential bucket."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        general_per_minute: int,
        auth_per_minute: int,
        auth_paths: tuple[str, ...] = ("/auth/login",),
        window_seconds: float = 60.0,
        enabled: bool = True,
    ) -> None:
        super().__init__(app)
        self._enabled = enabled
        self._auth_paths = tuple(auth_paths)
        self._general = RateLimiter(general_per_minute, window_seconds)
        self._auth = RateLimiter(auth_per_minute, window_seconds)

    def _is_auth_path(self, path: str) -> bool:
        return any(path.endswith(suffix) for suffix in self._auth_paths)

    async def dispatch(self, request: Request, call_next: RequestHandler) -> Response:
        if not self._enabled:
            return await call_next(request)

        is_auth = self._is_auth_path(request.url.path)
        limiter = self._auth if is_auth else self._general
        client = request.client.host if request.client else "unknown"
        bucket = f"{'auth' if is_auth else 'api'}:{client}"
        allowed, retry_after = limiter.check(bucket)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests"},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)


__all__ = [
    "RateLimitMiddleware",
    "RateLimiter",
    "RequestBodySizeLimitMiddleware",
    "RequestContextMiddleware",
]

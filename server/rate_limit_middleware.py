"""Lightweight per-IP rate limit (single-process). Enable with ``API_RATE_LIMIT_PER_MINUTE`` > 0."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_BUCKETS: dict[str, deque[float]] = {}


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


class InMemoryRateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, per_minute: int) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._per_minute = max(1, int(per_minute))

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if path in ("/health", "/openapi.json"):
            return await call_next(request)

        now = time.monotonic()
        window = 60.0
        ip = _client_ip(request)
        dq = _BUCKETS.setdefault(ip, deque())
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= self._per_minute:
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
        dq.append(now)
        return await call_next(request)

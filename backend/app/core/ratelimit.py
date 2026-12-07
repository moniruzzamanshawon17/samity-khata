"""A small sliding-window rate limiter, used as a FastAPI dependency.

    @router.post("/login", dependencies=[Depends(RateLimit("login", 5, 60))])

Counts live in this process's memory, which is right for one Render instance.
With several instances behind a load balancer, move the counters to Redis
(same interface: hit(key) -> seconds to wait or 0).
"""

import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import TooManyRequestsError


class SlidingWindow:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window: float) -> int:
        """Record a hit. Returns 0 if allowed, else whole seconds until the next is."""
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            return max(1, int(hits[0] + window - now) + 1)
        hits.append(now)
        return 0

    def reset(self) -> None:
        self._hits.clear()


window = SlidingWindow()


def client_ip(request: Request) -> str:
    # Render (and most proxies) put the real client first in X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RateLimit:
    """Allow `limit` requests per `seconds` per client IP for one named action."""

    def __init__(self, name: str, limit: int, seconds: float) -> None:
        self.name, self.limit, self.seconds = name, limit, seconds

    async def __call__(self, request: Request) -> None:
        check(f"{self.name}:ip:{client_ip(request)}", self.limit, self.seconds)


def check(key: str, limit: int, seconds: float) -> None:
    """Raise 429 with Retry-After if `key` has used up its limit."""
    if not get_settings().RATE_LIMIT_ENABLED:
        return
    wait = window.hit(key, limit, seconds)
    if wait:
        raise TooManyRequestsError(
            f"Too many attempts; try again in {wait} seconds",
            extra_headers={"Retry-After": str(wait)},
        )

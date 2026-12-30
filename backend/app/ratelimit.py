"""Sliding-window limit per IP address, kept in memory."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from . import config
from .errors import UserError


class RateLimiter:
    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self.hits) > 10_000:
                self._forget(now)
            q = self.hits[key]
            while q and q[0] < now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                minutes = max(1, round((q[0] + self.window - now) / 60))
                raise UserError("rate_limited", "You have reached the limit for now.",
                                f"Try again in about {minutes} minute{'s' if minutes != 1 else ''}.", 429)
            q.append(now)

    def _forget(self, now: float) -> None:
        for k in [k for k, q in self.hits.items() if not q or q[-1] < now - self.window]:
            del self.hits[k]

    def forget(self) -> None:
        """Drop addresses with no recent activity."""
        with self.lock:
            self._forget(time.monotonic())


def client_ip(request) -> str:
    peer = request.client.host if request.client else "unknown"
    hops = config.TRUSTED_PROXY_HOPS
    if hops > 0:
        # Each proxy appends the address it saw, so count from the right.
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return peer


limiter = RateLimiter(config.RATE_LIMIT_REQUESTS, config.RATE_LIMIT_WINDOW)

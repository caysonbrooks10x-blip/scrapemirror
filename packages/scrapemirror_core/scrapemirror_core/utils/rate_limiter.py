"""Rate limiter — token bucket algorithm for request throttling."""
from __future__ import annotations

import asyncio
import time
import logging
from typing import Optional

log = logging.getLogger(__name__)


class RateLimiter:
    """
    Token bucket rate limiter for controlling request frequency.
    Used to respect target websites' rate limits.
    """

    def __init__(self, requests_per_second: float = 1.0, burst_size: Optional[int] = None):
        self.rate = requests_per_second
        self.burst_size = burst_size or int(requests_per_second * 2)
        self._tokens = float(self.burst_size)
        self._last_update = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: int = 1) -> None:
        """Acquire tokens, waiting if necessary."""
        async with self._lock:
            while True:
                now = time.monotonic()
                elapsed = now - self._last_update
                self._tokens = min(
                    self.burst_size,
                    self._tokens + elapsed * self.rate,
                )
                self._last_update = now

                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return

                wait_time = (tokens - self._tokens) / self.rate
                await asyncio.sleep(wait_time)

    async def __aenter__(self):
        await self.acquire()
        return self

    async def __aexit__(self, *args):
        pass

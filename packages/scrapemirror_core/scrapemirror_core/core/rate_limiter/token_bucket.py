"""Token bucket rate limiter — supports per-domain and shared buckets."""
from __future__ import annotations

import threading
import time
from typing import Optional
from dataclasses import dataclass
from urllib.parse import urlparse
import logging

log = logging.getLogger(__name__)


@dataclass
class BucketConfig:
    requests_per_second: float = 1.0
    burst_size: int = 5


class TokenBucket:
    """Token bucket rate limiter — tokens replenish at requests_per_second rate."""

    def __init__(self, requests_per_second: float = 1.0, burst_size: int = 5):
        self.rate = requests_per_second
        self.burst_size = burst_size
        self._tokens = float(burst_size)
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self.burst_size, self._tokens + elapsed * self.rate)
        self._last_refill = now

    def acquire(self, blocking: bool = True, timeout: Optional[float] = None) -> bool:
        deadline = time.monotonic() + timeout if timeout else None
        with self._lock:
            while True:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return True
                if not blocking:
                    return False
                if deadline and time.monotonic() >= deadline:
                    return False
                wait_time = (1.0 - self._tokens) / self.rate
                if deadline:
                    wait_time = min(wait_time, deadline - time.monotonic())
                time.sleep(max(0.001, wait_time))


class MultiDomainRateLimiter:
    """Per-domain rate limiter with shared global bucket."""

    SITE_LIMITS = {
        "twitter.com": BucketConfig(requests_per_second=0.5, burst_size=2),
        "x.com": BucketConfig(requests_per_second=0.5, burst_size=2),
        "reddit.com": BucketConfig(requests_per_second=1.0, burst_size=5),
        "amazon.com": BucketConfig(requests_per_second=0.2, burst_size=1),
        "github.com": BucketConfig(requests_per_second=1.0, burst_size=10),
        "linkedin.com": BucketConfig(requests_per_second=0.2, burst_size=2),
    }

    def __init__(self, global_rps: float = 5.0, global_burst: int = 10):
        self.global_bucket = TokenBucket(requests_per_second=global_rps, burst_size=global_burst)
        self._domain_buckets: dict[str, TokenBucket] = {}
        self._lock = threading.Lock()
        self._custom_limits: dict[str, BucketConfig] = {}

    def _get_bucket(self, domain: str) -> TokenBucket:
        if domain not in self._domain_buckets:
            config = self._custom_limits.get(domain) or \
                     self.SITE_LIMITS.get(domain) or \
                     BucketConfig(requests_per_second=1.0, burst_size=5)
            self._domain_buckets[domain] = TokenBucket(
                requests_per_second=config.requests_per_second,
                burst_size=config.burst_size,
            )
        return self._domain_buckets[domain]

    def acquire(self, url: str, blocking: bool = True,
                timeout: Optional[float] = None) -> bool:
        domain = urlparse(url).netloc
        if not domain:
            return True
        with self._lock:
            domain_bucket = self._get_bucket(domain)
        if not domain_bucket.acquire(blocking=blocking, timeout=timeout):
            return False
        return self.global_bucket.acquire(blocking=blocking, timeout=timeout)

    def set_limit(self, domain: str, config: BucketConfig) -> None:
        with self._lock:
            self._custom_limits[domain] = config
            self._domain_buckets[domain] = TokenBucket(
                requests_per_second=config.requests_per_second,
                burst_size=config.burst_size,
            )

    def get_stats(self) -> dict:
        with self._lock:
            return {
                domain: {"rate": b.rate, "burst": b.burst_size}
                for domain, b in self._domain_buckets.items()
            }

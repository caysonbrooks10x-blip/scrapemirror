"""Proxy pool — internal pool with health tracking, weighted selection, and failover."""
from __future__ import annotations

import asyncio
import time
import logging
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

log = logging.getLogger(__name__)


class ProxyProviderType(str, Enum):
    STATIC = "static"
    FREE_SCRAPED = "free_scraped"
    RESIDENTIAL = "residential"
    DATACENTER = "datacenter"


@dataclass
class ProxyHealth:
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    total_successes: int = 0
    total_failures: int = 0
    avg_latency_ms: float = 0.0
    last_success: Optional[float] = None
    last_failure: Optional[float] = None

    @property
    def is_healthy(self) -> bool:
        return self.consecutive_failures < 3

    @property
    def health_score(self) -> float:
        """0.0 (dead) to 1.0 (perfect)."""
        if self.consecutive_failures >= 3:
            return 0.0
        total = self.total_successes + self.total_failures
        if total == 0:
            return 0.5  # Unknown = neutral
        success_rate = self.total_successes / total
        latency_score = max(0, 1.0 - (self.avg_latency_ms / 10000))  # Penalty if >10s
        return (success_rate * 0.7) + (latency_score * 0.3)


@dataclass
class ProxyConfig:
    url: str
    provider: ProxyProviderType = ProxyProviderType.STATIC
    weight: float = 1.0
    country: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    max_requests_per_minute: Optional[int] = None


class ProxyPool:
    """
    Internal proxy pool with health tracking and weighted random selection.
    Tracks success/failure per proxy and adjusts selection probability.
    """

    def __init__(self):
        self._proxies: dict[str, ProxyConfig] = {}
        self._health: dict[str, ProxyHealth] = {}
        self._lock = asyncio.Lock()
        self._last_selected: dict[str, float] = {}

    def add(self, config: ProxyConfig) -> None:
        """Add a proxy to the pool."""
        if config.url in self._proxies:
            return
        self._proxies[config.url] = config
        self._health[config.url] = ProxyHealth()

    def remove(self, url: str) -> bool:
        """Remove a proxy from the pool."""
        return bool(self._proxies.pop(url, None))

    def get(
        self,
        country: Optional[str] = None,
        provider: Optional[ProxyProviderType] = None,
    ) -> Optional[ProxyConfig]:
        """
        Get a healthy proxy using weighted random selection.
        Optionally filter by country or provider.
        """
        candidates = [
            (url, cfg) for url, cfg in self._proxies.items()
            if self._health[url].is_healthy
            and (country is None or cfg.country == country)
            and (provider is None or cfg.provider == provider)
        ]
        if not candidates:
            # Fallback: any healthy proxy
            candidates = [
                (url, cfg) for url, cfg in self._proxies.items()
                if self._health[url].is_healthy
            ]

        if not candidates:
            return None

        # Weighted random selection
        total_weight = sum(cfg.weight * self._health[url].health_score for _, cfg in candidates)
        if total_weight <= 0:
            return random.choice([cfg for _, cfg in candidates])

        r = random.uniform(0, total_weight)
        cum = 0.0
        for url, cfg in candidates:
            score = cfg.weight * self._health[url].health_score
            cum += score
            if r <= cum:
                self._last_selected[url] = time.time()
                return cfg

        self._last_selected[candidates[-1][0]] = time.time()
        return candidates[-1][1]

    def record_success(self, url: str, latency_ms: Optional[float] = None) -> None:
        """Record a successful request through a proxy."""
        if url not in self._health:
            return
        h = self._health[url]
        h.consecutive_successes += 1
        h.consecutive_failures = 0
        h.total_successes += 1
        h.last_success = time.time()
        if latency_ms is not None:
            n = h.total_successes
            h.avg_latency_ms = (h.avg_latency_ms * (n - 1) + latency_ms) / n
        elif h.avg_latency_ms == 0:
            h.avg_latency_ms = 200.0

    def record_failure(self, url: str) -> None:
        """Record a failed request through a proxy."""
        if url not in self._health:
            return
        h = self._health[url]
        h.consecutive_failures += 1
        h.consecutive_successes = 0
        h.total_failures += 1
        h.last_failure = time.time()
        if h.consecutive_failures >= 3:
            log.warning(f"proxy_pool: {url} marked unhealthy after {h.consecutive_failures} failures")

    def get_stats(self) -> dict:
        """Return pool statistics."""
        healthy = sum(1 for h in self._health.values() if h.is_healthy)
        return {
            "total": len(self._proxies),
            "healthy": healthy,
            "unhealthy": len(self._proxies) - healthy,
            "total_successes": sum(h.total_successes for h in self._health.values()),
            "total_failures": sum(h.total_failures for h in self._health.values()),
        }

    def __len__(self) -> int:
        return len(self._proxies)

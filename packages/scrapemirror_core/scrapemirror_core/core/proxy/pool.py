"""Proxy pool with health tracking, weighted selection, and auto-rotation."""
from __future__ import annotations

import threading
import time
import random
from typing import Optional
from dataclasses import dataclass, field
from enum import Enum


class ProxyProviderType(str, Enum):
    SCRAPER_API = "scraper_api"
    BRIGHT_DATA = "bright_data"
    SMARTPROXY = "smartproxy"
    OXYLABS = "oxylabs"
    STATIC = "static"


@dataclass
class ProxyConfig:
    url: str
    provider: ProxyProviderType = ProxyProviderType.STATIC
    country: Optional[str] = None
    city: Optional[str] = None
    isp: Optional[str] = None
    asn: Optional[str] = None
    session_sticky: bool = False
    premium: bool = False
    weight: float = 1.0
    tags: dict[str, str] = field(default_factory=dict)


@dataclass
class ProxyStats:
    url: str
    successes: int = 0
    failures: int = 0
    last_success: Optional[float] = None
    last_failure: Optional[float] = None
    last_attempt: Optional[float] = None
    avg_latency_ms: float = 0.0
    consecutive_failures: int = 0
    is_healthy: bool = True
    cooldown_until: Optional[float] = None

    @property
    def success_rate(self) -> float:
        total = self.successes + self.failures
        return self.successes / total if total > 0 else 0.0

    @property
    def is_in_cooldown(self) -> bool:
        if self.cooldown_until is None:
            return False
        return time.time() < self.cooldown_until


class ProxyPool:
    """
    Thread-safe proxy pool with health tracking, weighted random selection,
    cooldown on failure, and geo-targeting.
    """

    DEFAULT_CONSECUTIVE_FAILURE_THRESHOLD = 3
    DEFAULT_COOLDOWN_SECONDS = 60

    def __init__(
        self,
        failure_threshold: int = DEFAULT_CONSECUTIVE_FAILURE_THRESHOLD,
        cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    ):
        self._proxies: dict[str, ProxyConfig] = {}
        self._stats: dict[str, ProxyStats] = {}
        self._lock = threading.RLock()
        self._failure_threshold = failure_threshold
        self._cooldown_seconds = cooldown_seconds
        self._last_latencies: dict[str, list[float]] = {}
        self._latency_window = 20

    def add(self, config: ProxyConfig) -> None:
        with self._lock:
            self._proxies[config.url] = config
            self._stats[config.url] = ProxyStats(url=config.url)
            self._last_latencies[config.url] = []

    def remove(self, url: str) -> None:
        with self._lock:
            self._proxies.pop(url, None)
            self._stats.pop(url, None)
            self._last_latencies.pop(url, None)

    def get(self, country: Optional[str] = None) -> Optional[ProxyConfig]:
        """Get a healthy proxy, optionally matching geo parameters."""
        with self._lock:
            candidates = []
            for url, cfg in self._proxies.items():
                stats = self._stats[url]
                if not stats.is_healthy or stats.is_in_cooldown:
                    continue
                if country and cfg.country and cfg.country.lower() != country.lower():
                    continue
                candidates.append((cfg, stats))

            if not candidates:
                for url, cfg in self._proxies.items():
                    stats = self._stats[url]
                    if not stats.is_in_cooldown:
                        candidates.append((cfg, stats))
                if not candidates:
                    return None

            weights = [s.success_rate * c.weight if s.successes > 0 else c.weight * 0.01
                       for c, s in candidates]
            total_weight = sum(weights)
            if total_weight == 0:
                return random.choice(candidates)[0]
            probs = [w / total_weight for w in weights]
            chosen = random.choices(candidates, weights=probs, k=1)[0]
            return chosen[0]

    def record_success(self, url: str, latency_ms: Optional[float] = None) -> None:
        with self._lock:
            if url not in self._stats:
                return
            stats = self._stats[url]
            stats.successes += 1
            stats.last_success = time.time()
            stats.last_attempt = time.time()
            stats.consecutive_failures = 0
            stats.is_healthy = True
            if latency_ms is not None:
                latencies = self._last_latencies.setdefault(url, [])
                latencies.append(latency_ms)
                if len(latencies) > self._latency_window:
                    latencies.pop(0)
                stats.avg_latency_ms = sum(latencies) / len(latencies)

    def record_failure(self, url: str, error_type: str = "generic") -> None:
        with self._lock:
            if url not in self._stats:
                return
            stats = self._stats[url]
            stats.failures += 1
            stats.last_failure = time.time()
            stats.last_attempt = time.time()
            stats.consecutive_failures += 1

            if stats.consecutive_failures >= self._failure_threshold:
                stats.is_healthy = False
                stats.cooldown_until = time.time() + self._cooldown_seconds

    def reset_health(self, url: Optional[str] = None) -> None:
        with self._lock:
            if url:
                if url in self._stats:
                    self._stats[url].is_healthy = True
                    self._stats[url].consecutive_failures = 0
                    self._stats[url].cooldown_until = None
            else:
                for stats in self._stats.values():
                    stats.is_healthy = True
                    stats.consecutive_failures = 0
                    stats.cooldown_until = None

    def get_stats(self) -> dict[str, ProxyStats]:
        with self._lock:
            return dict(self._stats)

    def __len__(self) -> int:
        with self._lock:
            return len(self._proxies)

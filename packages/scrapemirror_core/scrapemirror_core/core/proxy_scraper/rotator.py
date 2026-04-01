"""Free proxy rotator — integrates scraped proxies into the proxy pool."""
from __future__ import annotations

import asyncio
import threading
import time
import logging
from typing import Optional
from dataclasses import dataclass

from ..proxy.pool import ProxyPool, ProxyConfig, ProxyProviderType
from .scraper import ProxyScraper
from .validator import ProxyValidator

log = logging.getLogger(__name__)


@dataclass
class RotatorConfig:
    scrape_interval_minutes: int = 30
    min_working_proxies: int = 5
    validate_before_use: bool = True
    max_latency_ms: float = 5000.0
    prefer_anonymous: bool = True
    rotation_mode: str = "random"  # random | round_robin | least_latency


class FreeProxyRotator:
    """
    Manages a rotating pool of free scraped proxies.
    Periodically re-scrapes, validates, and rotates.
    """

    def __init__(self, config: Optional[RotatorConfig] = None,
                 existing_pool: Optional[ProxyPool] = None):
        self.config = config or RotatorConfig()
        self.pool = existing_pool or ProxyPool()
        self.scraper = ProxyScraper()
        self.validator = ProxyValidator()
        self._lock = threading.RLock()
        self._working_proxies: list[str] = []
        self._index = 0
        self._last_scrape = 0.0
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        """Scrape and validate initial proxy pool."""
        log.info("free_proxy_rotator: starting initial scrape")
        await self._scrape_and_validate()
        self._running = True
        self._task = asyncio.create_task(self._refresh_loop())

    async def _refresh_loop(self) -> None:
        interval = self.config.scrape_interval_minutes * 60
        while self._running:
            await asyncio.sleep(interval)
            if self._running:
                await self._scrape_and_validate()

    async def _scrape_and_validate(self) -> None:
        try:
            scraped = await self.scraper.scrape_all()
            log.info(f"free_proxy_rotator: scraped {len(scraped)} proxies")

            proxy_urls = [p.url for p in scraped]
            validated = await self.validator.validate_batch(proxy_urls)
            log.info(f"free_proxy_rotator: {len(validated)} validated as working")

            working = [
                v for v in validated
                if v.latency_ms <= self.config.max_latency_ms
                and (not self.config.prefer_anonymous or v.is_anonymous)
            ]

            with self._lock:
                self._working_proxies = [v.proxy_url for v in working]
                self._index = 0

                # Add to the proxy pool
                for url in self._working_proxies:
                    cfg = ProxyConfig(
                        url=url,
                        provider=ProxyProviderType.STATIC,
                        weight=1.0,
                    )
                    if url not in self.pool._proxies:
                        self.pool.add(cfg)

            self._last_scrape = time.time()
        except Exception as e:
            log.error(f"free_proxy_rotator: scrape failed — {e}")

    def get_next(self, country: Optional[str] = None) -> Optional[ProxyConfig]:
        """Get next proxy using configured rotation mode."""
        with self._lock:
            if not self._working_proxies:
                return None

            if self.config.rotation_mode == "least_latency":
                # Fallback to pool's weighted selection
                return self.pool.get(country=country)

            idx = self._index % len(self._working_proxies)
            self._index += 1
            url = self._working_proxies[idx]

            for cfg in self.pool._proxies.values():
                if cfg.url == url:
                    return cfg
            return self.pool.get(country=country)

    async def record_success(self, url: str, latency_ms: Optional[float] = None) -> None:
        self.pool.record_success(url, latency_ms)

    async def record_failure(self, url: str) -> None:
        self.pool.record_failure(url)
        with self._lock:
            if url in self._working_proxies and self.pool._stats.get(url, None):
                stats = self.pool._stats[url]
                if stats.consecutive_failures >= 2 and len(self._working_proxies) > self.config.min_working_proxies:
                    self._working_proxies.remove(url)
                    log.warning(f"free_proxy_rotator: removed {url} after 2 failures")

    async def force_refresh(self) -> None:
        """Force immediate re-scrape."""
        await self._scrape_and_validate()

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
        await self.scraper.close()

    @property
    def stats(self) -> dict:
        with self._lock:
            return {
                "working_count": len(self._working_proxies),
                "last_scrape": self._last_scrape,
                "rotation_mode": self.config.rotation_mode,
                "pool_total": len(self.pool),
                "pool_healthy": sum(1 for s in self.pool._stats.values() if s.is_healthy),
            }

"""Proxy validator — checks if proxies are alive and what they leak."""
from __future__ import annotations

import asyncio
import time
import logging
from typing import Optional
from dataclasses import dataclass

log = logging.getLogger(__name__)

# Test URLs per protocol
TEST_URLS = {
    "http": "http://httpbin.org/ip",
    "https": "https://httpbin.org/ip",
    "socks5": "socks5://httpbin.org/ip",
}

# Sites that indicate success vs blocking
ANONYMITY_TEST = "http://httpbin.org/headers"


@dataclass
class ValidationResult:
    proxy_url: str
    is_alive: bool
    latency_ms: float
    supports_https: bool
    is_anonymous: bool
    country: Optional[str] = None
    error: Optional[str] = None
    checked_at: float = None

    def __post_init__(self):
        if self.checked_at is None:
            self.checked_at = time.time()


class ProxyValidator:
    """
    Validates proxies by making test requests.
    Checks: liveness, HTTPS support, anonymity level.
    """

    def __init__(self, timeout: float = 8.0, test_sites: int = 2):
        self.timeout = timeout
        self.test_sites = test_sites
        self._semaphore = asyncio.Semaphore(20)

    async def validate(self, proxy_url: str) -> ValidationResult:
        """Validate a single proxy."""
        import httpx
        start = time.time()

        for proto in ["https", "http"]:
            test_url = TEST_URLS.get(proto, TEST_URLS["http"])
            try:
                proxies = {proto: proxy_url}
                async with self._semaphore:
                    resp = await httpx.AsyncClient(
                        timeout=self.timeout,
                        proxies=proxies,
                        follow_redirects=True,
                    ).get(test_url)
                latency = (time.time() - start) * 1000

                if resp.status_code == 200:
                    supports_https = proto == "https"
                    is_anon = await self._check_anonymity(proxy_url)
                    return ValidationResult(
                        proxy_url=proxy_url,
                        is_alive=True,
                        latency_ms=latency,
                        supports_https=supports_https,
                        is_anonymous=is_anon,
                    )
            except Exception as e:
                continue

        return ValidationResult(
            proxy_url=proxy_url,
            is_alive=False,
            latency_ms=(time.time() - start) * 1000,
            supports_https=False,
            is_anonymous=False,
            error="all protocols failed",
        )

    async def _check_anonymity(self, proxy_url: str) -> bool:
        """Check if proxy reveals our IP (anonymous vs transparent)."""
        import httpx
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                direct = await client.get(ANONYMITY_TEST)
                direct_ip = direct.json().get("origin", "")

                proxied = await client.get(
                    ANONYMITY_TEST,
                    proxies={"http": proxy_url, "https": proxy_url}
                )
                proxied_ips = proxied.json().get("origin", "")

                return direct_ip not in proxied_ips
        except Exception:
            return False

    async def validate_batch(
        self, proxies: list[str], min_success: float = 0.5
    ) -> list[ValidationResult]:
        """Validate many proxies concurrently, return only working ones."""
        results = await asyncio.gather(*[self.validate(p) for p in proxies])
        working = [r for r in results if r.is_alive and r.latency_ms < 5000]
        return working

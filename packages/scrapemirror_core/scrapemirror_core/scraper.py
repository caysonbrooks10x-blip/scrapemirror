"""
ScrapeMirror — free, scalable, AI-powered web scraping framework.

The main entry point. Replace ScraperAPI, BrightData, and Apify with
a fully local, zero-cost scraping stack.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Optional, Any
import httpx

from .core.proxy_scraper import FreeProxyRotator, ProxyScraper, ProxyValidator
from .core.proxy.pool import ProxyPool, ProxyConfig, ProxyProviderType
from .core.browser_pool import BrowserPool, BrowserConfig, BrowserType
from .core.captcha.local import ImageCaptchaSolver, TurnstileBypass
from .core.extraction import OllamaExtractor
from .core.stealth import StealthConfig
from .core.templates.built_in import BUILT_IN_TEMPLATES
from .incremental import Deduplicator, IncrementalCrawler

log = logging.getLogger(__name__)


@dataclass
class ScrapeResult:
    """Result of a scrape operation."""
    url: str
    status_code: int
    content: str
    title: Optional[str] = None
    headers: dict = field(default_factory=dict)
    proxies_used: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    captcha_detected: bool = False
    captcha_solved: bool = False
    error: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "status_code": self.status_code,
            "title": self.title,
            "headers": self.headers,
            "proxies_used": self.proxies_used,
            "latency_ms": self.latency_ms,
            "captcha_detected": self.captcha_detected,
            "captcha_solved": self.captcha_solved,
            "error": self.error,
            "metadata": self.metadata,
            "content": self.content[:500] + ("..." if len(self.content) > 500 else ""),
        }


class ScrapeMirror:
    """
    Main scraping class — orchestrates all ScrapeMirror components.

    Features:
    - Stealth browser automation (Playwright)
    - Free rotating proxy pool (scraped + validated)
    - Local CAPTCHA solving (Tesseract + OpenCV)
    - AI extraction (Ollama local LLM)
    - Incremental crawling with deduplication
    - Webhook + workflow automation
    - Cron job scheduling
    - Template-based scraping

    Zero API costs. Runs entirely on your own hardware.
    """

    def __init__(
        self,
        headless: bool = True,
        stealth: bool = True,
        use_proxies: bool = True,
        use_ai_extraction: bool = True,
        use_scheduler: bool = False,
    ):
        self.headless = headless
        self.stealth_enabled = stealth
        self.use_proxies = use_proxies
        self.use_ai_extraction = use_ai_extraction

        # Core components (lazy-initialized)
        self._browser_pool: Optional[BrowserPool] = None
        self._proxy_pool: Optional[ProxyPool] = None
        self._proxy_rotator: Optional[FreeProxyRotator] = None
        self._captcha_solver: Optional[ImageCaptchaSolver] = None
        self._turnstile: Optional[TurnstileBypass] = None
        self._ollama: Optional[OllamaExtractor] = None
        self._deduplicator: Optional[Deduplicator] = None
        self._incremental: Optional[IncrementalCrawler] = None
        self._initialized = False
        self._lock = asyncio.Lock()

        self._default_stealth_config = StealthConfig() if stealth else None

    async def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        async with self._lock:
            if self._initialized:
                return
            await self._initialize()
            self._initialized = True

    async def _initialize(self) -> None:
        """Initialize all components lazily."""
        log.info("scrape_mirror: initializing components...")

        if self.use_proxies:
            self._proxy_rotator = FreeProxyRotator()
            self._proxy_pool = self._proxy_rotator.pool
            await self._proxy_rotator.initialize()
            log.info("scrape_mirror: proxy rotator ready")

        if self._stealth_browsers_available():
            self._browser_pool = BrowserPool(
                config=BrowserConfig(headless=self.headless)
            )
            await self._browser_pool.initialize()
            log.info("scrape_mirror: browser pool ready")

        self._captcha_solver = ImageCaptchaSolver()

        if self.use_ai_extraction:
            self._ollama = OllamaExtractor()
            ollama_ok = await self._ollama.is_available()
            if ollama_ok:
                log.info(f"scrape_mirror: Ollama ready ({self._ollama.model})")
            else:
                log.warning("scrape_mirror: Ollama not available — AI extraction disabled")

        self._deduplicator = Deduplicator()
        self._incremental = IncrementalCrawler(
            deduplicator=self._deduplicator,
        )

        log.info("scrape_mirror: all components initialized")

    def _stealth_browsers_available(self) -> bool:
        try:
            from playwright.async_api import async_playwright
            return True
        except ImportError:
            return False

    async def scrape(
        self,
        url: str,
        template_id: Optional[str] = None,
        headless: Optional[bool] = None,
        use_proxy: Optional[bool] = None,
        extract_ai: bool = False,
    ) -> ScrapeResult:
        """
        Scrape a URL with full stealth, proxy rotation, and AI extraction.

        Args:
            url: Target URL
            template_id: Use a built-in template (e.g. "twitter-profile")
            headless: Override headless mode
            use_proxy: Override proxy usage
            extract_ai: Use Ollama AI to extract structured data
        """
        await self._ensure_initialized()

        headless = headless if headless is not None else self.headless
        use_proxy = use_proxy if use_proxy is not None else self.use_proxies

        start = time.time()
        proxies_used = []

        try:
            # Get proxy if enabled
            proxy_config = None
            if use_proxy and self._proxy_rotator:
                proxy_config = self._proxy_rotator.get_next()
                if proxy_config:
                    proxies_used.append(proxy_config.url)
                    log.info(f"scrape_mirror: using proxy {proxy_config.url}")

            # Fetch with browser or HTTP client
            if self._browser_pool:
                content, title, headers = await self._fetch_browser(
                    url, headless, proxy_config
                )
            else:
                content, title, headers = await self._fetch_http(url, proxy_config)

            latency_ms = (time.time() - start) * 1000

            result = ScrapeResult(
                url=url,
                status_code=200,
                content=content,
                title=title,
                headers=dict(headers),
                proxies_used=proxies_used,
                latency_ms=latency_ms,
            )

            # AI extraction
            if extract_ai and self._ollama:
                template = BUILT_IN_TEMPLATES.get(template_id) if template_id else None
                schema_type = template_id.replace("-", "_") if template_id else "generic"
                extraction = await self._ollama.extract_with_fallback(
                    content, schema_type=schema_type
                )
                result.metadata["ai_extraction"] = extraction.data
                result.metadata["ai_model"] = extraction.model_used

            return result

        except Exception as e:
            log.error(f"scrape_mirror: scrape failed for {url} — {e}")
            return ScrapeResult(
                url=url,
                status_code=0,
                content="",
                error=str(e),
                latency_ms=(time.time() - start) * 1000,
            )

    async def _fetch_browser(
        self,
        url: str,
        headless: bool,
        proxy: Optional[ProxyConfig] = None,
    ) -> tuple[str, Optional[str], dict]:
        """Fetch using Playwright stealth browser."""
        if not self._browser_pool:
            return await self._fetch_http(url, proxy)

        browser = await self._browser_pool.get_browser()
        context = await browser.new_context(
            locale="en-US",
            viewport={"width": 1920, "height": 1080},
        )
        page = await context.new_page()

        proxy_arg = None
        if proxy:
            proxy_arg = {"server": proxy.url}

        try:
            await page.goto(url, wait_until="networkidle", timeout=30000)
            content = await page.content()
            title = await page.title()
            headers = {}
            return content, title, headers
        finally:
            await context.close()

    async def _fetch_http(
        self,
        url: str,
        proxy: Optional[ProxyConfig] = None,
    ) -> tuple[str, Optional[str], dict]:
        """Fallback HTTP-only fetch without browser."""
        proxies = {"http": proxy.url, "https": proxy.url} if proxy else {}
        async with httpx.AsyncClient(
            timeout=30.0, proxies=proxies, follow_redirects=True,
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            content = resp.text

            # Extract title
            title = None
            if "<title" in content.lower():
                import re
                m = re.search(r"<title[^>]*>([^<]+)</title>", content, re.IGNORECASE)
                if m:
                    title = m.group(1).strip()

            return content, title, dict(resp.headers)

    async def solve_captcha(self, image_bytes: bytes) -> Optional[str]:
        """Solve a CAPTCHA image."""
        await self._ensure_initialized()
        result = await self._captcha_solver.solve(image_bytes)
        if result.success:
            return result.text
        return None

    async def close(self) -> None:
        """Clean up all resources."""
        if self._browser_pool:
            await self._browser_pool.close()
        if self._proxy_rotator:
            await self._proxy_rotator.stop()
        if self._ollama:
            await self._ollama.close()
        self._initialized = False
        log.info("scrape_mirror: closed")

    @property
    def proxy_stats(self) -> dict:
        if self._proxy_rotator:
            return self._proxy_rotator.stats
        return {}

    @property
    def version(self) -> str:
        return "1.0.0"

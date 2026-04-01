"""Browser pool — Playwright-based stealth browser pool with concurrency limits."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)


class BrowserType:
    CHROMIUM = "chromium"
    FIREFOX = "firefox"
    WEBKIT = "webkit"


@dataclass
class BrowserConfig:
    headless: bool = True
    stealth_js: bool = True
    locale: str = "en-US"
    timezone: str = "UTC"
    viewport_width: int = 1920
    viewport_height: int = 1080
    max_concurrent: int = 5


class BrowserPool:
    """
    Pool of Playwright browser contexts with stealth configuration.
    Manages concurrent browser instances with resource limits.
    """

    def __init__(self, config: Optional[BrowserConfig] = None):
        self.config = config or BrowserConfig()
        self._playwright = None
        self._browser = None
        self._semaphore: Optional[asyncio.Semaphore] = None
        self._initialized = False

    async def initialize(self) -> None:
        """Initialize Playwright and launch browser."""
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=self.config.headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-features=IsolateOrigins,site-per-process",
                ],
            )
            self._semaphore = asyncio.Semaphore(self.config.max_concurrent)
            self._initialized = True
            log.info(f"browser_pool: initialized (headless={self.config.headless})")
        except Exception as e:
            log.error(f"browser_pool: init failed — {e}. Install with: pip install playwright && playwright install chromium")
            raise

    async def get_browser(self):
        """Get a browser instance from the pool."""
        if not self._initialized:
            await self.initialize()
        return self._browser

    async def new_context(self):
        """Create a new browser context with stealth config."""
        if not self._initialized:
            await self.initialize()

        context = await self._browser.new_context(
            locale=self.config.locale,
            viewport={"width": self.config.viewport_width, "height": self.config.viewport_height},
            timezone_id=self.config.timezone,
        )

        if self.config.stealth_js:
            await context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => false});
                Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3]});
                window.chrome = {runtime: {}};
            """)

        return context

    async def acquire(self):
        """Acquire a semaphore slot for browser use."""
        if self._semaphore:
            await self._semaphore.acquire()

    def release(self):
        """Release the semaphore slot."""
        if self._semaphore:
            self._semaphore.release()

    async def close(self) -> None:
        """Close all browser resources."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._initialized = False
        log.info("browser_pool: closed")

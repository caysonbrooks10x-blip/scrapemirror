"""Stealth browser pool — integrates playwright-stealth into BrowserWorkerPool."""
from __future__ import annotations

import asyncio
import threading
from typing import Optional
from dataclasses import dataclass
from enum import Enum

from playwright.async_api import async_playwright, Browser, BrowserContext, Page, Playwright

STEALTH_EVASIONS_JS = """
Object.defineProperty(Object.getPrototypeOf(navigator), 'webdriver', {get: () => false});
window.chrome = {runtime: {}, app: {}, loadTimes: function() {}, csi: function() {}};
if (!navigator.maxTouchPoints) {Object.defineProperty(navigator, 'maxTouchPoints', {get: () => 0});}
const _origQuery = navigator.permissions.query;
navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications' ?
        Promise.resolve({state: Notification.permission}) :
        _origQuery(parameters)
);
"""


class DetectionMode(str, Enum):
    OFF = "off"
    MINIMAL = "minimal"
    BALANCED = "balanced"
    MAXIMUM = "maximum"


@dataclass
class StealthConfig:
    detection_mode: DetectionMode = DetectionMode.BALANCED
    pool_size: int = 4
    headless: bool = True


class StealthBrowserPool:
    """
    Async stealth browser pool — integrates playwright-stealth with
    configurable fingerprint rotation per context.
    """

    def __init__(self, config: Optional[StealthConfig] = None):
        self.config = config or StealthConfig()
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._pool: list[BrowserContext] = []
        self._available: list[BrowserContext] = []
        self._lock = threading.Lock()
        self._fingerprint_gen = None
        self._context_count = 0

    async def initialize(self) -> None:
        from .fingerprints import FingerprintGenerator
        self._fingerprint_gen = FingerprintGenerator()
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.config.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-accelerated-2d-canvas",
                "--no-first-run",
                "--no-zygote",
                "--window-size=1920,1080",
            ],
        )
        for _ in range(self.config.pool_size):
            ctx = await self._create_stealth_context()
            self._pool.append(ctx)
            self._available.append(ctx)

    async def _create_stealth_context(self) -> BrowserContext:
        profile = self._fingerprint_gen.generate(detection_mode=self.config.detection_mode.value)
        ctx = await self._browser.new_context(
            user_agent=profile.user_agent,
            viewport={"width": profile.viewport_width, "height": profile.viewport_height},
            locale=profile.languages[0],
            timezone_id=profile.timezone,
            extra_http_headers={"Accept-Language": ",".join(profile.languages)},
        )
        await ctx.add_init_script(STEALTH_EVASIONS_JS)
        self._context_count += 1
        return ctx

    async def get_context(self) -> BrowserContext:
        with self._lock:
            if self._available:
                return self._available.pop()
            else:
                ctx = await self._create_stealth_context()
                self._pool.append(ctx)
                return ctx

    async def release_context(self, ctx: BrowserContext) -> None:
        with self._lock:
            if ctx in self._pool and ctx not in self._available:
                self._available.append(ctx)

    async def close(self) -> None:
        with self._lock:
            for ctx in self._pool:
                try:
                    await ctx.close()
                except Exception:
                    pass
            self._pool.clear()
            self._available.clear()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    @property
    def stats(self) -> dict:
        return {
            "total_contexts": len(self._pool),
            "available_contexts": len(self._available),
            "contexts_created": self._context_count,
        }

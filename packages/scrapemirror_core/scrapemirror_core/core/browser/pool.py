import asyncio
import contextlib
import os
import time
from dataclasses import dataclass

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from ..config import get_settings
from ..observability.logging import get_logger

log = get_logger(__name__)


@dataclass
class BrowserFetchResult:
    url: str
    status_code: int
    content: str
    screenshot_path: str | None
    duration_ms: int
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class BrowserWorkerPool:
    def __init__(self, artifacts_dir: str | None = None):
        self._settings = get_settings()
        self._playwright = None
        self._browser: Browser | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._artifacts_dir = artifacts_dir or str(self._settings.artifacts_dir)
        self._context_pool: list[BrowserContext] = []
        self._context_lock = asyncio.Lock()

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        ws_url = self._settings.browserless_url
        log.info("browser_pool_connecting", ws_url=ws_url)
        self._browser = await self._playwright.chromium.connect(ws_url)
        self._semaphore = asyncio.Semaphore(self._settings.max_browser_contexts)
        log.info("browser_pool_ready", max_contexts=self._settings.max_browser_contexts)

    async def stop(self) -> None:
        async with self._context_lock:
            for ctx in self._context_pool:
                with contextlib.suppress(Exception):
                    await ctx.close()
            self._context_pool.clear()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def _acquire_context(self) -> BrowserContext:
        async with self._context_lock:
            if self._context_pool:
                return self._context_pool.pop()
        return await self._browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        )

    async def _release_context(self, ctx: BrowserContext) -> None:
        async with self._context_lock:
            if len(self._context_pool) < 5:
                self._context_pool.append(ctx)
                return
        await ctx.close()

    async def fetch(
        self,
        url: str,
        *,
        wait_for: str | None = None,
        actions: list[dict] | None = None,
        screenshot: bool = False,
        screenshot_path: str | None = None,
        timeout_ms: int = 30000,
        cookies: list[dict] | None = None,
        headers: dict | None = None,
    ) -> BrowserFetchResult:
        async with self._semaphore:
            ctx = await self._acquire_context()
            page: Page | None = None
            start = time.monotonic()
            try:
                page = await ctx.new_page()
                page.set_default_timeout(timeout_ms)
                page.set_default_navigation_timeout(timeout_ms)

                if cookies:
                    await ctx.add_cookies(cookies)
                if headers:
                    await page.set_extra_http_headers(headers)

                response = await page.goto(url, wait_until="domcontentloaded")
                status_code = response.status if response else 0

                if wait_for:
                    await page.wait_for_selector(wait_for, timeout=timeout_ms)

                if actions:
                    await self._execute_actions(page, actions)

                content = await page.content()
                duration_ms = int((time.monotonic() - start) * 1000)

                shot_path = None
                if screenshot:
                    os.makedirs(self._artifacts_dir, exist_ok=True)
                    shot_path = screenshot_path or (
                        f"{self._artifacts_dir}/screenshot_{int(time.time() * 1000)}.png"
                    )
                    await page.screenshot(path=shot_path, full_page=True)

                log.debug("browser_fetch_ok", url=url, status=status_code, duration_ms=duration_ms)
                return BrowserFetchResult(
                    url=url,
                    status_code=status_code,
                    content=content,
                    screenshot_path=shot_path,
                    duration_ms=duration_ms,
                )
            except Exception as e:
                duration_ms = int((time.monotonic() - start) * 1000)
                log.error("browser_fetch_error", url=url, error=str(e), duration_ms=duration_ms)
                return BrowserFetchResult(
                    url=url,
                    status_code=0,
                    content="",
                    screenshot_path=None,
                    duration_ms=duration_ms,
                    error=str(e),
                )
            finally:
                if page:
                    with contextlib.suppress(Exception):
                        await page.close()
                await self._release_context(ctx)

    async def _execute_actions(self, page: Page, actions: list[dict]) -> None:
        for action in actions:
            action_type = action.get("type")
            if action_type == "click":
                await page.click(action["selector"])
            elif action_type == "fill":
                await page.fill(action["selector"], action["value"])
            elif action_type == "wait":
                await asyncio.sleep(action.get("ms", 1000) / 1000)
            elif action_type == "wait_for_selector":
                await page.wait_for_selector(action["selector"])
            elif action_type == "scroll":
                await page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
            elif action_type == "select":
                await page.select_option(action["selector"], action["value"])

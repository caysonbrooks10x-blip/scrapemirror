"""Cloudflare Turnstile bypass using stealth browser techniques."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

log = logging.getLogger(__name__)


class TurnstileBypass:
    """
    Attempt to bypass Cloudflare Turnstile challenges using:
    1. Stealth browser with rotated fingerprints
    2. Proper cookie/session handling
    3. Correct headers and timing simulation

    Note: This is a best-effort approach. Turnstile is designed to be
    difficult to bypass. Results vary by site and Turnstile configuration.
    """

    def __init__(self, stealth_browser_pool=None):
        self.browser_pool = stealth_browser_pool

    async def attempt_bypass(
        self,
        url: str,
        site_key: Optional[str] = None,
        max_wait: float = 15.0,
    ) -> dict:
        """
        Attempt to get past a Turnstile challenge.

        Returns dict with:
            - bypassed: bool
            - token: str (if successful)
            - method: str
            - wait_time: float
        """
        from playwright.async_api import async_playwright

        result = {
            "bypassed": False,
            "token": None,
            "method": "none",
            "wait_time": 0.0,
        }

        try:
            async with async_playwright() as p:
                # Launch with maximum stealth
                browser = await p.chromium.launch(
                    headless=True,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-blink-features",
                        "--disable-features=IsolateOrigins,site-per-process",
                    ],
                )

                context = await browser.new_context(
                    locale="en-US",
                    viewport={"width": 1920, "height": 1080},
                    user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/123.0.0.0 Safari/537.36",
                )

                page = await context.new_page()

                # Inject stealth evasions BEFORE navigation
                await page.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver', {get: () => false});
                    window.chrome = {runtime: {}, app: {}, loadTimes: function() {}, csi: function() {}};
                """)

                await page.goto(url, wait_until="domcontentloaded")

                # Wait for potential Turnstile challenge
                start = time.time()
                while time.time() - start < max_wait:
                    # Check if Turnstile iframe is present
                    turnstile_frames = await page.query_selector_all("iframe[src*='turnstile']")

                    if turnstile_frames:
                        # Wait a bit for challenge to initialize
                        await asyncio.sleep(2)

                        # Try to find the Turnstile token input
                        token_inputs = await page.query_selector_all(
                            "input[name='cf-turnstile-response'], "
                            "input[aria-label*='turnstile'], "
                            "input[type='hidden'][id*='turnstile']"
                        )

                        for inp in token_inputs:
                            token = await inp.get_attribute("value")
                            if token and len(token) > 50:
                                result["bypassed"] = True
                                result["token"] = token
                                result["method"] = "iframe-token"
                                result["wait_time"] = time.time() - start
                                log.info(f"turnstile_bypass: got token from iframe input")
                                await browser.close()
                                return result

                    # Check for success indicator (challenge cleared)
                    title = await page.title()
                    if "Just a moment" not in title and "Checking your browser" not in title:
                        # Challenge appears to be cleared
                        result["bypassed"] = True
                        result["method"] = "challenge-cleared"
                        result["wait_time"] = time.time() - start
                        await browser.close()
                        return result

                    await asyncio.sleep(1)

                result["wait_time"] = time.time() - start
                await browser.close()

        except Exception as e:
            log.error(f"turnstile_bypass: error — {e}")
            result["error"] = str(e)

        return result

    async def extract_token_via_cookie(self, url: str) -> Optional[str]:
        """
        Alternative: Try to extract Turnstile token from page cookies
        after challenge completion.
        """
        from playwright.async_api import async_playwright

        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context()
                page = await context.new_page()
                await page.goto(url, wait_until="networkidle")
                await asyncio.sleep(3)

                cookies = await context.cookies()
                for cookie in cookies:
                    if "turnstile" in cookie["name"].lower():
                        return cookie["value"]

                await browser.close()
        except Exception as e:
            log.error(f"turnstile_cookie: failed — {e}")

        return None

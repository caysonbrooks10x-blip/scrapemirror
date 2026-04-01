"""Token injection — inject solved CAPTCHA tokens into browser pages."""
from __future__ import annotations

from playwright.async_api import Page
from typing import Optional
import logging

log = logging.getLogger(__name__)


class TokenInjector:
    """Injects solved CAPTCHA tokens into browser pages."""

    @staticmethod
    async def inject_recaptcha_v2(page: Page, token: str) -> bool:
        js = f"""
        (function() {{
            const textarea = document.querySelector('#g-recaptcha-response');
            if (textarea) {{ textarea.innerHTML = "{token}"; }}
            const form = document.querySelector('form');
            if (form) {{ form.dispatchEvent(new Event('submit', {{ bubbles: true, cancelable: true }})); }}
            return true;
        }})();
        """
        try:
            return await page.evaluate(js)
        except Exception as e:
            log.error(f"recaptcha_v2 inject failed: {e}")
            return False

    @staticmethod
    async def inject_hcaptcha(page: Page, token: str) -> bool:
        js = f"""
        (function() {{
            const textarea = document.querySelector('#h-captcha-response');
            if (textarea) {{ textarea.innerHTML = "{token}"; }}
            return true;
        }})();
        """
        try:
            return await page.evaluate(js)
        except Exception as e:
            log.error(f"hcaptcha inject failed: {e}")
            return False

    @staticmethod
    async def inject_turnstile(page: Page, token: str) -> bool:
        js = f"""
        (function() {{
            const inputs = document.querySelectorAll('input[name="cf-turnstile-response"]');
            inputs.forEach(i => i.value = "{token}");
            return true;
        }})();
        """
        try:
            return await page.evaluate(js)
        except Exception as e:
            log.error(f"turnstile inject failed: {e}")
            return False

    @staticmethod
    async def inject_generic(page: Page, captcha_type: str, token: str) -> bool:
        js = f"""
        (function() {{
            const fields = [
                'textarea[name="g-recaptcha-response"]', '#g-recaptcha-response',
                'textarea[name="h-captcha-response"]', '#h-captcha-response',
                'input[name="cf-turnstile-response"]',
            ];
            fields.forEach(sel => {{
                const el = document.querySelector(sel);
                if (el) el.value = "{token}";
            }});
            return true;
        }})();
        """
        try:
            return await page.evaluate(js)
        except Exception as e:
            log.error(f"generic captcha inject failed: {e}")
            return False

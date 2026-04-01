"""CAPTCHA detection — identify CAPTCHA challenges from page content."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class ChallengeLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class CaptchaChallenge:
    challenge_type: str
    site_key: Optional[str]
    page_url: str
    level: ChallengeLevel
    description: str
    detector_pattern: str


class CaptchaDetector:
    """Detects CAPTCHA challenges from page HTML."""

    RECAPTCHA_V2_PATTERNS = [
        (re.compile(r'g-recaptcha', re.I), "recaptcha_v2"),
        (re.compile(r'data-sitekey="([^"]+)"', re.I), "recaptcha_v2"),
    ]
    HCAPTCHA_PATTERNS = [
        (re.compile(r'h-captcha', re.I), "hcaptcha"),
        (re.compile(r'api\.hcaptcha\.com', re.I), "hcaptcha"),
    ]
    TURNSTILE_PATTERNS = [
        (re.compile(r'cf-turnstile', re.I), "turnstile"),
        (re.compile(r'class="[^"]*turnstile[^"]*"', re.I), "turnstile"),
    ]
    BLOCKED_PATTERNS = [
        (re.compile(r'access denied', re.I), "blocked"),
        (re.compile(r'403 forbidden', re.I), "blocked"),
    ]

    def detect(self, html: str, page_url: str) -> Optional[CaptchaChallenge]:
        for pattern, ctype in self.HCAPTCHA_PATTERNS:
            if pattern.search(html):
                return CaptchaChallenge(
                    challenge_type=ctype, site_key=self._extract_site_key(html),
                    page_url=page_url, level=ChallengeLevel.MEDIUM,
                    description="hCaptcha challenge", detector_pattern=str(pattern.pattern),
                )
        for pattern, ctype in self.TURNSTILE_PATTERNS:
            if pattern.search(html):
                return CaptchaChallenge(
                    challenge_type=ctype, site_key=self._extract_site_key(html),
                    page_url=page_url, level=ChallengeLevel.HIGH,
                    description="Cloudflare Turnstile detected", detector_pattern=str(pattern.pattern),
                )
        for pattern, ctype in self.RECAPTCHA_V2_PATTERNS:
            if pattern.search(html):
                return CaptchaChallenge(
                    challenge_type=ctype, site_key=self._extract_site_key(html),
                    page_url=page_url, level=ChallengeLevel.MEDIUM,
                    description="reCAPTCHA v2 challenge", detector_pattern=str(pattern.pattern),
                )
        for pattern, ctype in self.BLOCKED_PATTERNS:
            if pattern.search(html):
                return CaptchaChallenge(
                    challenge_type="blocked", site_key=None,
                    page_url=page_url, level=ChallengeLevel.HIGH,
                    description="Access denied / blocked", detector_pattern=str(pattern.pattern),
                )
        return None

    def _extract_site_key(self, html: str) -> Optional[str]:
        patterns = [r'data-sitekey="([^"]+)"', r'"sitekey"\s*:\s*"([^"]+)"']
        for pattern in patterns:
            if m := re.search(pattern, html, re.I):
                return m.group(1)
        return None

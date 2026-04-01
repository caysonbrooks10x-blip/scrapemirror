"""Fingerprint generation with rotation for anti-detection browsing."""
from __future__ import annotations

import random
import hashlib
from dataclasses import dataclass
from typing import Optional


@dataclass
class FingerprintProfile:
    """Complete fingerprint profile for a browser context."""
    user_agent: str
    viewport_width: int
    viewport_height: int
    platform: str
    webgl_vendor: str
    webgl_renderer: str
    languages: list[str]
    timezone: str
    timezone_offset: int
    hardware_concurrency: int
    device_memory: int
    max_touch_points: int
    media_devices: int
    canvas_mode: str
    screen_width: int
    screen_height: int
    color_depth: int


USER_AGENTS = [
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36", "Win32"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", "Win32"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36", "MacIntel"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", "MacIntel"),
    ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36", "Linux"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36", "Win32"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Mobile/15E148 Safari/604.1", "iPhone"),
]

WEBGL_PROFILES = [
    ("Intel Inc.", "Intel Iris OpenGL Engine"),
    ("Intel Inc.", "Intel Iris Plus Graphics"),
    ("NVIDIA Corporation", "NVIDIA GeForce GTX 1060/PCIe/SSE2"),
    ("NVIDIA Corporation", "NVIDIA GeForce RTX 2060/PCIe/SSE2"),
    ("Apple Inc.", "Apple M1"),
    ("Apple Inc.", "Apple M2"),
    ("Intel Inc.", "Intel UHD Graphics 620"),
    ("VMware, Inc.", "llvmpipe (LLVM 16.0.6, 256 bits)"),
]

LANGUAGE_SETS = [
    ["en-US", "en"],
    ["en-GB", "en"],
    ["de-DE", "de", "en"],
    ["fr-FR", "fr", "en"],
    ["es-ES", "es", "en"],
    ["en-US", "en-GB", "en"],
]

VIEWPORTS = [
    (1920, 1080), (1536, 864), (1440, 900), (1366, 768), (1280, 720), (1600, 900),
]

TIMEZONES = [
    ("America/New_York", -300), ("America/Chicago", -360), ("America/Denver", -420),
    ("America/Los_Angeles", -480), ("Europe/London", 0), ("Europe/Paris", 120),
    ("Asia/Tokyo", 540), ("Asia/Singapore", 480), ("Australia/Sydney", 600),
]


class FingerprintGenerator:
    """Generates randomized but realistic browser fingerprints."""

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed
        self._rng = random.Random(seed)

    def generate(self, detection_mode: str = "balanced") -> FingerprintProfile:
        rng = self._rng
        ua_str, platform = rng.choice(USER_AGENTS)
        viewport = rng.choice(VIEWPORTS)
        webgl_vendor, webgl_renderer = rng.choice(WEBGL_PROFILES)
        languages = rng.choice(LANGUAGE_SETS)
        tz_name, tz_offset = rng.choice(TIMEZONES)

        canvas_mode = rng.choice(["randomize", "randomize", "block"]) if detection_mode != "minimal" else "original"

        return FingerprintProfile(
            user_agent=ua_str,
            viewport_width=viewport[0],
            viewport_height=viewport[1],
            platform=platform,
            webgl_vendor=webgl_vendor,
            webgl_renderer=webgl_renderer,
            languages=languages,
            timezone=tz_name,
            timezone_offset=tz_offset,
            hardware_concurrency=rng.choice([2, 4, 4, 6, 8]),
            device_memory=rng.choice([2, 4, 8]),
            max_touch_points=1 if platform in ("MacIntel", "Win32", "Linux") else 0,
            media_devices=rng.randint(1, 5),
            canvas_mode=canvas_mode,
            screen_width=viewport[0],
            screen_height=viewport[1],
            color_depth=24,
        )

    def fingerprint_hash(self, profile: FingerprintProfile) -> str:
        data = (f"{profile.user_agent}|{profile.webgl_vendor}|{profile.webgl_renderer}"
                f"|{profile.timezone}|{profile.platform}")
        return hashlib.sha256(data.encode()).hexdigest()[:16]

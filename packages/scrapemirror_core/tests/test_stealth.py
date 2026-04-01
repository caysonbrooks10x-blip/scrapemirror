"""Tests for stealth browser, fingerprints, site adapters, and captcha."""
import pytest

from scrapemirror_core.core.stealth.fingerprints import (
    FingerprintGenerator, FingerprintProfile
)
from scrapemirror_core.core.captcha.detector import CaptchaDetector, ChallengeLevel
from scrapemirror_core.core.captcha.solver import CircuitBreaker, CaptchaType
from scrapemirror_core.core.captcha.injector import TokenInjector
from scrapemirror_core.sites.twitter import TwitterAdapter
from scrapemirror_core.sites.reddit import RedditAdapter
from scrapemirror_core.sites.amazon import AmazonAdapter


class TestFingerprintGenerator:
    def test_deterministic_with_seed(self):
        gen1 = FingerprintGenerator(seed=12345)
        gen2 = FingerprintGenerator(seed=12345)
        p1 = gen1.generate()
        p2 = gen2.generate()
        assert p1.user_agent == p2.user_agent
        assert p1.webgl_vendor == p2.webgl_vendor

    def test_different_without_seed(self):
        gen = FingerprintGenerator()
        profiles = [gen.generate() for _ in range(5)]
        assert len({p.user_agent for p in profiles}) > 1

    def test_profile_fields_present(self):
        gen = FingerprintGenerator(seed=42)
        profile = gen.generate()
        assert profile.user_agent.startswith("Mozilla/")
        assert profile.webgl_vendor
        assert profile.webgl_renderer
        assert profile.timezone
        assert len(profile.languages) >= 1

    def test_fingerprint_hash(self):
        gen = FingerprintGenerator(seed=42)
        profile = gen.generate()
        h1 = gen.fingerprint_hash(profile)
        h2 = gen.fingerprint_hash(profile)
        assert h1 == h2
        assert len(h1) == 16


class TestCaptchaDetector:
    def test_detect_recaptcha_v2(self, captcha_detector):
        html = '<div class="g-recaptcha" data-sitekey="6Le-wsvSVABAXGCzALQX6hCi7IWSe-q3EvX4mcp"></div>'
        result = captcha_detector.detect(html, "https://example.com")
        assert result is not None
        assert result.challenge_type == "recaptcha_v2"
        assert result.site_key == "6Le-wsvSVABAXGCzALQX6hCi7IWSe-q3EvX4mcp"
        assert result.level == ChallengeLevel.MEDIUM

    def test_detect_hcaptcha(self, captcha_detector):
        html = '<html><body><div class="h-captcha" data-sitekey="abc123"></div></body></html>'
        result = captcha_detector.detect(html, "https://example.com")
        assert result is not None
        assert result.challenge_type == "hcaptcha"

    def test_detect_turnstile(self, captcha_detector):
        html = '<div class="cf-turnstile" data-sitekey="0x1AAAAAAAAkg0s2vZS7i5nJTB"></div>'
        result = captcha_detector.detect(html, "https://example.com")
        assert result is not None
        assert result.challenge_type == "turnstile"
        assert result.level == ChallengeLevel.HIGH

    def test_no_captcha(self, captcha_detector):
        html = '<html><body><p>Hello world</p></body></html>'
        result = captcha_detector.detect(html, "https://example.com")
        assert result is None


class TestCircuitBreaker:
    def test_closes_after_successes(self, circuit_breaker):
        for _ in range(3):
            circuit_breaker.record_failure()
        assert circuit_breaker.state == "open"
        circuit_breaker.record_success()
        assert circuit_breaker.state == "closed"

    def test_opens_after_threshold(self, circuit_breaker):
        for _ in range(3):
            circuit_breaker.record_failure()
        assert circuit_breaker.state == "open"


class TestTwitterAdapter:
    def test_extract_username(self):
        adapter = TwitterAdapter()
        assert adapter._extract_username("https://twitter.com/elonmusk") == "elonmusk"

    def test_parse_count(self):
        adapter = TwitterAdapter()
        assert adapter._parse_count("1.2K") == 1200
        assert adapter._parse_count("34K") == 34000
        assert adapter._parse_count("2.5M") == 2500000
        assert adapter._parse_count("1B") == 1000000000
        assert adapter._parse_count("123") == 123

    def test_requires_auth_false(self):
        assert TwitterAdapter().requires_auth() is False

    def test_default_rps(self):
        assert TwitterAdapter().get_rate_limit() == 0.3


class TestRedditAdapter:
    def test_extract_subreddit(self):
        adapter = RedditAdapter()
        assert adapter._extract_subreddit("https://reddit.com/r/python/hot") == "python"
        assert adapter._extract_subreddit("https://reddit.com/r/machinelearning/new") == "machinelearning"

    def test_extract_sort(self):
        adapter = RedditAdapter()
        assert adapter._extract_sort("https://reddit.com/r/python/hot") == "hot"
        assert adapter._extract_sort("https://reddit.com/r/python/top") == "top"


class TestAmazonAdapter:
    def test_extract_asin(self):
        from urllib.parse import urlparse
        adapter = AmazonAdapter()
        url = "https://www.amazon.com/dp/B09V3KXJPB"
        assert adapter._extract_asin(url) == "B09V3KXJPB"


class TestTokenInjector:
    def test_methods_exist(self):
        assert hasattr(TokenInjector, "inject_recaptcha_v2")
        assert hasattr(TokenInjector, "inject_hcaptcha")
        assert hasattr(TokenInjector, "inject_turnstile")
        assert hasattr(TokenInjector, "inject_generic")

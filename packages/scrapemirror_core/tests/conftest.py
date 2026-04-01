"""Pytest configuration and fixtures for ScrapeMirror tests."""
import pytest
import asyncio
from unittest.mock import MagicMock

from scrapemirror_core.core.proxy.pool import ProxyPool, ProxyConfig, ProxyProviderType
from scrapemirror_core.core.rate_limiter.token_bucket import TokenBucket, MultiDomainRateLimiter, BucketConfig
from scrapemirror_core.core.stealth.fingerprints import FingerprintGenerator
from scrapemirror_core.core.captcha.detector import CaptchaDetector
from scrapemirror_core.core.captcha.solver import CircuitBreaker
from scrapemirror_core.core.proxy.retry import SmartRetryHandler, RetryConfig, FailureType
from scrapemirror_core.core.proxy.geo import GeoTargetingManager


@pytest.fixture
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def proxy_pool():
    pool = ProxyPool(failure_threshold=3, cooldown_seconds=5)
    pool.add(ProxyConfig(
        url="http://scraperapi:KEY@proxy-server.scraperapi.com:8001",
        provider=ProxyProviderType.SCRAPER_API,
        country="us",
    ))
    pool.add(ProxyConfig(
        url="http://session-123&country=us:BRIGHT_KEY@zproxy.lum-superproxy.io:22225",
        provider=ProxyProviderType.BRIGHT_DATA,
        country="gb",
    ))
    return pool


@pytest.fixture
def token_bucket():
    return TokenBucket(requests_per_second=2.0, burst_size=4)


@pytest.fixture
def multi_domain_limiter():
    return MultiDomainRateLimiter(global_rps=5.0, global_burst=10)


@pytest.fixture
def fingerprint_generator():
    return FingerprintGenerator(seed=42)


@pytest.fixture
def captcha_detector():
    return CaptchaDetector()


@pytest.fixture
def circuit_breaker():
    return CircuitBreaker(failure_threshold=3, cooldown_seconds=5.0)


@pytest.fixture
def retry_handler():
    return SmartRetryHandler(RetryConfig(max_attempts=3))


@pytest.fixture
def geo_manager():
    return GeoTargetingManager()

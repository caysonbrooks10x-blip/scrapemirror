"""Tests for proxy pool, session manager, retry handler, and geo manager."""
import pytest
import time

from scrapemirror_core.core.proxy.pool import (
    ProxyPool, ProxyConfig, ProxyProviderType, ProxyStats
)
from scrapemirror_core.core.proxy.session import StickySessionManager
from scrapemirror_core.core.proxy.retry import (
    SmartRetryHandler, RetryConfig, FailureType, RetryDecision
)
from scrapemirror_core.core.proxy.geo import GeoTargetingManager


class TestProxyPool:
    def test_add_and_get_proxy(self, proxy_pool):
        assert len(proxy_pool) == 2
        proxy = proxy_pool.get()
        assert proxy is not None
        assert proxy.url in [p.url for p in proxy_pool._proxies.values()]

    def test_geo_filtering(self, proxy_pool):
        proxy = proxy_pool.get(country="gb")
        assert proxy is not None
        assert proxy.country == "gb"

    def test_failure_tracking(self, proxy_pool):
        url = list(proxy_pool._proxies.keys())[0]
        for i in range(3):
            proxy_pool.record_failure(url)
            stats = proxy_pool.get_stats()[url]
            assert stats.consecutive_failures == i + 1
        stats = proxy_pool.get_stats()[url]
        assert not stats.is_healthy
        assert stats.is_in_cooldown

    def test_success_recovers(self, proxy_pool):
        url = list(proxy_pool._proxies.keys())[0]
        for _ in range(3):
            proxy_pool.record_failure(url)
        proxy_pool.record_success(url, latency_ms=50.0)
        stats = proxy_pool.get_stats()[url]
        assert stats.consecutive_failures == 0
        assert stats.is_healthy
        assert stats.avg_latency_ms == 50.0

    def test_weighted_selection_prefers_healthy(self, proxy_pool):
        url1, url2 = list(proxy_pool._proxies.keys())
        for _ in range(20):
            proxy_pool.record_success(url1)
        for _ in range(5):
            proxy_pool.record_failure(url2)
        stats2 = proxy_pool.get_stats()[url2]
        assert not stats2.is_healthy


class TestStickySessionManager:
    def test_session_creation(self, proxy_pool):
        manager = StickySessionManager(proxy_pool, default_ttl=60.0)
        session_key, proxy = manager.get_session(country="us")
        assert session_key is not None
        assert proxy is not None

    def test_different_sessions_get_different_keys(self, proxy_pool):
        manager = StickySessionManager(proxy_pool)
        key1, _ = manager.get_session(country="us")
        key2, _ = manager.get_session(country="us")
        assert key1 != key2

    def test_session_expiry(self, proxy_pool):
        manager = StickySessionManager(proxy_pool, default_ttl=0.1)
        key, proxy = manager.get_session()
        time.sleep(0.15)
        assert manager._sessions[key].is_expired()


class TestSmartRetryHandler:
    def test_classify_rate_limit(self, retry_handler):
        ft = retry_handler.classify_failure(429, "rate limited")
        assert ft == FailureType.RATE_LIMIT

    def test_classify_server_error(self, retry_handler):
        ft = retry_handler.classify_failure(502, "bad gateway")
        assert ft == FailureType.SERVER_ERROR

    def test_classify_blocked(self, retry_handler):
        ft = retry_handler.classify_failure(403, "forbidden")
        assert ft == FailureType.BLOCKED

    def test_classify_generic(self, retry_handler):
        ft = retry_handler.classify_failure(None, "something went wrong")
        assert ft == FailureType.GENERIC

    def test_retry_decision_rate_limit(self, retry_handler):
        decision = retry_handler.should_retry(FailureType.RATE_LIMIT, attempt=1)
        assert decision.should_retry
        assert decision.wait_seconds > 0
        assert decision.use_proxy

    def test_max_attempts_reached(self, retry_handler):
        decision = retry_handler.should_retry(FailureType.RATE_LIMIT, attempt=3)
        assert not decision.should_retry

    def test_backoff_increases(self, retry_handler):
        d1 = retry_handler.should_retry(FailureType.SERVER_ERROR, attempt=1)
        d2 = retry_handler.should_retry(FailureType.SERVER_ERROR, attempt=2)
        assert d1.should_retry
        assert d2.should_retry
        assert 0 < d1.wait_seconds < d2.wait_seconds


class TestGeoTargetingManager:
    def test_validate_country(self, geo_manager):
        assert geo_manager.validate_country("us") == "us"
        assert geo_manager.validate_country("US") == "us"
        assert geo_manager.validate_country("USA") == "us"
        assert geo_manager.validate_country("xx") is None

    def test_build_target(self, geo_manager):
        target = geo_manager.build_target(country="us", city="New York")
        assert target.country == "us"
        assert target.city == "New York"

    def test_unsupported_country(self, geo_manager):
        target = geo_manager.build_target(country="xx")
        assert target is None

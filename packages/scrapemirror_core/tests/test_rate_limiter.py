"""Tests for rate limiting."""
import pytest
import time

from scrapemirror_core.core.rate_limiter.token_bucket import TokenBucket, MultiDomainRateLimiter, BucketConfig
from scrapemirror_core.core.rate_limiter.adaptive import AdaptiveRateLimiter


class TestTokenBucket:
    def test_acquire_non_blocking(self, token_bucket):
        for _ in range(4):
            assert token_bucket.acquire(blocking=False)
        assert not token_bucket.acquire(blocking=False)

    def test_token_refill_over_time(self):
        bucket = TokenBucket(requests_per_second=10.0, burst_size=1)
        assert bucket.acquire(blocking=False)
        assert not bucket.acquire(blocking=False)
        time.sleep(0.11)
        assert bucket.acquire(blocking=False)

    def test_blocking_acquire(self):
        bucket = TokenBucket(requests_per_second=2.0, burst_size=1)
        bucket.acquire()
        start = time.time()
        result = bucket.acquire(blocking=True, timeout=1.0)
        elapsed = time.time() - start
        assert result
        assert elapsed >= 0.4


class TestMultiDomainRateLimiter:
    def test_domain_specific_limits(self, multi_domain_limiter):
        multi_domain_limiter.set_limit("example.com", BucketConfig(requests_per_second=5.0, burst_size=10))
        stats = multi_domain_limiter.get_stats()
        assert "example.com" in stats

    def test_acquire_allows_requests(self, multi_domain_limiter):
        assert multi_domain_limiter.acquire("https://example.com/page1", blocking=False)
        assert multi_domain_limiter.acquire("https://example.com/page2", blocking=False)

    def test_unknown_domain_allowed(self, multi_domain_limiter):
        assert multi_domain_limiter.acquire("https://newsite.example/page", blocking=False)


class TestAdaptiveRateLimiter:
    def test_backoff_on_429(self):
        limiter = AdaptiveRateLimiter(initial_rps=1.0, max_rps=10.0)
        limiter.record_response("example.com", 429)
        state = limiter.get_state("example.com")
        assert state.current_rps <= 1.0
        assert state.consecutive_429s == 1

    def test_recovery_after_success(self):
        limiter = AdaptiveRateLimiter(initial_rps=0.5, max_rps=10.0)
        limiter.record_response("example.com", 429)
        limiter.record_response("example.com", 200, latency_ms=100)
        limiter.record_response("example.com", 200, latency_ms=100)
        state = limiter.get_state("example.com")
        assert state.consecutive_429s == 0

    def test_does_not_back_off_on_success(self):
        limiter = AdaptiveRateLimiter(initial_rps=1.0, max_rps=10.0)
        for _ in range(5):
            limiter.record_response("example.com", 200, latency_ms=50)
        state = limiter.get_state("example.com")
        assert state.consecutive_429s == 0
        assert state.is_backing_off is False

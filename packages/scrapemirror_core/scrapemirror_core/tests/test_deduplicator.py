"""Tests for deduplication engine."""
import pytest
from scrapemirror_core.incremental.deduplicator import Deduplicator, DedupStrategy, DedupResult


class TestDeduplicator:
    def setup_method(self):
        self.dedup = Deduplicator(strategy=DedupStrategy.URL_EXACT)

    def test_url_signature_normalization(self):
        """URL signatures should be normalized."""
        sig1 = self.dedup._url_signature("https://example.com/page")
        sig2 = self.dedup._url_signature("https://EXAMPLE.COM/page/")
        assert sig1 == sig2

    def test_url_exact_dedup(self):
        """Same URL should be detected as duplicate."""
        r1 = self.dedup.is_duplicate("https://example.com")
        assert not r1.is_duplicate  # First time seen

        self.dedup.mark_seen("https://example.com")

        r2 = self.dedup.is_duplicate("https://example.com")
        assert r2.is_duplicate

    def test_different_urls_not_dup(self):
        """Different URLs should not be duplicates."""
        self.dedup.mark_seen("https://example.com/page1")
        r = self.dedup.is_duplicate("https://example.com/page2")
        assert not r.is_duplicate

    def test_content_hash_dedup(self):
        """Same content should be deduped when using content_hash strategy."""
        dedup = Deduplicator(strategy=DedupStrategy.CONTENT_HASH)
        r1 = dedup.is_duplicate("https://example.com/1", content="Same content here")
        assert not r1.is_duplicate

        dedup.mark_seen("https://example.com/1", content="Same content here")

        r2 = dedup.is_duplicate("https://example.com/2", content="Same content here")
        assert r2.is_duplicate

    def test_simhash_similarity(self):
        """SimHash should detect similar content."""
        dedup = Deduplicator(
            strategy=DedupStrategy.SIMHASH,
            similarity_threshold=0.85,
        )

        c1 = "This is a long article about machine learning and artificial intelligence"
        c2 = "This is a long article about machine learning and deep neural networks"
        c3 = "Totally different content about cooking recipes"

        dedup.mark_seen("https://example.com/1", content=c1)

        r2 = dedup.is_duplicate("https://example.com/2", content=c2)
        r3 = dedup.is_duplicate("https://example.com/3", content=c3)

        # Similar content should be detected
        assert r2.is_duplicate or r2.similarity > 0.7
        # Different content should have lower similarity
        assert r3.similarity < 0.7

    def test_simhash_similarity_calculation(self):
        """SimHash similarity should be computed correctly."""
        from scrapemirror_core.incremental.deduplicator import Deduplicator

        # Same hash = 1.0 similarity
        sim = Deduplicator._simhash_similarity(0xFFFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF)
        assert sim == 1.0

        # Completely different = 0.0 similarity
        sim = Deduplicator._simhash_similarity(0xFFFFFFFFFFFFFFFF, 0x0000000000000000)
        assert sim == 0.0

    def test_mark_seen_caches(self):
        """mark_seen should populate internal cache."""
        self.dedup.mark_seen("https://example.com", content="test")
        # Key is URL signature, not original URL
        sig = self.dedup._url_signature("https://example.com")
        assert sig in self.dedup._cache

    def test_get_previous(self):
        """get_previous should return the last snapshot."""
        self.dedup.mark_seen("https://example.com", content="content")
        prev = self.dedup.get_previous("https://example.com")
        assert prev is not None
        assert prev["url"] == "https://example.com"

    def test_get_previous_unknown_url(self):
        """get_previous for unknown URL should return None."""
        assert self.dedup.get_previous("https://unknown.com") is None

    def test_clear(self):
        """clear should reset all state."""
        self.dedup.mark_seen("https://example.com")
        assert len(self.dedup._cache) > 0
        self.dedup.clear()
        assert len(self.dedup._cache) == 0

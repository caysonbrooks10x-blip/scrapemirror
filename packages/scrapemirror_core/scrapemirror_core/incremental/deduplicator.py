"""Deduplication engine — URL, content, and semantic dedup with SQLite/Redis backends."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Sequence

log = logging.getLogger(__name__)


class DedupStrategy(str, Enum):
    URL_EXACT = "url_exact"
    CONTENT_HASH = "content_hash"
    SIMHASH = "simhash"
    SIMILARITY = "similarity"


@dataclass
class DedupResult:
    is_duplicate: bool
    original_url: Optional[str]
    similarity: float
    dedup_method: str
    url_signature: str


class Deduplicator:
    """
    Multi-strategy deduplication for scraped data.
    Supports URL dedup, content hash dedup, and semantic similarity dedup.
    """

    def __init__(
        self,
        strategy: DedupStrategy = DedupStrategy.CONTENT_HASH,
        similarity_threshold: float = 0.85,
        cache_backend: str = "sqlite",
    ):
        self.strategy = strategy
        self.similarity_threshold = similarity_threshold
        self._cache: dict[str, Any] = {}
        self._sqlite_conn = None
        self._redis_client = None

        if cache_backend == "sqlite":
            self._init_sqlite()
        elif cache_backend == "redis":
            self._init_redis()

        # For simhash
        self._simhash_index: dict[str, int] = {}

    def _init_sqlite(self):
        try:
            import sqlite3
            self._sqlite_conn = sqlite3.connect(":memory:")
            self._sqlite_conn.execute("""
                CREATE TABLE IF NOT EXISTS seen_items (
                    url_signature TEXT PRIMARY KEY,
                    url TEXT,
                    content_hash TEXT,
                    simhash INTEGER,
                    first_seen REAL,
                    last_seen REAL
                )
            """)
            self._sqlite_conn.execute("CREATE INDEX IF NOT EXISTS idx_hash ON seen_items(content_hash)")
        except Exception as e:
            log.warning(f"deduplicator: sqlite init failed — {e}")

    def _init_redis(self):
        try:
            import redis
            self._redis_client = redis.Redis(host="localhost", port=6379, decode_responses=True)
            self._redis_client.ping()
        except Exception:
            self._redis_client = None
            log.warning("deduplicator: redis unavailable, falling back to in-memory")

    # --- Public API ---

    def is_duplicate(
        self,
        url: str,
        content: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> DedupResult:
        """
        Check if URL/content has been seen before.
        Returns DedupResult with details.
        """
        url_sig = self._url_signature(url)
        content_hash = self._content_hash(content) if content else None

        if self.strategy == DedupStrategy.URL_EXACT:
            return self._check_url_exact(url_sig, url)

        elif self.strategy == DedupStrategy.CONTENT_HASH:
            return self._check_content_hash(url_sig, content_hash, url)

        elif self.strategy == DedupStrategy.SIMHASH:
            return self._check_simhash(url_sig, content, url)

        return DedupResult(
            is_duplicate=False,
            original_url=None,
            similarity=0.0,
            dedup_method="none",
            url_signature=url_sig,
        )

    def mark_seen(
        self,
        url: str,
        content: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> None:
        """Record that we've seen this URL/content."""
        url_sig = self._url_signature(url)
        content_hash = self._content_hash(content) if content else None
        now = time.time()

        # Compute simhash if needed
        simhash = None
        if self.strategy in (DedupStrategy.SIMHASH, DedupStrategy.SIMILARITY) and content:
            simhash = self._compute_simhash(content)
            self._simhash_index[url_sig] = simhash

        if self._sqlite_conn:
            self._sqlite_conn.execute("""
                INSERT OR REPLACE INTO seen_items
                (url_signature, url, content_hash, simhash, first_seen, last_seen)
                VALUES (?, ?, ?, ?, COALESCE((SELECT first_seen FROM seen_items WHERE url_signature=?), ?), ?)
            """, (url_sig, url, content_hash, simhash, url_sig, now, now))
            self._sqlite_conn.commit()

        if self._redis_client:
            key = f"scrapemirror:dedup:{url_sig}"
            self._redis_client.hset(key, mapping={
                "url": url,
                "content_hash": content_hash or "",
                "first_seen": now,
                "last_seen": now,
            })
            self._redis_client.expire(key, 86400 * 30)

        self._cache[url_sig] = {
            "url": url,
            "content_hash": content_hash,
            "simhash": simhash,
            "first_seen": now,
        }

    def get_previous(
        self,
        url: str,
    ) -> Optional[dict]:
        """Get the previous crawl snapshot for this URL."""
        url_sig = self._url_signature(url)
        return self._cache.get(url_sig)

    def clear(self) -> None:
        """Clear all deduplication state."""
        self._cache.clear()
        self._simhash_index.clear()
        if self._sqlite_conn:
            self._sqlite_conn.execute("DELETE FROM seen_items")

    # --- Internal Methods ---

    def _url_signature(self, url: str) -> str:
        """Normalize and hash URL for consistent dedup."""
        normalized = url.strip().lower()
        normalized = normalized.split("?")[0]
        if normalized.endswith("/"):
            normalized = normalized[:-1]
        return hashlib.sha256(normalized.encode()).hexdigest()[:32]

    def _content_hash(self, content: Optional[str]) -> Optional[str]:
        if not content:
            return None
        return hashlib.sha256(content.encode()).hexdigest()[:32]

    def _check_url_exact(self, url_sig: str, url: str) -> DedupResult:
        seen = url_sig in self._cache
        if not seen and self._sqlite_conn:
            row = self._sqlite_conn.execute(
                "SELECT url FROM seen_items WHERE url_signature=?", (url_sig,)
            ).fetchone()
            seen = row is not None

        return DedupResult(
            is_duplicate=seen,
            original_url=url if seen else None,
            similarity=1.0 if seen else 0.0,
            dedup_method="url_exact",
            url_signature=url_sig,
        )

    def _check_content_hash(self, url_sig: str, content_hash: Optional[str], url: str) -> DedupResult:
        seen_url = url_sig in self._cache
        if not seen_url and self._sqlite_conn:
            row = self._sqlite_conn.execute(
                "SELECT url FROM seen_items WHERE content_hash=? AND url!=?",
                (content_hash, url)
            ).fetchone()
            seen_url = row is not None

        return DedupResult(
            is_duplicate=seen_url,
            original_url=url if seen_url else None,
            similarity=1.0 if seen_url else 0.0,
            dedup_method="content_hash",
            url_signature=url_sig,
        )

    def _check_simhash(self, url_sig: str, content: Optional[str], url: str) -> DedupResult:
        if not content:
            return DedupResult(False, None, 0.0, "simhash", url_sig)

        new_simhash = self._compute_simhash(content)
        most_similar_sig = None
        max_similarity = 0.0

        for sig, existing_hash in self._simhash_index.items():
            sim = self._simhash_similarity(new_simhash, existing_hash)
            if sim > max_similarity:
                max_similarity = sim
                most_similar_sig = sig

        is_dup = max_similarity >= self.similarity_threshold
        return DedupResult(
            is_duplicate=is_dup,
            original_url=self._cache.get(most_similar_sig, {}).get("url") if is_dup else None,
            similarity=max_similarity,
            dedup_method="simhash",
            url_signature=url_sig,
        )

    def _compute_simhash(self, content: str, features: int = 64) -> int:
        """Compute SimHash for content similarity detection."""
        import struct
        words = content.lower().split()
        hashes = [hash(word) for word in words if len(word) > 2]

        if not hashes:
            return 0

        v = [0] * features
        for h in hashes:
            for i in range(features):
                bit = (h >> i) & 1
                v[i] += 1 if bit else -1

        result = 0
        for i in range(features):
            if v[i] > 0:
                result |= (1 << i)
        return result

    @staticmethod
    def _simhash_similarity(a: int, b: int) -> float:
        """Compute Hamming distance similarity between two 64-bit hashes."""
        xor = a ^ b
        distance = bin(xor).count("1")
        return 1.0 - (distance / 64.0)

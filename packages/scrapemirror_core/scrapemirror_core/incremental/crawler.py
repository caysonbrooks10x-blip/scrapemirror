"""Incremental crawler — crawl-only-changed strategy with snapshot diffing."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum

from .deduplicator import Deduplicator, DedupResult

log = logging.getLogger(__name__)


class ChangeType(str, Enum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"


@dataclass
class CrawlSnapshot:
    """A snapshot of crawled data at a point in time."""
    url: str
    timestamp: float
    content_hash: str
    content_length: int
    data: dict
    version: int = 1

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "timestamp": self.timestamp,
            "content_hash": self.content_hash,
            "content_length": self.content_length,
            "data": self.data,
            "version": self.version,
        }


@dataclass
class Change:
    url: str
    change_type: ChangeType
    old_data: Optional[dict] = None
    new_data: Optional[dict] = None
    changed_fields: list[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


class ChangeDetector:
    """
    Detects changes between crawl snapshots using field-level diffing.
    Used by IncrementalCrawler to only emit changed items.
    """

    def __init__(self, field_paths: Optional[list[str]] = None):
        """
        Args:
            field_paths: JSONPath-like field names to track for changes.
                        If None, uses content hash comparison.
        """
        self.field_paths = field_paths or []
        self._previous: dict[str, dict] = {}

    def detect(
        self,
        url: str,
        new_data: dict,
    ) -> Change:
        """
        Compare new data against previous snapshot.
        Returns a Change object describing what changed.
        """
        old_data = self._previous.get(url)
        self._previous[url] = new_data.copy()

        if old_data is None:
            return Change(
                url=url,
                change_type=ChangeType.ADDED,
                new_data=new_data,
            )

        if self.field_paths:
            changed_fields = []
            for path in self.field_paths:
                old_val = self._get_nested(old_data, path)
                new_val = self._get_nested(new_data, path)
                if old_val != new_val:
                    changed_fields.append(path)

            if changed_fields:
                return Change(
                    url=url,
                    change_type=ChangeType.MODIFIED,
                    old_data=old_data,
                    new_data=new_data,
                    changed_fields=changed_fields,
                )
            else:
                return Change(url=url, change_type=ChangeType.UNCHANGED)

        else:
            # Content hash comparison
            old_hash = hashlib.sha256(json.dumps(old_data, sort_keys=True).encode()).hexdigest()
            new_hash = hashlib.sha256(json.dumps(new_data, sort_keys=True).encode()).hexdigest()

            if old_hash == new_hash:
                return Change(url=url, change_type=ChangeType.UNCHANGED)
            return Change(
                url=url,
                change_type=ChangeType.MODIFIED,
                old_data=old_data,
                new_data=new_data,
                changed_fields=list(set(new_data.keys()) ^ set(old_data.keys())),
            )

    def _get_nested(self, data: dict, path: str) -> Any:
        keys = path.split(".")
        val = data
        for k in keys:
            if isinstance(val, dict):
                val = val.get(k)
            else:
                return None
        return val


class IncrementalCrawler:
    """
    Smart crawler that only processes changed content.
    - Skips URLs that haven't changed since last crawl
    - Tracks item versions and emits only new/modified items
    - Supports configurable crawl intervals per item
    """

    def __init__(
        self,
        fetcher=None,
        deduplicator: Optional[Deduplicator] = None,
        change_detector: Optional[ChangeDetector] = None,
        crawl_interval_hours: float = 24.0,
    ):
        self.fetcher = fetcher
        self.dedup = deduplicator or Deduplicator()
        self.change_detector = change_detector or ChangeDetector()
        self.crawl_interval_hours = crawl_interval_hours

        self._snapshots: dict[str, CrawlSnapshot] = {}
        self._pending_urls: list[str] = []
        self._stats = {
            "total_crawled": 0,
            "skipped_unchanged": 0,
            "new_items": 0,
            "modified_items": 0,
        }

    def add_url(self, url: str) -> None:
        """Queue a URL for the next crawl cycle."""
        if url not in self._pending_urls:
            self._pending_urls.append(url)

    def should_crawl(self, url: str) -> bool:
        """Check if URL should be crawled based on interval."""
        snapshot = self._snapshots.get(url)
        if snapshot is None:
            return True
        age_hours = (time.time() - snapshot.timestamp) / 3600
        return age_hours >= self.crawl_interval_hours

    async def crawl_and_diff(
        self,
        url: str,
        extractor: Any = None,
    ) -> tuple[CrawlSnapshot, Optional[Change]]:
        """
        Crawl a URL and detect changes vs the previous snapshot.
        Returns (snapshot, change).
        """
        if not self.should_crawl(url):
            log.info(f"incremental: skipping {url} (within interval)")
            self._stats["skipped_unchanged"] += 1
            snapshot = self._snapshots[url]
            return snapshot, None

        # Fetch
        if self.fetcher:
            result = await self.fetcher.fetch(url)
            content = result.get("content", "")
        else:
            content = ""

        # Extract data
        if extractor and content:
            extracted = await extractor.extract(content)
        else:
            extracted = {"url": url, "content": content[:500]}

        # Check dedup
        dedup_result = self.dedup.is_duplicate(url, content)

        # Detect change
        change = self.change_detector.detect(url, extracted)

        # Create snapshot
        snapshot = CrawlSnapshot(
            url=url,
            timestamp=time.time(),
            content_hash=hashlib.sha256(content.encode()).hexdigest()[:16],
            content_length=len(content),
            data=extracted,
            version=(self._snapshots[url].version + 1 if url in self._snapshots else 1),
        )
        self._snapshots[url] = snapshot
        self._stats["total_crawled"] += 1

        if change.change_type == ChangeType.ADDED:
            self._stats["new_items"] += 1
        elif change.change_type == ChangeType.MODIFIED:
            self._stats["modified_items"] += 1

        return snapshot, change

    async def crawl_batch(
        self,
        urls: list[str],
        extractor: Any = None,
    ) -> list[tuple[CrawlSnapshot, Optional[Change]]]:
        """Crawl multiple URLs concurrently."""
        tasks = [self.crawl_and_diff(url, extractor) for url in urls]
        return await asyncio.gather(*tasks)

    @property
    def stats(self) -> dict:
        return {
            **self._stats,
            "pending_urls": len(self._pending_urls),
            "tracked_urls": len(self._snapshots),
        }

    def export_snapshots(self) -> list[dict]:
        """Export all snapshots as JSON-serializable dicts."""
        return [s.to_dict() for s in self._snapshots.values()]

    def import_snapshots(self, snapshots: list[dict]) -> None:
        """Load snapshots from a previous export."""
        for s in snapshots:
            self._snapshots[s["url"]] = CrawlSnapshot(**s)

"""Incremental crawl + deduplication — change detection and data versioning."""
from .deduplicator import Deduplicator, DedupResult
from .crawler import IncrementalCrawler, CrawlSnapshot, ChangeDetector

__all__ = ["Deduplicator", "DedupResult", "IncrementalCrawler", "CrawlSnapshot", "ChangeDetector"]

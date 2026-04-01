"""Base site adapter and context for site-specific scraping logic."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional, Any
from abc import ABC, abstractmethod


class SiteAdapter(ABC):
    """Base class for site-specific adapters."""

    SITE_NAME: str = "unknown"
    BASE_URL: str = ""
    DEFAULT_RPS: float = 0.5

    @abstractmethod
    def extract(self, context: ScrapeContext) -> dict:
        """Extract structured data from the scraped content."""
        pass

    def get_rate_limit(self) -> float:
        return self.DEFAULT_RPS

    def requires_auth(self) -> bool:
        return False


class ScrapeContext:
    """Context passed to site adapters during scraping."""
    def __init__(self, url: str, content: Any, metadata: dict = None):
        self.url = url
        self.content = content
        self.metadata = metadata or {}
        self.start_time = time.time()
        self.authenticated = False
        self.requires_login = False
        self.data_extracted: dict = {}

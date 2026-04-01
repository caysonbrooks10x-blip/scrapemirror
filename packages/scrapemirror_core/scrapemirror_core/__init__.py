"""ScrapeMirror — free, scalable, AI-powered web scraping framework."""
__version__ = "1.0.0"
__author__ = "ScrapeMirror"

from .scraper import ScrapeMirror, ScrapeResult
from .core.proxy_scraper import ProxyScraper, FreeProxyRotator
from .core.scheduler import ScrapeScheduler
from .core.webhooks import WebhookManager
from .core.events.workflow import WorkflowEngine
from .core.templates import BUILT_IN_TEMPLATES, TemplateRegistry
from .core.extraction import OllamaExtractor
from .incremental import IncrementalCrawler, Deduplicator
from .crawler.autoscaling import AutoscalingPool

__all__ = [
    "ScrapeMirror",
    "ScrapeResult",
    "ProxyScraper",
    "FreeProxyRotator",
    "ScrapeScheduler",
    "WebhookManager",
    "WorkflowEngine",
    "BUILT_IN_TEMPLATES",
    "TemplateRegistry",
    "OllamaExtractor",
    "IncrementalCrawler",
    "Deduplicator",
    "AutoscalingPool",
]

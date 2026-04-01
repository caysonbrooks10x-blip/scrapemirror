"""Site-specific adapters — Twitter, Reddit, Amazon, LinkedIn, GitHub."""
from .base import SiteAdapter, ScrapeContext
from .twitter import TwitterAdapter
from .reddit import RedditAdapter
from .amazon import AmazonAdapter
from .linkedin import LinkedInAdapter
from .github import GitHubAdapter

__all__ = [
    "SiteAdapter", "ScrapeContext",
    "TwitterAdapter", "RedditAdapter", "AmazonAdapter",
    "LinkedInAdapter", "GitHubAdapter",
]

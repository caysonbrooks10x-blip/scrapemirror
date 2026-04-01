"""Reddit adapter — extracts posts, comments, votes, and subreddit data."""
from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from .base import SiteAdapter, ScrapeContext


class RedditAdapter(SiteAdapter):
    """Adapter for reddit.com."""

    SITE_NAME = "reddit"
    BASE_URL = "https://reddit.com"
    DEFAULT_RPS = 1.0

    def extract(self, context: ScrapeContext) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(context.content, "html.parser")
        return {
            "subreddit": self._extract_subreddit(context.url),
            "posts": self._extract_posts(soup),
            "sort": self._extract_sort(context.url),
        }

    def _extract_subreddit(self, url: str) -> Optional[str]:
        parts = urlparse(url).path.strip("/").split("/")
        if not parts:
            return None
        if parts[0] == "r" and len(parts) > 1:
            return parts[1]
        if parts[0].startswith("r/"):
            return parts[0][2:]
        return None

    def _extract_posts(self, soup) -> list[dict]:
        posts = []
        for article in soup.select("article[data-testid='post']"):
            try:
                post = {
                    "id": article.get("data-post-id", ""),
                    "title": self._get_text(article, "[data-testid='post-title']"),
                    "score": self._get_num(article, "[data-testid='vote-arrows']"),
                    "num_comments": self._get_num(article, "[data-testid='comments-page-link-num-comments']"),
                    "author": self._get_text(article, "[data-testid='post-author']"),
                    "subreddit": self._get_text(article, "[data-testid='subreddit-name']"),
                    "created": article.select_one("time").get("datetime") if article.select_one("time") else None,
                    "is_video": bool(article.select_one("video")),
                }
                posts.append(post)
            except Exception:
                continue
        return posts

    def _extract_sort(self, url: str) -> str:
        for sort in ["hot", "new", "top", "rising", "controversial"]:
            if f"/{sort}" in url:
                return sort
        return "hot"

    def _get_text(self, soup, selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(strip=True) if el else ""

    def _get_num(self, soup, selector: str) -> int:
        el = soup.select_one(selector)
        if not el:
            return 0
        try:
            return int(el.get_text(strip=True).replace(",", ""))
        except ValueError:
            return 0

    def requires_auth(self) -> bool:
        return False

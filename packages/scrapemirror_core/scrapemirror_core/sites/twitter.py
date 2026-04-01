"""Twitter/X adapter — handles Twitter's heavy JS SPA and rate limits."""
from __future__ import annotations

import re
from typing import Optional

from .base import SiteAdapter, ScrapeContext


class TwitterAdapter(SiteAdapter):
    """Adapter for twitter.com / x.com."""

    SITE_NAME = "twitter"
    BASE_URL = "https://twitter.com"
    DEFAULT_RPS = 0.3

    USERNAME_PATTERN = re.compile(r'twitter\.com/([^/?]+)')

    def extract(self, context: ScrapeContext) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(context.content, "html.parser")
        return {
            "username": self._extract_username(context.url),
            "tweets": self._extract_tweets(soup),
            "profile": self._extract_profile(soup),
        }

    def _extract_username(self, url: str) -> Optional[str]:
        if m := self.USERNAME_PATTERN.search(url):
            return m.group(1)
        return None

    def _extract_tweets(self, soup) -> list[dict]:
        tweets = []
        for article in soup.select("article[data-testid='tweet']"):
            try:
                tweet = {
                    "id": article.get("data-tweet-id", ""),
                    "text": self._get_text(article, "[data-testid='tweetText']"),
                    "replies": self._count(article, "[data-testid='reply']"),
                    "retweets": self._count(article, "[data-testid='retweet']"),
                    "likes": self._count(article, "[data-testid='like']"),
                    "time": article.select_one("time").get("datetime") if article.select_one("time") else None,
                    "images": len(article.select('img[src*="media"]')),
                    "videos": len(article.select("video")),
                }
                tweets.append(tweet)
            except Exception:
                continue
        return tweets

    def _get_text(self, soup, selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(strip=True) if el else ""

    def _count(self, article, selector: str) -> int:
        el = article.select_one(selector)
        if el is None:
            return 0
        text = (el.get("aria-label") or el.get_text(strip=True) or "0")
        return self._parse_count(text)

    @staticmethod
    def _parse_count(text: str) -> int:
        text = text.strip().replace(",", "")
        multipliers = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
        for suffix, mult in multipliers.items():
            if suffix in text.upper():
                try:
                    return int(float(text.upper().replace(suffix, "")) * mult)
                except ValueError:
                    return 0
        try:
            return int(text)
        except ValueError:
            return 0

    def _extract_profile(self, soup) -> dict:
        name_el = soup.select_one("[data-testid='UserName']")
        bio_el = soup.select_one("[data-testid='UserDescription']")
        following_el = soup.select_one("a[href$='/following'] span")
        followers_el = soup.select_one("a[href$='/followers'] span")
        return {
            "name": name_el.get_text(strip=True) if name_el else "",
            "bio": bio_el.get_text(strip=True) if bio_el else "",
            "following": self._parse_count(following_el.get_text() if following_el else "0"),
            "followers": self._parse_count(followers_el.get_text() if followers_el else "0"),
        }

    def requires_auth(self) -> bool:
        return False

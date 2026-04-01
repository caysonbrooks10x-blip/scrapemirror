"""Amazon adapter — handles product pages, reviews, search results."""
from __future__ import annotations

import re
from typing import Optional

from .base import SiteAdapter, ScrapeContext


class AmazonAdapter(SiteAdapter):
    """Adapter for amazon.com."""

    SITE_NAME = "amazon"
    BASE_URL = "https://amazon.com"
    DEFAULT_RPS = 0.2

    def extract(self, context: ScrapeContext) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(context.content, "html.parser")
        page_type = self._detect_page_type(soup)
        if page_type == "product":
            return self._extract_product(soup, context.url)
        elif page_type == "search":
            return self._extract_search(soup)
        return {"type": page_type}

    def _detect_page_type(self, soup) -> str:
        if soup.select_one("#dp-container"):
            return "product"
        if soup.select_one("[data-asin]"):
            return "search"
        return "unknown"

    def _extract_product(self, soup, url: str) -> dict:
        return {
            "type": "product",
            "asin": self._extract_asin(url),
            "title": self._get_text(soup, "#productTitle"),
            "price": self._get_price(soup),
            "rating": self._get_text(soup, "i.a-icon-star .a-icon-alt"),
            "reviews_count": self._get_text(soup, "#acrCustomerReviewText"),
            "brand": self._get_text(soup, "#bylineInfo"),
            "features": [el.get_text(strip=True) for el in soup.select("#feature-bullets li")],
            "top_review": self._extract_top_review(soup),
        }

    def _extract_asin(self, url: str) -> Optional[str]:
        if m := re.search(r'/dp/([A-Z0-9]{10})', url):
            return m.group(1)
        return None

    def _extract_search(self, soup) -> dict:
        products = []
        for item in soup.select("[data-asin]"):
            asin = item.get("data-asin", "")
            if not asin:
                continue
            products.append({
                "asin": asin,
                "title": self._get_text(item, "h2"),
                "price": self._get_price_in_node(item),
                "rating": self._get_text(item, ".a-icon-star .a-icon-alt"),
                "prime": bool(item.select_one(".prime")),
            })
        return {"type": "search", "products": products}

    def _extract_top_review(self, soup):
        review = soup.select_one("[data-hook='review']")
        if not review:
            return None
        return {
            "title": self._get_text(review, "[data-hook='review-title']"),
            "rating": self._get_text(review, "[data-hook='review-star-rating']"),
            "body": self._get_text(review, "[data-hook='review-body']"),
        }

    def _get_asin(self, url: str) -> Optional[str]:
        if m := re.search(r'/dp/([A-Z0-9]{10})', url):
            return m.group(1)
        return None

    def _get_text(self, soup, selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(strip=True) if el else ""

    def _get_price(self, soup) -> Optional[str]:
        el = soup.select_one(".a-price .a-offscreen")
        return el.get_text(strip=True) if el else None

    def _get_price_in_node(self, node) -> Optional[str]:
        el = node.select_one(".a-price .a-offscreen")
        return el.get_text(strip=True) if el else None

    def requires_auth(self) -> bool:
        return False

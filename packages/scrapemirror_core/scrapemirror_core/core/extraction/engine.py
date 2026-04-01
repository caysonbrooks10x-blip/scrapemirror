import hashlib
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import parsel
import trafilatura
from markdownify import markdownify

from ..observability.logging import get_logger

log = get_logger(__name__)


@dataclass
class ExtractionResult:
    markdown: str | None
    text: str | None
    structured: dict | None
    title: str | None
    links: list[str]
    content_hash: str


class ExtractionEngine:
    def extract_markdown(self, html: str, url: str = "") -> str:
        """Extract clean readable markdown from HTML using trafilatura + markdownify."""
        try:
            extracted = trafilatura.extract(
                html, url=url, include_links=True, output_format="markdown"
            )
            if extracted:
                return extracted
        except Exception as e:
            log.warning("trafilatura_failed", error=str(e))
        return markdownify(html, strip=["script", "style"], heading_style="ATX")

    def extract_text(self, html: str, url: str = "") -> str:
        """Extract plain text."""
        try:
            text = trafilatura.extract(html, url=url, include_links=False)
            if text:
                return text
        except Exception:
            pass
        sel = parsel.Selector(text=html)
        return " ".join(sel.css("body *::text").getall())

    def extract_title(self, html: str) -> str | None:
        sel = parsel.Selector(text=html)
        title = sel.css("title::text").get()
        if not title:
            title = sel.css("h1::text").get()
        return title.strip() if title else None

    def extract_links(self, html: str, base_url: str = "") -> list[str]:
        sel = parsel.Selector(text=html)
        hrefs = sel.css("a[href]::attr(href)").getall()
        links = []
        for href in hrefs:
            href = href.strip()
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                if base_url and href.startswith("/"):
                    href = urljoin(base_url, href)
                links.append(href)
        return list(set(links))

    def extract_css(self, html: str, selectors: dict[str, str]) -> dict[str, Any]:
        """Extract fields using CSS selectors. selectors = {field: "css-selector"}"""
        sel = parsel.Selector(text=html)
        result = {}
        for field, selector in selectors.items():
            if "::attr(" in selector:
                values = sel.css(selector).getall()
                result[field] = values[0] if len(values) == 1 else values
            else:
                values = sel.css(f"{selector}::text").getall()
                result[field] = (
                    values[0].strip() if len(values) == 1 else [v.strip() for v in values]
                )
        return result

    def extract_xpath(self, html: str, selectors: dict[str, str]) -> dict[str, Any]:
        """Extract fields using XPath selectors."""
        sel = parsel.Selector(text=html)
        result = {}
        for field, xpath in selectors.items():
            values = sel.xpath(xpath).getall()
            result[field] = values[0].strip() if len(values) == 1 else [v.strip() for v in values]
        return result

    def compute_content_hash(self, text: str) -> str:
        normalized = re.sub(r"\s+", " ", text.strip())
        return hashlib.sha256(normalized.encode()).hexdigest()

    def full_extract(
        self, html: str, url: str = "", config: dict | None = None
    ) -> ExtractionResult:
        config = config or {}
        markdown = self.extract_markdown(html, url)
        text = self.extract_text(html, url)
        title = self.extract_title(html)
        links = self.extract_links(html, url)
        content_hash = self.compute_content_hash(text or "")

        structured = None
        method = config.get("extraction_method", "auto")
        if method == "css" and "css_selectors" in config:
            structured = self.extract_css(html, config["css_selectors"])
        elif method == "xpath" and "xpath_selectors" in config:
            structured = self.extract_xpath(html, config["xpath_selectors"])

        return ExtractionResult(
            markdown=markdown,
            text=text,
            structured=structured,
            title=title,
            links=links,
            content_hash=content_hash,
        )

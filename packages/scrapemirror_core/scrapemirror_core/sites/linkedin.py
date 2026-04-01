"""LinkedIn adapter — profile, company, and job listing extraction."""
from __future__ import annotations

from .base import SiteAdapter, ScrapeContext


class LinkedInAdapter(SiteAdapter):
    """Adapter for linkedin.com."""

    SITE_NAME = "linkedin"
    BASE_URL = "https://linkedin.com"
    DEFAULT_RPS = 0.2

    def extract(self, context: ScrapeContext) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(context.content, "html.parser")
        if "/company/" in context.url:
            return self._extract_company(soup)
        elif "/in/" in context.url:
            return self._extract_profile(soup)
        elif "/jobs/" in context.url:
            return self._extract_jobs(soup)
        return {}

    def _extract_profile(self, soup) -> dict:
        return {
            "type": "profile",
            "name": self._get_text(soup, ".pv-top-card .text-heading-xlarge"),
            "headline": self._get_text(soup, ".pv-top-card .text-body-medium"),
            "location": self._get_text(soup, ".pv-top-card .pv-top-card--list-bullet"),
            "about": self._get_text(soup, "#about-section .pv-shared-text-with-higher-visibility"),
            "skills": [el.get_text(strip=True) for el in soup.select(".pv-skill-category-entity .pv-text-link")],
        }

    def _extract_company(self, soup) -> dict:
        return {
            "type": "company",
            "name": self._get_text(soup, ".org-top-card .org-page-title"),
            "tagline": self._get_text(soup, ".org-top-card__summary-description"),
            "industry": self._get_text(soup, ".org-top-card .pv-entity__industry"),
            "description": self._get_text(soup, ".org-about-us-organization-description"),
        }

    def _extract_jobs(self, soup) -> list[dict]:
        return [
            {
                "title": self._get_text(el, ".job-card-container__link"),
                "company": self._get_text(el, ".job-card-container__company-name"),
                "location": self._get_text(el, ".job-card-container__metadata-item"),
            }
            for el in soup.select(".job-card-container")
        ]

    def _get_text(self, soup, selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(strip=True) if el else ""

    def requires_auth(self) -> bool:
        return True

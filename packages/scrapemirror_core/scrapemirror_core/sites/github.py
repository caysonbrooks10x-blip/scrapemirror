"""GitHub adapter — repositories, profiles, issues, and code search."""
from __future__ import annotations

from .base import SiteAdapter, ScrapeContext


class GitHubAdapter(SiteAdapter):
    """Adapter for github.com."""

    SITE_NAME = "github"
    BASE_URL = "https://github.com"
    DEFAULT_RPS = 1.0

    def extract(self, context: ScrapeContext) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(context.content, "html.parser")
        if "/search" in context.url:
            return self._extract_search(soup)
        elif context.url.count("/") >= 4:
            return self._extract_repo(soup, context.url)
        elif "/issues" in context.url:
            return self._extract_issues(soup)
        else:
            return self._extract_profile(soup, context.url)

    def _extract_profile(self, soup, url: str) -> dict:
        parts = url.strip("/").split("/")
        username = parts[-1] if parts else ""
        return {
            "type": "profile",
            "username": username,
            "name": self._get_text(soup, ".p-name"),
            "bio": self._get_text(soup, ".p-note"),
            "location": self._get_text(soup, ".p-label"),
            "company": self._get_text(soup, ".p-org"),
            "repos_count": self._get_text(soup, ".Counter"),
            "pinned_repos": self._extract_pinned_repos(soup),
        }

    def _extract_repo(self, soup, url: str) -> dict:
        parts = url.strip("/").split("/")
        owner, repo = parts[-2], parts[-1]
        return {
            "type": "repo",
            "owner": owner,
            "repo": repo,
            "description": self._get_text(soup, ".f4"),
            "language": self._get_text(soup, "[itemprop='programmingLanguage']"),
            "stars": self._get_text(soup, ".social-count"),
            "forks": self._get_text(soup, ".fork-count"),
            "topics": [el.get_text(strip=True) for el in soup.select(".topic-tag")],
        }

    def _extract_issues(self, soup) -> list[dict]:
        return [
            {
                "title": self._get_text(el, ".issue-title"),
                "state": self._get_attr(el, ".State", "title"),
                "author": self._get_text(el, ".issue-meta-cell a"),
                "labels": [l.get("title", "") for l in el.select(".IssueLabel")],
            }
            for el in soup.select(".issues-listing__row")
        ]

    def _extract_search(self, soup) -> dict:
        repos = []
        for item in soup.select(".repo-list-item"):
            try:
                href = item.select_one("a")["href"]
                repos.append({
                    "name": href.strip("/"),
                    "description": self._get_text(item, ".repo-list-description"),
                    "language": self._get_text(item, "[itemprop='programmingLanguage']"),
                    "stars": self._get_text(item, ".stars"),
                })
            except Exception:
                continue
        return {"type": "search", "results": repos}

    def _extract_pinned_repos(self, soup) -> list[dict]:
        return [
            {
                "name": self._get_text(el, ".mb-1 a"),
                "description": self._get_text(el, ".pinned-repo-description"),
                "language": self._get_text(el, "[itemprop='programmingLanguage']"),
            }
            for el in soup.select(".pinned-repo-item")
        ]

    def _get_text(self, soup, selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(strip=True) if el else ""

    def _get_attr(self, soup, selector: str, attr: str) -> str:
        el = soup.select_one(selector)
        return el.get(attr, "").strip() if el else ""

    def requires_auth(self) -> bool:
        return False

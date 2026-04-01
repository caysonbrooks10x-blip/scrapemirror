"""Free proxy scraper — collects proxies from public lists."""
from __future__ import annotations

import asyncio
import re
import time
import logging
from typing import Optional
from dataclasses import dataclass, field
from urllib.parse import urlparse

log = logging.getLogger(__name__)

# Public free proxy sources
free_proxy_sources = {
    "spys_one": {
        "url": "https://spys.me/proxy.txt",
        "format": "plain",
        "parser": "_parse_spys",
    },
    "proxyscrape": {
        "url": "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
        "format": "plain",
        "parser": "_parse_plain",
    },
    "geonode_free": {
        "url": "https://proxylist.geonode.com/api/proxy-list?limit=100&page=1&sortBy=speed&sortType=ASC&protocols=http,https",
        "format": "json",
        "parser": "_parse_geonode",
    },
    "openproxy_space": {
        "url": "https://openproxy.space/list/http",
        "format": "plain",
        "parser": "_parse_plain",
    },
    "github_proxy_list": {
        "url": "https://raw.githubusercontent.com/jetkai/proxy-list/main/proxies/http.txt",
        "format": "plain",
        "parser": "_parse_plain",
    },
}


@dataclass
class ScrapedProxy:
    ip: str
    port: int
    protocol: str = "http"
    country: Optional[str] = None
    anonymity: str = "unknown"
    speed: str = "unknown"
    source: str = ""
    scraped_at: float = field(default_factory=time.time)

    @property
    def url(self) -> str:
        return f"{self.protocol}://{self.ip}:{self.port}"


class ProxyScraper:
    """
    Scrapes free proxies from multiple public sources.
    Sources are prioritized by reliability.
    """

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    ]

    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout
        self._session = None

    async def _get_session(self):
        if self._session is None:
            import httpx
            self._session = httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                headers={"User-Agent": self.USER_AGENTS[0]},
            )
        return self._session

    async def scrape_all(self) -> list[ScrapedProxy]:
        """Scrape all sources concurrently and return deduplicated proxies."""
        import httpx
        all_proxies: dict[str, ScrapedProxy] = {}

        for name, source in free_proxy_sources.items():
            try:
                proxies = await self._scrape_source(name, source)
                for p in proxies:
                    key = f"{p.ip}:{p.port}"
                    if key not in all_proxies:
                        all_proxies[key] = p
                log.info(f"proxy_scraper: {name} — got {len(proxies)} proxies")
            except Exception as e:
                log.warning(f"proxy_scraper: {name} failed — {e}")

        return list(all_proxies.values())

    async def _scrape_source(self, name: str, source: dict) -> list[ScrapedProxy]:
        import httpx
        session = await self._get_session()
        try:
            resp = await session.get(source["url"])
            resp.raise_for_status()
            text = resp.text

            parser = getattr(self, source["parser"], None)
            if parser:
                return parser(text, name)
        except httpx.TimeoutException:
            log.warning(f"proxy_scraper: {name} timed out")
        except Exception as e:
            log.warning(f"proxy_scraper: {name} error — {e}")
        return []

    def _parse_plain(self, text: str, source: str) -> list[ScrapedProxy]:
        """Parse plain IP:PORT format."""
        proxies = []
        for line in text.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # IP:PORT or PROTOCOL://IP:PORT (handles http, https, socks4, socks5)
            match = re.match(r'(?:(https?|socks[45]?)://)?([\w.]+):(\d+)', line)
            if match:
                protocol = match.group(1) or "http"
                ip = match.group(2)
                port = int(match.group(3))
                proxies.append(ScrapedProxy(
                    ip=ip, port=port, protocol=protocol, source=source
                ))
        return proxies

    def _parse_spys(self, text: str, source: str) -> list[ScrapedProxy]:
        """Parse spys.me format — IP:PORT [ANON] [COUNTRY]."""
        proxies = []
        for line in text.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("IP"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            ip_port = parts[0]
            match = re.match(r'([\w.]+):(\d+)', ip_port)
            if not match:
                continue
            ip, port = match.group(1), int(match.group(2))
            anonymity = "high"
            if any(x in line.upper() for x in ["SOCKS4", "SOCKS5", "S4", "S5"]):
                protocol = "socks5"
            else:
                protocol = "http"
            proxies.append(ScrapedProxy(
                ip=ip, port=port, protocol=protocol,
                anonymity=anonymity, source=source,
            ))
        return proxies

    def _parse_geonode(self, text: str, source: str) -> list[ScrapedProxy]:
        """Parse Geonode JSON API response."""
        import json
        proxies = []
        try:
            data = json.loads(text)
            for item in data.get("data", []):
                ip = item.get("ip")
                port = item.get("port")
                if not ip or not port:
                    continue
                protocol = item.get("protocols", ["http"])[0]
                country = item.get("country", "")
                speed = str(item.get("speed", ""))
                proxies.append(ScrapedProxy(
                    ip=ip, port=port, protocol=protocol,
                    country=country, speed=speed, source=source,
                ))
        except json.JSONDecodeError:
            pass
        return proxies

    async def close(self):
        if self._session:
            await self._session.aclose()
            self._session = None

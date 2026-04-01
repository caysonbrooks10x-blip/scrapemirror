"""Proxy provider integrations: ScraperAPI, Bright Data, Smartproxy."""
from __future__ import annotations

import random
import requests
from abc import ABC, abstractmethod
from typing import Optional

from .pool import ProxyConfig, ProxyProviderType


class AbstractProxyProvider(ABC):
    def __init__(self, api_key: str):
        self.api_key = api_key

    @abstractmethod
    def build_proxy_url(self, country: Optional[str] = None, session: Optional[str] = None,
                       premium: bool = False, **kwargs) -> str:
        pass

    @abstractmethod
    def build_config(self, country: Optional[str] = None, session: Optional[str] = None,
                    premium: bool = False, **kwargs) -> ProxyConfig:
        pass


class ScraperAPIProvider(AbstractProxyProvider):
    """
    ScraperAPI proxy integration.
    Supports two modes:
    - Proxy mode: proxy-server.scraperapi.com:8001 (drop-in for requests/httpx)
    - API mode: api.scraperapi.com (more control, render, geo, etc.)
    """

    BASE_API = "http://api.scraperapi.com"
    PROXY_HOST = "proxy-server.scraperapi.com"
    PROXY_PORT = 8001

    def __init__(self, api_key: str, default_country: str = "us",
                 default_device: str = "desktop"):
        super().__init__(api_key)
        self.default_country = default_country
        self.default_device = default_device

    def build_proxy_url(self, country: Optional[str] = None, session: Optional[str] = None,
                       premium: bool = False, **kwargs) -> str:
        """Proxy-auth URL for requests/httpx drop-in."""
        auth_part = f"scraperapi:{self.api_key}@"
        host = self.PROXY_HOST
        return f"http://{auth_part}{host}:{self.PROXY_PORT}"

    def build_api_url(self, target_url: str, country: Optional[str] = None,
                     js_render: bool = False, premium: bool = False,
                     device: Optional[str] = None, **kwargs) -> str:
        """Full ScraperAPI API URL for a target URL."""
        params = [
            f"api_key={self.api_key}",
            f"url={requests.utils.quote(target_url, safe='')}",
        ]
        if country:
            params.append(f"country_code={country}")
        if js_render:
            params.append("render=true")
        if premium:
            params.append("premium=true")
        if device:
            params.append(f"device_type={device}")
        return f"{self.BASE_API}?{'&'.join(params)}"

    def build_config(self, country: Optional[str] = None, session: Optional[str] = None,
                    premium: bool = False, **kwargs) -> ProxyConfig:
        return ProxyConfig(
            url=self.build_proxy_url(country=country, session=session, premium=premium),
            provider=ProxyProviderType.SCRAPER_API,
            country=country or self.default_country,
            session_sticky=session is not None,
            premium=premium,
        )


class BrightDataProvider(AbstractProxyProvider):
    """
    Bright Data proxy integration.
    Uses zone authentication: username=session-{session_id}&country={cc}&zone={zone}
    """

    def __init__(self, api_key: str, zone: str, hostname: str = "zproxy.lum-superproxy.io",
                 port: int = 22225):
        super().__init__(api_key)
        self.zone = zone
        self.hostname = hostname
        self.port = port

    def build_proxy_url(self, country: Optional[str] = None,
                       session: Optional[str] = None,
                       city: Optional[str] = None,
                       asn: Optional[str] = None,
                       **kwargs) -> str:
        session_id = session or str(random.randint(1, 999999))
        creds = f"session-{session_id}"
        if country:
            creds += f"&country={country}"
        if city:
            creds += f"&city={city}"
        if asn:
            creds += f"&asn={asn}"
        return f"http://{creds}:{self.api_key}@{self.hostname}:{self.port}"

    def build_config(self, country: Optional[str] = None,
                    session: Optional[str] = None,
                    city: Optional[str] = None,
                    asn: Optional[str] = None,
                    **kwargs) -> ProxyConfig:
        return ProxyConfig(
            url=self.build_proxy_url(country=country, session=session,
                                     city=city, asn=asn),
            provider=ProxyProviderType.BRIGHT_DATA,
            country=country,
            city=city,
            asn=asn,
            session_sticky=session is not None,
            tags={"zone": self.zone},
        )


class SmartproxyProvider(AbstractProxyProvider):
    """Smartproxy integration."""

    def __init__(self, api_key: str, hostname: str = "gate.smartproxy.com",
                 port: int = 10101):
        super().__init__(api_key)
        self.hostname = hostname
        self.port = port

    def build_proxy_url(self, country: Optional[str] = None,
                       session: Optional[str] = None,
                       state: Optional[str] = None,
                       city: Optional[str] = None,
                       **kwargs) -> str:
        session_id = session or str(random.randint(1, 999999))
        creds = f"session-{session_id}"
        if country:
            creds += f"-country-{country}"
        if state:
            creds += f"-state-{state}"
        if city:
            creds += f"-city-{city}"
        return f"http://{creds}:{self.api_key}@{self.hostname}:{self.port}"

    def build_config(self, country: Optional[str] = None,
                    session: Optional[str] = None,
                    state: Optional[str] = None,
                    city: Optional[str] = None,
                    **kwargs) -> ProxyConfig:
        return ProxyConfig(
            url=self.build_proxy_url(country=country, session=session,
                                     state=state, city=city),
            provider=ProxyProviderType.SMARTPROXY,
            country=country,
            city=city,
            session_sticky=session is not None,
        )

import asyncio
import time
from dataclasses import dataclass

import httpx
import redis.asyncio as aioredis
import tldextract
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ..config import get_settings
from ..observability.logging import get_logger

log = get_logger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ScrapeMirror/1.0; +https://github.com/scrapemirror)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}

RATE_LIMIT_LUA = """
local key = KEYS[1]
local rate = tonumber(ARGV[1])
local now = tonumber(ARGV[2])
local window = 1.0

local count = redis.call('GET', key)
if count and tonumber(count) >= rate then
    local ttl = redis.call('PTTL', key)
    return {0, ttl}
end
redis.call('INCR', key)
redis.call('PEXPIRE', key, math.ceil(window * 1000))
return {1, 0}
"""


@dataclass
class FetchResult:
    url: str
    status_code: int
    content: str
    content_type: str
    headers: dict
    duration_ms: int
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status_code < 300


class HTTPFetcher:
    def __init__(self, redis_client: aioredis.Redis | None = None):
        settings = get_settings()
        self._settings = settings
        self._redis = redis_client
        self._client: httpx.AsyncClient | None = None
        self._rate_limit_script = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            follow_redirects=True,
            timeout=httpx.Timeout(30.0),
            limits=httpx.Limits(max_connections=self._settings.max_http_connections),
        )
        if self._redis:
            self._rate_limit_script = self._redis.register_script(RATE_LIMIT_LUA)

    async def stop(self) -> None:
        if self._client:
            await self._client.aclose()

    def _get_domain(self, url: str) -> str:
        ext = tldextract.extract(url)
        return f"{ext.domain}.{ext.suffix}"

    async def _wait_rate_limit(self, domain: str, rps: float = 1.0) -> None:
        if not self._redis or not self._rate_limit_script:
            await asyncio.sleep(1.0 / rps)
            return
        key = f"rl:{domain}"
        while True:
            result = await self._rate_limit_script(keys=[key], args=[rps, time.time()])
            allowed, wait_ms = result
            if allowed:
                break
            await asyncio.sleep(max(wait_ms / 1000, 0.05))

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        reraise=True,
    )
    async def fetch(
        self,
        url: str,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        respect_rate_limit: bool = True,
        rps: float | None = None,
        proxy: str | None = None,
    ) -> FetchResult:
        if not self._client:
            raise RuntimeError("HTTPFetcher not started. Call start() first.")

        domain = self._get_domain(url)
        effective_rps = rps or self._settings.default_rate_limit_rps

        if respect_rate_limit:
            await self._wait_rate_limit(domain, effective_rps)

        start = time.monotonic()
        try:
            req_headers = {**DEFAULT_HEADERS, **(headers or {})}
            response = await self._client.get(
                url,
                headers=req_headers,
                cookies=cookies,
            )
            duration_ms = int((time.monotonic() - start) * 1000)
            log.debug("fetch_ok", url=url, status=response.status_code, duration_ms=duration_ms)
            return FetchResult(
                url=str(response.url),
                status_code=response.status_code,
                content=response.text,
                content_type=response.headers.get("content-type", ""),
                headers=dict(response.headers),
                duration_ms=duration_ms,
            )
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            duration_ms = int((time.monotonic() - start) * 1000)
            log.warning("fetch_error", url=url, error=str(e), duration_ms=duration_ms)
            raise
        except Exception as e:
            duration_ms = int((time.monotonic() - start) * 1000)
            log.error("fetch_unexpected_error", url=url, error=str(e))
            return FetchResult(
                url=url,
                status_code=0,
                content="",
                content_type="",
                headers={},
                duration_ms=duration_ms,
                error=str(e),
            )

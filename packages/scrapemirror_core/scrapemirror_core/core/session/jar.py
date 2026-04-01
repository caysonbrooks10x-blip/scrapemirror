import json

import redis.asyncio as aioredis

from ..observability.logging import get_logger

log = get_logger(__name__)

SESSION_TTL = 3600  # 1 hour


class SessionJar:
    """Per-project, per-domain cookie and session persistence backed by Redis."""

    def __init__(self, redis_client: aioredis.Redis):
        self._redis = redis_client

    def _key(self, project_id: str, domain: str) -> str:
        return f"session:{project_id}:{domain}"

    async def get_cookies(self, project_id: str, domain: str) -> list[dict]:
        key = self._key(project_id, domain)
        data = await self._redis.get(key)
        if data:
            try:
                return json.loads(data)
            except Exception:
                return []
        return []

    async def set_cookies(self, project_id: str, domain: str, cookies: list[dict]) -> None:
        key = self._key(project_id, domain)
        await self._redis.setex(key, SESSION_TTL, json.dumps(cookies))
        log.debug(
            "session_cookies_saved",
            project_id=project_id,
            domain=domain,
            count=len(cookies),
        )

    async def clear_session(self, project_id: str, domain: str) -> None:
        key = self._key(project_id, domain)
        await self._redis.delete(key)

    async def get_headers(self, project_id: str, domain: str) -> dict:
        key = f"headers:{project_id}:{domain}"
        data = await self._redis.get(key)
        if data:
            try:
                return json.loads(data)
            except Exception:
                return {}
        return {}

    async def set_headers(self, project_id: str, domain: str, headers: dict) -> None:
        key = f"headers:{project_id}:{domain}"
        await self._redis.setex(key, SESSION_TTL, json.dumps(headers))

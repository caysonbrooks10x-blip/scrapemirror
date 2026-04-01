"""Sticky session manager — binds proxy to a session/account for consistent IP."""
from __future__ import annotations

import threading
import time
import uuid
from typing import Optional
from dataclasses import dataclass
from collections import OrderedDict

from .pool import ProxyPool, ProxyConfig


@dataclass
class SessionInfo:
    session_id: str
    proxy_url: Optional[str]
    created_at: float
    last_used: float
    ttl_seconds: float
    request_count: int = 0

    def is_expired(self) -> bool:
        return time.time() > (self.last_used + self.ttl_seconds)


class StickySessionManager:
    """
    Manages sticky proxy sessions — each logical session (user, account, job)
    gets a consistent proxy IP for the duration of the session.
    """

    def __init__(self, pool: ProxyPool, default_ttl: float = 600.0, max_sessions: int = 1000):
        self.pool = pool
        self.default_ttl = default_ttl
        self.max_sessions = max_sessions
        self._sessions: OrderedDict[str, SessionInfo] = OrderedDict()
        self._lock = threading.RLock()
        self._proxy_per_session: dict[str, str] = {}

    def get_session(self, session_key: Optional[str] = None,
                   country: Optional[str] = None,
                   force_new: bool = False,
                   ttl: Optional[float] = None) -> tuple[str, Optional[ProxyConfig]]:
        """Get or create a sticky session with an assigned proxy."""
        with self._lock:
            if session_key is None:
                session_key = str(uuid.uuid4())

            if session_key not in self._sessions and len(self._sessions) >= self.max_sessions:
                oldest = next(iter(self._sessions))
                self._sessions.pop(oldest)
                self._proxy_per_session.pop(oldest, None)

            if not force_new and session_key in self._sessions:
                sess = self._sessions[session_key]
                if not sess.is_expired():
                    sess.last_used = time.time()
                    sess.request_count += 1
                    self._sessions.move_to_end(session_key)
                    proxy_url = self._proxy_per_session.get(session_key)
                    proxy_cfg = self._find_config_for_url(proxy_url)
                    return session_key, proxy_cfg
                else:
                    self._sessions.pop(session_key, None)
                    self._proxy_per_session.pop(session_key, None)

            proxy = self.pool.get(country=country)
            proxy_url = proxy.url if proxy else None
            self._sessions[session_key] = SessionInfo(
                session_id=session_key,
                proxy_url=proxy_url,
                created_at=time.time(),
                last_used=time.time(),
                ttl_seconds=ttl or self.default_ttl,
            )
            self._proxy_per_session[session_key] = proxy_url or ""
            return session_key, proxy

    def release_session(self, session_key: str) -> None:
        with self._lock:
            self._sessions.pop(session_key, None)
            self._proxy_per_session.pop(session_key, None)

    def rotate_session(self, session_key: str, country: Optional[str] = None) -> Optional[ProxyConfig]:
        """Force rotate the proxy for an existing session."""
        with self._lock:
            proxy = self.pool.get(country=country)
            proxy_url = proxy.url if proxy else None
            self._proxy_per_session[session_key] = proxy_url or ""
            if session_key in self._sessions:
                self._sessions[session_key].proxy_url = proxy_url
                self._sessions[session_key].last_used = time.time()
            return proxy

    def _find_config_for_url(self, url: Optional[str]) -> Optional[ProxyConfig]:
        if url is None:
            return None
        with self._lock:
            for cfg in self.pool._proxies.values():
                if cfg.url == url:
                    return cfg
        return None

    def get_active_session_count(self) -> int:
        with self._lock:
            self._sessions = OrderedDict(
                (k, v) for k, v in self._sessions.items() if not v.is_expired()
            )
            return len(self._sessions)

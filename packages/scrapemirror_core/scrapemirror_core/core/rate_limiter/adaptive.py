"""Adaptive rate limiter — adjusts speed based on 429 responses."""
from __future__ import annotations

import threading
import time
from typing import Optional
from dataclasses import dataclass
import logging

log = logging.getLogger(__name__)


@dataclass
class AdaptiveState:
    current_rps: float
    target_rps: float
    backoff_factor: float
    is_backing_off: bool
    backoff_until: float
    consecutive_429s: int


class AdaptiveRateLimiter:
    """Adaptive rate limiter that backs off on 429s and recovers on success."""

    def __init__(
        self,
        initial_rps: float = 0.5,
        max_rps: float = 10.0,
        backoff_factor: float = 0.5,
        recovery_seconds: float = 120.0,
    ):
        self.initial_rps = initial_rps
        self.max_rps = max_rps
        self.backoff_factor = backoff_factor
        self.recovery_seconds = recovery_seconds
        self._lock = threading.RLock()
        self._states: dict[str, AdaptiveState] = {}

    def get_state(self, domain: str) -> AdaptiveState:
        with self._lock:
            if domain not in self._states:
                self._states[domain] = AdaptiveState(
                    current_rps=self.initial_rps,
                    target_rps=self.initial_rps,
                    backoff_factor=1.0,
                    is_backing_off=False,
                    backoff_until=0.0,
                    consecutive_429s=0,
                )
            return self._states[domain]

    def record_response(self, domain: str, status_code: Optional[int],
                       latency_ms: Optional[float] = None) -> None:
        now = time.time()
        with self._lock:
            state = self.get_state(domain)

            if status_code == 429:
                state.consecutive_429s += 1
                state.is_backing_off = True
                state.backoff_until = now + self.recovery_seconds
                state.current_rps = max(self.initial_rps, state.current_rps * self.backoff_factor)
                state.target_rps = state.current_rps
                log.warning(f"adaptive_rl: {domain} — 429, backed off to {state.current_rps:.2f} rps")

            elif status_code and 200 <= status_code < 300:
                if latency_ms and latency_ms < 1000:
                    state.consecutive_429s = 0
                    if state.is_backing_off and now > state.backoff_until:
                        state.is_backing_off = False
                        state.current_rps = min(self.max_rps, state.current_rps * 1.2)
                        state.target_rps = state.current_rps

    def get_effective_rps(self, domain: str) -> float:
        with self._lock:
            state = self.get_state(domain)
            if state.is_backing_off and time.time() < state.backoff_until:
                return state.current_rps
            return state.target_rps

    def reset(self, domain: Optional[str] = None) -> None:
        with self._lock:
            if domain:
                self._states.pop(domain, None)
            else:
                self._states.clear()

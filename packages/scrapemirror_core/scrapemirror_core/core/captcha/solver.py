"""Multi-provider CAPTCHA solver with circuit breaker and fallback."""
from __future__ import annotations

import asyncio
import threading
import time
import os
from typing import Optional
from dataclasses import dataclass
from enum import Enum
import logging

log = logging.getLogger(__name__)


class CaptchaType(str, Enum):
    RECAPTCHA_V2 = "recaptcha_v2"
    RECAPTCHA_V3 = "recaptcha_v3"
    HCAPTCHA = "hcaptcha"
    TURNSTILE = "turnstile"
    IMAGE = "image"
    UNKNOWN = "unknown"


class SolverProvider(str, Enum):
    TWOCAPTCHA = "2captcha"
    ANTICAPTCHA = "anticaptcha"
    CAPMONSTER = "capmonster"


@dataclass
class SolverConfig:
    provider: SolverProvider = SolverProvider.TWOCAPTCHA
    api_key: str = ""
    timeout_seconds: int = 120
    poll_interval: float = 5.0


@dataclass
class CaptchaResult:
    token: str
    provider: SolverProvider
    captcha_type: CaptchaType
    solve_time_seconds: float
    cost_usd: float
    success: bool
    error: Optional[str] = None


class CircuitBreaker:
    """Simple circuit breaker for CAPTCHA provider health."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 60.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.failures = 0
        self.last_failure: float = 0.0
        self.state = "closed"

    def record_success(self) -> None:
        self.failures = 0
        self.state = "closed"

    def record_failure(self) -> None:
        self.failures += 1
        self.last_failure = time.time()
        if self.failures >= self.failure_threshold:
            self.state = "open"
            log.warning(f"captcha_circuit: opened after {self.failures} failures")

    def can_attempt(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if time.time() > self.last_failure + self.cooldown_seconds:
                self.state = "half-open"
                return True
            return False
        return True


class CaptchaSolver:
    """Multi-provider CAPTCHA solver with provider fallback and circuit breaker."""

    COST_PER_1K = {
        CaptchaType.RECAPTCHA_V2: 2.99,
        CaptchaType.RECAPTCHA_V3: 3.99,
        CaptchaType.HCAPTCHA: 3.49,
        CaptchaType.TURNSTILE: 2.99,
        CaptchaType.IMAGE: 2.99,
    }

    def __init__(self, config: Optional[SolverConfig] = None):
        self.config = config or SolverConfig()
        self._circuit_breakers: dict[SolverProvider, CircuitBreaker] = {
            SolverProvider.TWOCAPTCHA: CircuitBreaker(),
            SolverProvider.ANTICAPTCHA: CircuitBreaker(),
            SolverProvider.CAPMONSTER: CircuitBreaker(),
        }
        self._costs_usd: dict[SolverProvider, float] = {p: 0.0 for p in SolverProvider}
        self._lock = threading.RLock()

    def _get_api_key(self, provider: SolverProvider) -> Optional[str]:
        if provider == SolverProvider.TWOCAPTCHA:
            return self.config.api_key or os.getenv("TWOCAPTCHA_API_KEY")
        elif provider == SolverProvider.ANTICAPTCHA:
            return os.getenv("ANTICAPTCHA_API_KEY")
        return None

    async def solve(
        self,
        captcha_type: CaptchaType,
        site_key: str,
        page_url: str,
        action: Optional[str] = None,
        min_score: float = 0.3,
    ) -> CaptchaResult:
        """Solve a CAPTCHA using fallback between providers."""
        start_time = time.time()
        providers = [SolverProvider.TWOCAPTCHA, SolverProvider.ANTICAPTCHA]

        for provider in providers:
            breaker = self._circuit_breakers[provider]
            if not breaker.can_attempt():
                continue
            api_key = self._get_api_key(provider)
            if not api_key:
                continue

            try:
                if provider == SolverProvider.TWOCAPTCHA:
                    result = await self._solve_2captcha(captcha_type, site_key, page_url, action, min_score, api_key)
                    if result.success:
                        breaker.record_success()
                        with self._lock:
                            self._costs_usd[provider] += result.cost_usd
                        return result
                else:
                    result = await self._solve_anticaptcha(captcha_type, site_key, page_url, action, min_score, api_key)
                    if result.success:
                        breaker.record_success()
                        with self._lock:
                            self._costs_usd[provider] += result.cost_usd
                        return result
                breaker.record_failure()
            except Exception as e:
                log.error(f"captcha_solve: {provider.value} failed: {e}")
                breaker.record_failure()

        return CaptchaResult(
            token="", provider=providers[0], captcha_type=captcha_type,
            solve_time_seconds=time.time() - start_time, cost_usd=0.0, success=False,
            error="All providers exhausted",
        )

    async def _solve_2captcha(
        self, captcha_type: CaptchaType, site_key: str, page_url: str,
        action: Optional[str], min_score: float, api_key: str,
    ) -> CaptchaResult:
        from twocaptcha import TwoCaptcha
        solver = TwoCaptcha(api_key)
        start = time.time()

        try:
            if captcha_type == CaptchaType.RECAPTCHA_V2:
                token = solver.recaptcha(sitekey=site_key, url=page_url)
            elif captcha_type == CaptchaType.RECAPTCHA_V3:
                token = solver.recaptcha(sitekey=site_key, url=page_url, version="v3", action=action, min_score=min_score)
            elif captcha_type == CaptchaType.HCAPTCHA:
                token = solver.hcaptcha(sitekey=site_key, url=page_url)
            elif captcha_type == CaptchaType.TURNSTILE:
                token = solver.turnstile(sitekey=site_key, url=page_url)
            else:
                raise ValueError(f"Unsupported: {captcha_type}")
            return CaptchaResult(
                token=str(token), provider=SolverProvider.TWOCAPTCHA, captcha_type=captcha_type,
                solve_time_seconds=time.time() - start,
                cost_usd=self.COST_PER_1K.get(captcha_type, 3.0) / 1000.0, success=True,
            )
        except Exception as e:
            return CaptchaResult(
                token="", provider=SolverProvider.TWOCAPTCHA, captcha_type=captcha_type,
                solve_time_seconds=time.time() - start, cost_usd=0.0, success=False, error=str(e),
            )

    async def _solve_anticaptcha(
        self, captcha_type: CaptchaType, site_key: str, page_url: str,
        action: Optional[str], min_score: float, api_key: str,
    ) -> CaptchaResult:
        start = time.time()
        try:
            if captcha_type == CaptchaType.RECAPTCHA_V2:
                from anticaptchaofficial.recaptchav2proxyless import recaptchaV2Proxyless
                solver = recaptchaV2Proxyless()
                solver.set_key(api_key)
                solver.set_website_url(page_url)
                solver.set_website_key(site_key)
                result = solver.solve_and_return_solution()
            elif captcha_type == CaptchaType.HCAPTCHA:
                from anticaptchaofficial.hcaptchaproxyless import hcaptchaProxyless
                solver = hcaptchaProxyless()
                solver.set_key(api_key)
                solver.set_website_url(page_url)
                solver.set_website_key(site_key)
                result = solver.solve_and_return_solution()
            else:
                raise ValueError(f"Unsupported: {captcha_type}")

            if result != 0:
                return CaptchaResult(
                    token=str(result), provider=SolverProvider.ANTICAPTCHA, captcha_type=captcha_type,
                    solve_time_seconds=time.time() - start, cost_usd=2.0 / 1000.0, success=True,
                )
            return CaptchaResult(
                token="", provider=SolverProvider.ANTICAPTCHA, captcha_type=captcha_type,
                solve_time_seconds=time.time() - start, cost_usd=0.0, success=False,
                error=solver.err_string if hasattr(solver, 'err_string') else "solve failed",
            )
        except Exception as e:
            return CaptchaResult(
                token="", provider=SolverProvider.ANTICAPTCHA, captcha_type=captcha_type,
                solve_time_seconds=time.time() - start, cost_usd=0.0, success=False, error=str(e),
            )

    def get_cost_report(self) -> dict:
        with self._lock:
            return dict(self._costs_usd)

    def reset_circuits(self) -> None:
        for cb in self._circuit_breakers.values():
            cb.state = "closed"
            cb.failures = 0

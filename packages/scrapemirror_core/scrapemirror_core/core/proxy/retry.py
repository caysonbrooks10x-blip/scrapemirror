"""Smart retry handler with failure classification and backoff."""
from __future__ import annotations

import asyncio
import time
import random
from typing import Optional, Callable, Awaitable
from dataclasses import dataclass
from enum import Enum
import logging

log = logging.getLogger(__name__)


class FailureType(str, Enum):
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    RATE_LIMIT = "rate_limit"
    SERVER_ERROR = "server_error"
    CAPTCHA = "captcha"
    BLOCKED = "blocked"
    AUTH_REQUIRED = "auth_required"
    NOT_FOUND = "not_found"
    GENERIC = "generic"


@dataclass
class RetryDecision:
    should_retry: bool
    wait_seconds: float
    use_proxy: bool
    use_stealth: bool
    failure_type: FailureType
    message: str = ""


@dataclass
class RetryConfig:
    max_attempts: int = 3
    base_wait: float = 1.0
    max_wait: float = 60.0
    backoff_factor: float = 2.0
    jitter: bool = True
    retry_on_timeout: bool = True
    retry_on_rate_limit: bool = True
    retry_on_server_error: bool = True
    retry_on_captcha: bool = True
    retry_on_blocked: bool = True
    rotate_proxy_on_blocked: bool = True
    enable_stealth_on_captcha: bool = True


class SmartRetryHandler:
    """
    Classifies failure types and decides: retry? wait how long?
    Should use proxy? Should use stealth?
    """

    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
    BLOCKED_STATUS_CODES = {403, 401, 407}
    CAPTCHA_KEYWORDS = {"captcha", "recaptcha", "hcaptcha", "turnstile", "are you a robot",
                        "challenge", "cloudflare", "access denied", "blocked"}
    TIMEOUT_KEYWORDS = {"timeout", "timed out", "connection timeout", "read timeout"}

    def __init__(self, config: Optional[RetryConfig] = None):
        self.config = config or RetryConfig()

    def classify_failure(self, status_code: Optional[int],
                        error_message: str,
                        response_text: Optional[str] = None) -> FailureType:
        text = (error_message + " " + (response_text or "")).lower()

        if status_code:
            if status_code == 429:
                return FailureType.RATE_LIMIT
            if status_code in self.RETRYABLE_STATUS_CODES:
                return FailureType.SERVER_ERROR
            if status_code in self.BLOCKED_STATUS_CODES:
                return FailureType.BLOCKED
            if status_code == 404:
                return FailureType.NOT_FOUND

        if any(kw in text for kw in self.CAPTCHA_KEYWORDS):
            return FailureType.CAPTCHA
        if any(kw in text for kw in self.TIMEOUT_KEYWORDS):
            return FailureType.TIMEOUT
        if "connection" in text or "refused" in text:
            return FailureType.CONNECTION_ERROR

        return FailureType.GENERIC

    def should_retry(self, failure_type: FailureType, attempt: int) -> RetryDecision:
        cfg = self.config

        if attempt >= cfg.max_attempts:
            return RetryDecision(
                should_retry=False,
                wait_seconds=0,
                use_proxy=False,
                use_stealth=False,
                failure_type=failure_type,
                message=f"max attempts ({cfg.max_attempts}) reached",
            )

        wait = min(cfg.base_wait * (cfg.backoff_factor ** (attempt - 1)), cfg.max_wait)
        if cfg.jitter:
            wait *= random.uniform(0.5, 1.5)

        use_proxy = False
        use_stealth = False

        if failure_type == FailureType.RATE_LIMIT:
            if not cfg.retry_on_rate_limit:
                return RetryDecision(False, 0, False, False, failure_type, "rate limit retries disabled")
            wait = wait * 3
            use_proxy = True
        elif failure_type == FailureType.SERVER_ERROR:
            if not cfg.retry_on_server_error:
                return RetryDecision(False, 0, False, False, failure_type, "server error retries disabled")
            use_proxy = True
        elif failure_type == FailureType.CAPTCHA:
            if not cfg.retry_on_captcha:
                return RetryDecision(False, 0, False, False, failure_type, "captcha retries disabled")
            use_stealth = cfg.enable_stealth_on_captcha
            use_proxy = True
            wait = wait * 2
        elif failure_type == FailureType.BLOCKED:
            if not cfg.retry_on_blocked:
                return RetryDecision(False, 0, False, False, failure_type, "blocked retries disabled")
            use_proxy = True
            use_stealth = True
            wait = wait * 2
        elif failure_type == FailureType.TIMEOUT:
            if not cfg.retry_on_timeout:
                return RetryDecision(False, 0, False, False, failure_type, "timeout retries disabled")
            use_proxy = True
        elif failure_type == FailureType.CONNECTION_ERROR:
            use_proxy = True
        else:
            use_proxy = True

        return RetryDecision(
            should_retry=True,
            wait_seconds=wait,
            use_proxy=use_proxy,
            use_stealth=use_stealth,
            failure_type=failure_type,
            message=f"will retry in {wait:.1f}s",
        )

    async def execute_with_retry(
        self,
        fetch_fn: Callable[[], Awaitable],
        on_failure: Optional[Callable[[RetryDecision, int], None]] = None,
    ) -> tuple[Optional[any], bool]:
        """Execute an async fetch with automatic retry on failure."""
        attempt = 0
        while attempt < self.config.max_attempts:
            attempt += 1
            try:
                result = await fetch_fn()
                return result, True
            except Exception as e:
                failure_type = self.classify_failure(
                    getattr(e, 'status_code', None),
                    str(e),
                    getattr(e, 'response_text', None),
                )
                decision = self.should_retry(failure_type, attempt)
                if on_failure:
                    on_failure(decision, attempt)
                if not decision.should_retry:
                    log.warning(f"retry: giving up after {attempt} attempts ({failure_type.value})")
                    return None, False
                log.info(f"retry: attempt {attempt} failed ({failure_type.value}), {decision.message}")
                if decision.wait_seconds > 0:
                    await asyncio.sleep(decision.wait_seconds)
        return None, False

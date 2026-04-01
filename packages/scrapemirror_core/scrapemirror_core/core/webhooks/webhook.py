"""Webhook system for ScrapeMirror — event-driven HTTP notifications."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
import uuid
from enum import Enum
from typing import Optional, Any, Callable, Awaitable
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)


class WebhookEvent(str, Enum):
    SCRAPE_STARTED = "scrape.started"
    SCRAPE_COMPLETED = "scrape.completed"
    SCRAPE_FAILED = "scrape.failed"
    JOB_COMPLETED = "job.completed"
    JOB_FAILED = "job.failed"
    RATE_LIMITED = "rate.limited"
    CAPTCHA_DETECTED = "captcha.detected"
    PROXY_FAILED = "proxy.failed"


@dataclass
class Webhook:
    id: str
    url: str
    events: list[WebhookEvent]
    secret: str
    active: bool = True
    headers: dict[str, str] = field(default_factory=dict)
    retry_count: int = 3
    created_at: float = field(default_factory=time.time)


@dataclass
class WebhookDelivery:
    id: str
    webhook_id: str
    event: WebhookEvent
    payload: dict
    status_code: Optional[int] = None
    attempts: int = 0
    success: bool = False
    error: Optional[str] = None
    delivered_at: Optional[float] = None
    response_body: Optional[str] = None


class WebhookManager:
    """
    Manages webhooks for ScrapeMirror events.
    Handles delivery, retries, signature verification, and logging.
    """

    def __init__(self, max_concurrent: int = 10):
        self._webhooks: dict[str, Webhook] = {}
        self._deliveries: dict[str, list[WebhookDelivery]] = {}
        self._handlers: dict[WebhookEvent, list[Callable]] = {}
        self._semaphore = asyncio.Semaphore(max_concurrent)

    def register(
        self,
        url: str,
        events: list[WebhookEvent],
        secret: Optional[str] = None,
        headers: Optional[dict[str, str]] = None,
        retry_count: int = 3,
    ) -> str:
        """Register a new webhook endpoint."""
        webhook_id = str(uuid.uuid4())
        secret = secret or uuid.uuid4().hex[:32]
        webhook = Webhook(
            id=webhook_id,
            url=url,
            events=events,
            secret=secret,
            headers=headers or {},
            retry_count=retry_count,
        )
        self._webhooks[webhook_id] = webhook
        self._deliveries[webhook_id] = []
        log.info(f"webhook: registered {webhook_id} for {[e.value for e in events]}")
        return webhook_id

    def unregister(self, webhook_id: str) -> bool:
        return bool(self._webhooks.pop(webhook_id, None))

    async def emit(
        self,
        event: WebhookEvent,
        data: dict[str, Any],
        job_id: Optional[str] = None,
    ) -> None:
        """Emit an event — all matching webhooks get notified."""
        matching = [
            wh for wh in self._webhooks.values()
            if wh.active and event in wh.events
        ]
        if not matching:
            return

        payload = {
            "event": event.value,
            "timestamp": time.time(),
            "job_id": job_id,
            "data": data,
        }

        tasks = [self._deliver(wh, event, payload) for wh in matching]
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _deliver(
        self,
        webhook: Webhook,
        event: WebhookEvent,
        payload: dict,
    ) -> WebhookDelivery:
        """Deliver a webhook with retry logic."""
        delivery_id = str(uuid.uuid4())
        delivery = WebhookDelivery(
            id=delivery_id,
            webhook_id=webhook.id,
            event=event,
            payload=payload,
        )

        async with self._semaphore:
            for attempt in range(webhook.retry_count + 1):
                delivery.attempts = attempt + 1
                try:
                    result = await self._send(webhook, payload)
                    delivery.status_code = result["status"]
                    delivery.response_body = result.get("body", "")[:500]

                    if 200 <= delivery.status_code < 300:
                        delivery.success = True
                        delivery.delivered_at = time.time()
                        log.info(f"webhook: delivered {webhook.id} {event.value} — {delivery.status_code}")
                        break
                    else:
                        delivery.error = f"HTTP {delivery.status_code}"
                        log.warning(f"webhook: attempt {attempt+1} failed — {delivery.status_code}")
                except Exception as e:
                    delivery.error = str(e)
                    log.warning(f"webhook: attempt {attempt+1} error — {e}")

                if attempt < webhook.retry_count:
                    await asyncio.sleep(2 ** attempt)

        self._deliveries[webhook.id].append(delivery)
        return delivery

    async def _send(self, webhook: Webhook, payload: dict) -> dict:
        """Send HTTP POST to webhook URL."""
        body = str(payload)

        # Build signature
        signature = self._sign(body, webhook.secret)

        headers = {
            "Content-Type": "application/json",
            "X-ScrapeMirror-Event": payload["event"],
            "X-ScrapeMirror-Timestamp": str(payload["timestamp"]),
            "X-ScrapeMirror-Signature": signature,
            **webhook.headers,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(webhook.url, content=body, headers=headers)
            return {"status": resp.status_code, "body": resp.text}

    @staticmethod
    def _sign(payload: str, secret: str) -> str:
        """Generate HMAC-SHA256 signature."""
        return hmac.new(
            secret.encode(),
            payload.encode(),
            hashlib.sha256,
        ).hexdigest()

    @staticmethod
    def verify_signature(payload: str, signature: str, secret: str) -> bool:
        """Verify incoming webhook signature."""
        expected = WebhookManager._sign(payload, secret)
        return hmac.compare_digest(expected, signature)

    def get_deliveries(self, webhook_id: str) -> list[WebhookDelivery]:
        return self._deliveries.get(webhook_id, [])

    def list_webhooks(self) -> list[Webhook]:
        return list(self._webhooks.values())

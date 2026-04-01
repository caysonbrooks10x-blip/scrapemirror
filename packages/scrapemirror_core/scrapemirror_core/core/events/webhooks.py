import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..observability.logging import get_logger
from ..storage.models import Webhook, WebhookDelivery

log = get_logger(__name__)


async def emit_event(
    db: AsyncSession,
    project_id: str,
    event_type: str,
    payload: dict[str, Any],
) -> list[WebhookDelivery]:
    """Emit event to all active webhooks for a project."""
    result = await db.execute(
        select(Webhook).where(
            Webhook.project_id == project_id,
            Webhook.is_active == True,  # noqa: E712
            Webhook.events.contains([event_type]),
        )
    )
    webhooks = result.scalars().all()
    deliveries = []
    for webhook in webhooks:
        delivery = await _deliver_webhook(db, webhook, event_type, payload)
        deliveries.append(delivery)
    return deliveries


async def _deliver_webhook(
    db: AsyncSession,
    webhook: Webhook,
    event_type: str,
    payload: dict,
) -> WebhookDelivery:
    body = json.dumps(
        {
            "event": event_type,
            "payload": payload,
            "timestamp": datetime.utcnow().isoformat(),
        }
    )
    sig = hmac.new(webhook.secret.encode(), body.encode(), hashlib.sha256).hexdigest()

    delivery = WebhookDelivery(
        webhook_id=webhook.id,
        event_type=event_type,
        payload=payload,
        attempts=1,
    )
    db.add(delivery)

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                webhook.url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-ScrapeMirror-Event": event_type,
                    "X-ScrapeMirror-Signature": f"sha256={sig}",
                    "X-ScrapeMirror-Delivery": str(delivery.id),
                },
            )
            delivery.status_code = response.status_code
            delivery.success = 200 <= response.status_code < 300
            delivery.delivered_at = datetime.utcnow()
            log.info(
                "webhook_delivered",
                event=event_type,
                url=webhook.url,
                status=response.status_code,
            )
    except Exception as e:
        delivery.error = str(e)
        delivery.success = False
        log.error("webhook_delivery_failed", event=event_type, url=webhook.url, error=str(e))

    await db.flush()
    return delivery

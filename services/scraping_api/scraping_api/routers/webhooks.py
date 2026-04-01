import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Webhook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()

VALID_EVENTS = ["job.completed", "job.failed", "monitor.changed", "crawl.completed"]


class WebhookCreate(BaseModel):
    url: str
    events: list[str] = Field(..., min_length=1)
    secret: str | None = None


class WebhookResponse(BaseModel):
    id: str
    url: str
    events: list[str]
    is_active: bool
    created_at: datetime


@router.post("/{project_id}/webhooks", response_model=WebhookResponse, status_code=201)
async def create_webhook(project_id: str, body: WebhookCreate, db: AsyncSession = Depends(get_db)):
    invalid = [e for e in body.events if e not in VALID_EVENTS]
    if invalid:
        raise HTTPException(
            status_code=422, detail=f"Invalid events: {invalid}. Valid: {VALID_EVENTS}"
        )

    webhook = Webhook(
        project_id=project_id,
        url=body.url,
        secret=body.secret or secrets.token_urlsafe(32),
        events=body.events,
    )
    db.add(webhook)
    await db.flush()
    await db.refresh(webhook)
    await db.commit()
    return WebhookResponse(
        id=str(webhook.id),
        url=webhook.url,
        events=webhook.events,
        is_active=webhook.is_active,
        created_at=webhook.created_at,
    )


@router.get("/{project_id}/webhooks", response_model=list[WebhookResponse])
async def list_webhooks(project_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Webhook).where(Webhook.project_id == project_id))
    return [
        WebhookResponse(
            id=str(w.id), url=w.url, events=w.events, is_active=w.is_active, created_at=w.created_at
        )
        for w in result.scalars().all()
    ]


@router.delete("/{project_id}/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(project_id: str, webhook_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Webhook).where(Webhook.id == webhook_id, Webhook.project_id == project_id)
    )
    webhook = result.scalar_one_or_none()
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    await db.delete(webhook)
    await db.commit()

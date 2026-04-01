from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Monitor, MonitorRun
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


class RunResponse(BaseModel):
    id: str
    monitor_id: str
    status: str
    changed: bool
    content_hash: str | None
    extracted_value: str | None
    previous_value: str | None
    error: str | None
    duration_ms: int | None
    ran_at: datetime


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.get("/{monitor_id}/runs", response_model=list[RunResponse])
async def list_runs(
    monitor_id: str,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
    limit: int = 50,
    offset: int = 0,
    changed_only: bool = False,
):
    # Verify monitor belongs to project
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Monitor not found")

    query = (
        select(MonitorRun)
        .where(MonitorRun.monitor_id == monitor_id)
        .order_by(MonitorRun.ran_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if changed_only:
        query = query.where(MonitorRun.changed)

    result = await db.execute(query)
    runs = result.scalars().all()
    return [
        RunResponse(
            id=str(r.id),
            monitor_id=str(r.monitor_id),
            status=r.status.value,
            changed=r.changed,
            content_hash=r.content_hash,
            extracted_value=r.extracted_value,
            previous_value=r.previous_value,
            error=r.error,
            duration_ms=r.duration_ms,
            ran_at=r.ran_at,
        )
        for r in runs
    ]


@router.get("/{monitor_id}/runs/{run_id}", response_model=RunResponse)
async def get_run(
    monitor_id: str, run_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(MonitorRun).where(MonitorRun.id == run_id, MonitorRun.monitor_id == monitor_id)
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return RunResponse(
        id=str(run.id),
        monitor_id=str(run.monitor_id),
        status=run.status.value,
        changed=run.changed,
        content_hash=run.content_hash,
        extracted_value=run.extracted_value,
        previous_value=run.previous_value,
        error=run.error,
        duration_ms=run.duration_ms,
        ran_at=run.ran_at,
    )

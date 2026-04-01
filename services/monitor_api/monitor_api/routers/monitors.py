import contextlib
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.scheduler.scheduler import get_scheduler
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import ChangeDetectionMode, Monitor
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .run_helpers import run_monitor_now

log = get_logger(__name__)
router = APIRouter()


class MonitorCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    url: str
    schedule: str = Field(..., description="Cron expression e.g. '0 */6 * * *'")
    extraction_config: dict = Field(default_factory=dict)
    change_detection_mode: str = Field(
        default="content_hash", pattern="^(exact|content_hash|numeric_threshold)$"
    )
    change_threshold: float | None = None


class MonitorResponse(BaseModel):
    id: str
    project_id: str
    name: str
    url: str
    schedule: str
    extraction_config: dict
    change_detection_mode: str
    is_active: bool
    last_run_at: datetime | None
    last_changed_at: datetime | None
    created_at: datetime


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


def _to_response(m: Monitor) -> MonitorResponse:
    return MonitorResponse(
        id=str(m.id),
        project_id=str(m.project_id),
        name=m.name,
        url=m.url,
        schedule=m.schedule,
        extraction_config=m.extraction_config,
        change_detection_mode=m.change_detection_mode.value,
        is_active=m.is_active,
        last_run_at=m.last_run_at,
        last_changed_at=m.last_changed_at,
        created_at=m.created_at,
    )


@router.post("/", response_model=MonitorResponse, status_code=201)
async def create_monitor(
    body: MonitorCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    monitor = Monitor(
        project_id=api_key.project_id,
        name=body.name,
        url=body.url,
        schedule=body.schedule,
        extraction_config=body.extraction_config,
        change_detection_mode=ChangeDetectionMode(body.change_detection_mode),
        change_threshold=body.change_threshold,
    )
    db.add(monitor)
    await db.flush()
    await db.refresh(monitor)

    # Schedule the monitor
    scheduler = get_scheduler()
    job_id = f"monitor_{monitor.id}"
    scheduler.add_job(
        run_monitor_now,
        trigger="cron",
        id=job_id,
        args=[str(monitor.id)],
        **_parse_cron(body.schedule),
        replace_existing=True,
    )
    monitor.apscheduler_job_id = job_id
    await db.commit()
    log.info("monitor_created", monitor_id=str(monitor.id), url=body.url, schedule=body.schedule)
    return _to_response(monitor)


def _parse_cron(cron: str) -> dict:
    parts = cron.strip().split()
    if len(parts) != 5:
        raise HTTPException(status_code=422, detail=f"Invalid cron expression: {cron}")
    keys = ["minute", "hour", "day", "month", "day_of_week"]
    return dict(zip(keys, parts, strict=False))


@router.get("/", response_model=list[MonitorResponse])
async def list_monitors(db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)):
    result = await db.execute(
        select(Monitor)
        .where(Monitor.project_id == api_key.project_id)
        .order_by(Monitor.created_at.desc())
    )
    return [_to_response(m) for m in result.scalars().all()]


@router.get("/{monitor_id}", response_model=MonitorResponse)
async def get_monitor(
    monitor_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return _to_response(m)


@router.delete("/{monitor_id}", status_code=204)
async def delete_monitor(
    monitor_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    scheduler = get_scheduler()
    if m.apscheduler_job_id:
        with contextlib.suppress(Exception):
            scheduler.remove_job(m.apscheduler_job_id)
    await db.delete(m)
    await db.commit()


@router.post("/{monitor_id}/run", response_model=dict)
async def trigger_run(
    monitor_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    """Manually trigger a monitor run."""
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    await run_monitor_now(monitor_id)
    return {"status": "triggered", "monitor_id": monitor_id}


@router.patch("/{monitor_id}/pause", response_model=MonitorResponse)
async def pause_monitor(
    monitor_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    scheduler = get_scheduler()
    if m.apscheduler_job_id:
        with contextlib.suppress(Exception):
            scheduler.pause_job(m.apscheduler_job_id)
    m.is_active = False
    await db.commit()
    return _to_response(m)


@router.patch("/{monitor_id}/resume", response_model=MonitorResponse)
async def resume_monitor(
    monitor_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.project_id == api_key.project_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    scheduler = get_scheduler()
    if m.apscheduler_job_id:
        with contextlib.suppress(Exception):
            scheduler.resume_job(m.apscheduler_job_id)
    m.is_active = True
    await db.commit()
    return _to_response(m)

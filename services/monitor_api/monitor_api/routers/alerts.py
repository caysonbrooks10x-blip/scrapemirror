from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Monitor, MonitorRun
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


class AlertSummary(BaseModel):
    monitor_id: str
    monitor_name: str
    url: str
    last_changed_at: datetime | None
    changes_last_24h: int
    changes_last_7d: int
    last_run_status: str | None


@router.get("/summary")
async def get_alert_summary(db: AsyncSession = Depends(get_db)):
    """Return change summary across all monitors for dashboard."""
    now = datetime.utcnow()
    last_24h = now - timedelta(hours=24)
    last_7d = now - timedelta(days=7)

    monitors_result = await db.execute(select(Monitor))
    monitors = monitors_result.scalars().all()

    summaries = []
    for monitor in monitors:
        runs_24h = await db.execute(
            select(MonitorRun).where(
                and_(
                    MonitorRun.monitor_id == monitor.id,
                    MonitorRun.ran_at >= last_24h,
                    MonitorRun.changed,
                )
            )
        )
        runs_7d = await db.execute(
            select(MonitorRun).where(
                and_(
                    MonitorRun.monitor_id == monitor.id,
                    MonitorRun.ran_at >= last_7d,
                    MonitorRun.changed,
                )
            )
        )
        latest_run = await db.execute(
            select(MonitorRun)
            .where(MonitorRun.monitor_id == monitor.id)
            .order_by(MonitorRun.ran_at.desc())
            .limit(1)
        )
        latest = latest_run.scalar_one_or_none()

        summaries.append(
            AlertSummary(
                monitor_id=str(monitor.id),
                monitor_name=monitor.name,
                url=monitor.url,
                last_changed_at=monitor.last_changed_at,
                changes_last_24h=len(runs_24h.scalars().all()),
                changes_last_7d=len(runs_7d.scalars().all()),
                last_run_status=latest.status.value if latest else None,
            )
        )

    return summaries

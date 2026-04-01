"""APScheduler-based job scheduler for scraping tasks."""
from __future__ import annotations

import logging
from typing import Optional, Callable, Awaitable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import uuid

try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
    from apscheduler.triggers.date import DateTrigger
    APSCHEDULER_AVAILABLE = True
except ImportError:
    APSCHEDULER_AVAILABLE = False
    AsyncIOScheduler = None

log = logging.getLogger(__name__)


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"


class TriggerType(str, Enum):
    CRON = "cron"
    INTERVAL = "interval"
    ONCE = "once"


@dataclass
class ScheduledJob:
    id: str
    name: str
    trigger_type: TriggerType
    cron_expression: Optional[str] = None
    interval_seconds: Optional[int] = None
    run_once_at: Optional[datetime] = None
    max_runs: Optional[int] = None
    job_url: Optional[str] = None
    job_config: dict = field(default_factory=dict)
    status: JobStatus = JobStatus.PENDING
    runs: int = 0
    last_run: Optional[datetime] = None
    next_run: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.utcnow)


class ScrapeScheduler:
    """
    APScheduler-based scheduler for scraping jobs.
    Supports cron expressions, interval-based, and one-time runs.
    """

    def __init__(self, timezone: str = "UTC"):
        if not APSCHEDULER_AVAILABLE:
            raise RuntimeError("APScheduler not installed. Run: pip install apscheduler")
        self._scheduler = AsyncIOScheduler(timezone=timezone)
        self._jobs: dict[str, ScheduledJob] = {}
        self._handlers: dict[str, Callable[[ScheduledJob], Awaitable]] = {}
        self._started = False

    def register_handler(self, job_id: str,
                       handler: Callable[[ScheduledJob], Awaitable]) -> None:
        """Register async handler for a job."""
        self._handlers[job_id] = handler

    async def _run_job(self, job: ScheduledJob) -> None:
        job.status = JobStatus.RUNNING
        job.runs += 1
        job.last_run = datetime.utcnow()
        log.info(f"scheduler: running job {job.id} ({job.name}) — run #{job.runs}")

        try:
            handler = self._handlers.get(job.id)
            if handler:
                await handler(job)
            job.status = JobStatus.COMPLETED
        except Exception as e:
            log.error(f"scheduler: job {job.id} failed — {e}")
            job.status = JobStatus.FAILED

        if job.max_runs and job.runs >= job.max_runs:
            self.remove_job(job.id)
            log.info(f"scheduler: job {job.id} reached max_runs ({job.max_runs}), removed")

    def add_cron_job(
        self,
        name: str,
        cron_expr: str,
        url: str,
        config: Optional[dict] = None,
        max_runs: Optional[int] = None,
    ) -> str:
        """
        Add a cron-based job.
        cron_expr format: "minute hour day month weekday"
        Examples: "*/5 * * * *" (every 5 min), "0 9 * * 1-5" (9am weekdays)
        """
        job_id = str(uuid.uuid4())
        job = ScheduledJob(
            id=job_id,
            name=name,
            trigger_type=TriggerType.CRON,
            cron_expression=cron_expr,
            job_url=url,
            job_config=config or {},
            max_runs=max_runs,
        )
        self._jobs[job_id] = job

        parts = cron_expr.split()
        trigger_kwargs = {}
        if len(parts) >= 5:
            trigger_kwargs = {
                "minute": parts[0], "hour": parts[1],
                "day": parts[2], "month": parts[3], "day_of_week": parts[4],
            }
            trigger = CronTrigger(**trigger_kwargs)
        else:
            trigger = CronTrigger.from_cron_expression(cron_expr)

        async def wrapped():
            await self._run_job(job)

        self._scheduler.add_job(wrapped, trigger, id=job_id)
        aps_job = self._scheduler.get_job(job_id)
        job.next_run = getattr(aps_job, "next_run_time", None)
        job.status = JobStatus.PENDING
        log.info(f"scheduler: added cron job {job_id} ({job.name}) — {cron_expr}")
        return job_id

    def add_interval_job(
        self,
        name: str,
        interval_seconds: int,
        url: str,
        config: Optional[dict] = None,
        max_runs: Optional[int] = None,
    ) -> str:
        """Add an interval-based job."""
        job_id = str(uuid.uuid4())
        job = ScheduledJob(
            id=job_id,
            name=name,
            trigger_type=TriggerType.INTERVAL,
            interval_seconds=interval_seconds,
            job_url=url,
            job_config=config or {},
            max_runs=max_runs,
        )
        self._jobs[job_id] = job

        trigger = IntervalTrigger(seconds=interval_seconds)

        async def wrapped():
            await self._run_job(job)

        self._scheduler.add_job(wrapped, trigger, id=job_id)
        aps_job = self._scheduler.get_job(job_id)
        job.next_run = getattr(aps_job, "next_run_time", None)
        job.status = JobStatus.PENDING
        return job_id

    def add_once_job(
        self,
        name: str,
        run_at: datetime,
        url: str,
        config: Optional[dict] = None,
    ) -> str:
        """Add a one-time job."""
        job_id = str(uuid.uuid4())
        job = ScheduledJob(
            id=job_id,
            name=name,
            trigger_type=TriggerType.ONCE,
            run_once_at=run_at,
            job_url=url,
            job_config=config or {},
        )
        self._jobs[job_id] = job

        trigger = DateTrigger(run_date=run_at)

        async def wrapped():
            await self._run_job(job)

        self._scheduler.add_job(wrapped, trigger, id=job_id)
        job.status = JobStatus.PENDING
        return job_id

    def pause_job(self, job_id: str) -> bool:
        if job_id in self._jobs:
            self._scheduler.pause_job(job_id)
            self._jobs[job_id].status = JobStatus.PAUSED
            return True
        return False

    def resume_job(self, job_id: str) -> bool:
        if job_id in self._jobs:
            self._scheduler.resume_job(job_id)
            self._jobs[job_id].status = JobStatus.PENDING
            return True
        return False

    def remove_job(self, job_id: str) -> bool:
        if job_id in self._jobs:
            self._scheduler.remove_job(job_id)
            self._jobs.pop(job_id)
            self._handlers.pop(job_id, None)
            return True
        return False

    def get_job(self, job_id: str) -> Optional[ScheduledJob]:
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[ScheduledJob]:
        return list(self._jobs.values())

    def start(self) -> None:
        if not self._started:
            self._scheduler.start()
            self._started = True
            log.info("scheduler: started")

    def shutdown(self, wait: bool = True) -> None:
        self._scheduler.shutdown(wait=wait)
        self._started = False
        log.info("scheduler: shutdown")

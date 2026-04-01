"""Tests for scheduler system."""
import pytest
from datetime import datetime, timedelta
from scrapemirror_core.core.scheduler.scheduler import (
    ScrapeScheduler, ScheduledJob, JobStatus, TriggerType
)


class TestScheduledJob:
    def test_job_defaults(self):
        job = ScheduledJob(
            id="test-1",
            name="Test Job",
            trigger_type=TriggerType.CRON,
        )
        assert job.status == JobStatus.PENDING
        assert job.runs == 0
        assert job.next_run is None


class TestScrapeScheduler:
    def test_scheduler_init(self):
        scheduler = ScrapeScheduler()
        assert scheduler._started is False
        assert len(scheduler._jobs) == 0

    def test_add_cron_job(self):
        scheduler = ScrapeScheduler()
        job_id = scheduler.add_cron_job(
            name="test-cron",
            cron_expr="*/5 * * * *",
            url="https://example.com",
        )
        assert job_id is not None
        assert len(scheduler._jobs) == 1
        job = scheduler.get_job(job_id)
        assert job is not None
        assert job.name == "test-cron"
        assert job.trigger_type == TriggerType.CRON

    def test_add_interval_job(self):
        scheduler = ScrapeScheduler()
        job_id = scheduler.add_interval_job(
            name="test-interval",
            interval_seconds=60,
            url="https://example.com",
        )
        assert job_id is not None
        job = scheduler.get_job(job_id)
        assert job.trigger_type == TriggerType.INTERVAL
        assert job.interval_seconds == 60

    def test_add_once_job(self):
        scheduler = ScrapeScheduler()
        run_at = datetime.utcnow() + timedelta(hours=1)
        job_id = scheduler.add_once_job(
            name="test-once",
            run_at=run_at,
            url="https://example.com",
        )
        assert job_id is not None
        job = scheduler.get_job(job_id)
        assert job.trigger_type == TriggerType.ONCE

    def test_pause_and_resume(self):
        scheduler = ScrapeScheduler()
        job_id = scheduler.add_interval_job(
            name="pause-test",
            interval_seconds=60,
            url="https://example.com",
        )
        assert scheduler.pause_job(job_id)
        assert scheduler.get_job(job_id).status == JobStatus.PAUSED
        assert scheduler.resume_job(job_id)
        assert scheduler.get_job(job_id).status == JobStatus.PENDING

    def test_remove_job(self):
        scheduler = ScrapeScheduler()
        job_id = scheduler.add_interval_job(
            name="remove-test",
            interval_seconds=60,
            url="https://example.com",
        )
        assert scheduler.remove_job(job_id)
        assert scheduler.get_job(job_id) is None
        assert len(scheduler.list_jobs()) == 0

    def test_remove_nonexistent(self):
        scheduler = ScrapeScheduler()
        assert scheduler.remove_job("nonexistent") is False

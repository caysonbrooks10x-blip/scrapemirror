from arq.connections import RedisSettings

from ..config import get_settings
from ..observability.logging import configure_logging, get_logger

log = get_logger(__name__)


async def task_scrape_url(ctx: dict, job_id: str, url: str, config: dict) -> dict:
    """ARQ task: scrape a single URL."""
    configure_logging()
    from datetime import datetime

    from sqlalchemy import update as sa_update

    from ..browser.pool import BrowserWorkerPool
    from ..extraction.engine import ExtractionEngine
    from ..fetcher.http import HTTPFetcher
    from ..storage.database import get_session_factory
    from ..storage.models import Job, JobStatus, Page

    task_log = get_logger(__name__).bind(job_id=job_id, url=url)
    task_log.info("task_scrape_start")

    factory = get_session_factory()
    async with factory() as db:
        await db.execute(
            sa_update(Job)
            .where(Job.id == job_id)
            .values(status=JobStatus.running, started_at=datetime.utcnow())
        )
        await db.commit()

    fetch_mode = config.get("fetch_mode", "http")

    try:
        if fetch_mode == "browser":
            pool: BrowserWorkerPool = ctx.get("browser_pool")
            if not pool:
                pool = BrowserWorkerPool()
                await pool.start()
            result = await pool.fetch(
                url,
                screenshot=config.get("screenshot", False),
                wait_for=config.get("wait_for"),
                actions=config.get("actions"),
            )
            html = result.content
            status_code = result.status_code
            screenshot_path = result.screenshot_path
            error = result.error
        else:
            fetcher: HTTPFetcher = ctx.get("http_fetcher")
            if not fetcher:
                fetcher = HTTPFetcher()
                await fetcher.start()
            result = await fetcher.fetch(
                url,
                headers=config.get("headers"),
                cookies=config.get("cookies"),
            )
            html = result.content
            status_code = result.status_code
            screenshot_path = None
            error = result.error

        engine = ExtractionEngine()
        extracted = engine.full_extract(html, url=url, config=config)

        async with factory() as db:
            page = Page(
                job_id=job_id,
                url=url,
                status_code=status_code,
                raw_html=html if config.get("include_raw_html", False) else None,
                markdown=extracted.markdown,
                extracted_data=extracted.structured,
                metadata={
                    "title": extracted.title,
                    "links_count": len(extracted.links),
                },
                error=error,
            )
            db.add(page)
            await db.execute(
                sa_update(Job)
                .where(Job.id == job_id)
                .values(
                    status=JobStatus.completed if not error else JobStatus.failed,
                    completed_at=datetime.utcnow(),
                    result={
                        "markdown": extracted.markdown,
                        "structured": extracted.structured,
                        "title": extracted.title,
                        "content_hash": extracted.content_hash,
                        "screenshot_path": screenshot_path,
                    },
                    error=error,
                )
            )
            await db.commit()
            task_log.info("task_scrape_done", status_code=status_code, error=error)
            return {"job_id": job_id, "status": "completed" if not error else "failed"}

    except Exception as e:
        task_log.error("task_scrape_exception", error=str(e))
        async with factory() as db:
            await db.execute(
                sa_update(Job)
                .where(Job.id == job_id)
                .values(
                    status=JobStatus.failed,
                    completed_at=datetime.utcnow(),
                    error=str(e),
                )
            )
            await db.commit()
        raise


async def task_run_monitor(ctx: dict, monitor_id: str) -> dict:
    """ARQ task: run a monitor check."""
    configure_logging()
    task_log = get_logger(__name__).bind(monitor_id=monitor_id)
    task_log.info("task_monitor_run_start")

    import re
    import time
    from datetime import datetime

    from sqlalchemy import select
    from sqlalchemy import update as sa_update

    from ..extraction.engine import ExtractionEngine
    from ..fetcher.http import HTTPFetcher
    from ..storage.database import get_session_factory
    from ..storage.models import JobStatus, Monitor, MonitorRun

    factory = get_session_factory()

    async with factory() as db:
        result = await db.execute(select(Monitor).where(Monitor.id == monitor_id))
        monitor = result.scalar_one_or_none()
        if not monitor:
            task_log.error("monitor_not_found")
            return {"error": "monitor_not_found"}

        fetcher = HTTPFetcher()
        await fetcher.start()
        start = time.monotonic()

        try:
            fetch_result = await fetcher.fetch(monitor.url)
            engine = ExtractionEngine()
            extracted = engine.full_extract(
                fetch_result.content, url=monitor.url, config=monitor.extraction_config
            )
            duration_ms = int((time.monotonic() - start) * 1000)

            changed = False
            previous_value = monitor.last_content_hash

            if monitor.change_detection_mode == "content_hash":
                changed = extracted.content_hash != monitor.last_content_hash
            elif monitor.change_detection_mode == "exact":
                changed = extracted.text != monitor.last_content_hash
            elif monitor.change_detection_mode == "numeric_threshold":
                numbers = re.findall(r"\d+\.?\d*", extracted.text or "")
                if numbers:
                    current_val = float(numbers[0])
                    try:
                        prev_val = float(monitor.last_content_hash or "0")
                        threshold = monitor.change_threshold or 0.0
                        changed = abs(current_val - prev_val) / max(prev_val, 1) > threshold / 100
                    except (ValueError, ZeroDivisionError):
                        changed = True

            run = MonitorRun(
                monitor_id=monitor_id,
                status=JobStatus.completed,
                changed=changed,
                content_hash=extracted.content_hash,
                extracted_value=extracted.text[:500] if extracted.text else None,
                previous_value=previous_value,
                duration_ms=duration_ms,
            )
            db.add(run)

            if changed:
                await db.execute(
                    sa_update(Monitor)
                    .where(Monitor.id == monitor_id)
                    .values(
                        last_content_hash=extracted.content_hash,
                        last_changed_at=datetime.utcnow(),
                        last_run_at=datetime.utcnow(),
                    )
                )
            else:
                await db.execute(
                    sa_update(Monitor)
                    .where(Monitor.id == monitor_id)
                    .values(last_run_at=datetime.utcnow())
                )

            await db.commit()
            task_log.info("task_monitor_run_done", changed=changed, duration_ms=duration_ms)
            return {"monitor_id": monitor_id, "changed": changed}
        finally:
            await fetcher.stop()


def get_redis_settings() -> RedisSettings:
    settings = get_settings()
    return RedisSettings.from_dsn(settings.redis_url)


class WorkerSettings:
    functions = [task_scrape_url, task_run_monitor]
    redis_settings = get_redis_settings()
    max_jobs = 20
    queue_read_limit = 10
    health_check_interval = 10
    job_timeout = 300
    queues = ["queue:high", "queue:normal", "queue:low"]

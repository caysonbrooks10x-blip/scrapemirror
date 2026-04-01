"""Helper for running monitors — used by scheduler and manual trigger."""

import re
import time
from datetime import datetime

from scrapemirror_core.core.extraction.engine import ExtractionEngine
from scrapemirror_core.core.fetcher.http import HTTPFetcher
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_session_factory
from scrapemirror_core.core.storage.models import JobStatus, Monitor, MonitorRun
from sqlalchemy import select
from sqlalchemy import update as sa_update

log = get_logger(__name__)


async def run_monitor_now(monitor_id: str) -> dict:
    factory = get_session_factory()
    async with factory() as db:
        result = await db.execute(select(Monitor).where(Monitor.id == monitor_id))
        monitor = result.scalar_one_or_none()
        if not monitor:
            log.error("run_monitor_not_found", monitor_id=monitor_id)
            return {"error": "not_found"}

        fetcher = HTTPFetcher()
        await fetcher.start()
        engine = ExtractionEngine()
        start = time.monotonic()
        error = None

        try:
            fetch_result = await fetcher.fetch(monitor.url)
            if not fetch_result.ok:
                raise ValueError(f"Fetch failed: HTTP {fetch_result.status_code}")

            extracted = engine.full_extract(
                fetch_result.content, url=monitor.url, config=monitor.extraction_config
            )
            duration_ms = int((time.monotonic() - start) * 1000)

            changed = _detect_change(monitor, extracted)
            current_value = _get_current_value(monitor, extracted)

            run = MonitorRun(
                monitor_id=monitor_id,
                status=JobStatus.completed,
                changed=changed,
                content_hash=extracted.content_hash,
                extracted_value=current_value,
                previous_value=monitor.last_content_hash,
                duration_ms=duration_ms,
            )
            db.add(run)

            update_vals = {"last_run_at": datetime.utcnow()}
            if changed:
                update_vals["last_content_hash"] = extracted.content_hash
                update_vals["last_changed_at"] = datetime.utcnow()

            await db.execute(
                sa_update(Monitor).where(Monitor.id == monitor_id).values(**update_vals)
            )
            await db.commit()

            log.info(
                "monitor_run_complete",
                monitor_id=monitor_id,
                changed=changed,
                duration_ms=duration_ms,
            )
            return {"monitor_id": monitor_id, "changed": changed, "duration_ms": duration_ms}

        except Exception as e:
            error = str(e)
            duration_ms = int((time.monotonic() - start) * 1000)
            run = MonitorRun(
                monitor_id=monitor_id,
                status=JobStatus.failed,
                changed=False,
                error=error,
                duration_ms=duration_ms,
            )
            db.add(run)
            await db.execute(
                sa_update(Monitor)
                .where(Monitor.id == monitor_id)
                .values(last_run_at=datetime.utcnow())
            )
            await db.commit()
            log.error("monitor_run_failed", monitor_id=monitor_id, error=error)
            return {"error": error}
        finally:
            await fetcher.stop()


def _detect_change(monitor: Monitor, extracted) -> bool:
    mode = monitor.change_detection_mode.value
    if mode == "content_hash":
        return extracted.content_hash != monitor.last_content_hash
    elif mode == "exact":
        return (extracted.text or "") != (monitor.last_content_hash or "")
    elif mode == "numeric_threshold":
        numbers = re.findall(r"\d+\.?\d*", extracted.text or "")
        if not numbers:
            return False
        try:
            current_val = float(numbers[0])
            prev_val = float(monitor.last_content_hash or "0")
            threshold = monitor.change_threshold or 0.0
            denom = max(abs(prev_val), 1)
            return abs(current_val - prev_val) / denom > threshold / 100
        except (ValueError, ZeroDivisionError):
            return True
    return False


def _get_current_value(monitor: Monitor, extracted) -> str:
    mode = monitor.change_detection_mode.value
    if mode == "numeric_threshold":
        numbers = re.findall(r"\d+\.?\d*", extracted.text or "")
        return numbers[0] if numbers else ""
    return (extracted.text or "")[:500]

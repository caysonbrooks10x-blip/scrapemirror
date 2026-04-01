from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Job, JobStatus, Page
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class ScrapeRequest(BaseModel):
    url: str = Field(..., description="URL to scrape")
    fetch_mode: str = Field(default="http", pattern="^(http|browser|auto)$")
    wait_for: str | None = Field(
        default=None, description="CSS selector to wait for (browser mode)"
    )
    headers: dict[str, str] | None = None
    cookies: dict[str, str] | None = None
    actions: list[dict] | None = None
    include_raw_html: bool = False
    include_links: bool = True
    extraction_method: str = Field(default="auto", pattern="^(auto|css|xpath|llm)$")
    css_selectors: dict[str, str] | None = None
    xpath_selectors: dict[str, str] | None = None
    screenshot: bool = False
    timeout_ms: int = Field(default=30000, ge=1000, le=120000)


class ScrapeResponse(BaseModel):
    job_id: str
    url: str
    status: str
    markdown: str | None = None
    html: str | None = None
    structured: dict | None = None
    title: str | None = None
    content_hash: str | None = None
    screenshot_path: str | None = None
    status_code: int | None = None
    duration_ms: int | None = None
    error: str | None = None


async def get_api_key(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_api_key: str = Header(alias="X-API-Key"),
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.post("/scrape", response_model=ScrapeResponse)
async def scrape_url(
    body: ScrapeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """Synchronous scrape — waits for result."""
    import time

    start = time.monotonic()

    job = Job(
        project_id=api_key.project_id,
        job_type="scrape",
        status=JobStatus.running,
        url=body.url,
        config=body.model_dump(),
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)
    job_id = str(job.id)

    config = body.model_dump()
    error = None
    html = ""
    status_code = 0
    screenshot_path = None

    try:
        if body.fetch_mode == "browser" or (body.fetch_mode == "auto" and body.actions):
            pool = request.app.state.browser_pool
            if not pool:
                raise HTTPException(status_code=503, detail="Browser pool unavailable")
            result = await pool.fetch(
                body.url,
                wait_for=body.wait_for,
                actions=body.actions,
                screenshot=body.screenshot,
                timeout_ms=body.timeout_ms,
                headers=body.headers,
            )
            html = result.content
            status_code = result.status_code
            screenshot_path = result.screenshot_path
            error = result.error
        else:
            fetcher = request.app.state.http_fetcher
            result = await fetcher.fetch(
                body.url,
                headers=body.headers,
                cookies=body.cookies,
            )
            html = result.content
            status_code = result.status_code
            error = result.error

        engine = request.app.state.extraction_engine
        extracted = engine.full_extract(html, url=body.url, config=config)

        duration_ms = int((time.monotonic() - start) * 1000)

        page = Page(
            job_id=job_id,
            url=body.url,
            status_code=status_code,
            raw_html=html if body.include_raw_html else None,
            markdown=extracted.markdown,
            extracted_data=extracted.structured,
            metadata={"title": extracted.title, "links_count": len(extracted.links)},
            fetch_duration_ms=duration_ms,
            error=error,
        )
        db.add(page)

        job.status = JobStatus.completed if not error else JobStatus.failed
        job.result = {
            "markdown": extracted.markdown,
            "structured": extracted.structured,
            "title": extracted.title,
            "content_hash": extracted.content_hash,
        }
        job.error = error
        job.completed_at = datetime.utcnow()
        await db.commit()

        return ScrapeResponse(
            job_id=job_id,
            url=body.url,
            status="completed" if not error else "failed",
            markdown=extracted.markdown,
            html=html if body.include_raw_html else None,
            structured=extracted.structured,
            title=extracted.title,
            content_hash=extracted.content_hash,
            screenshot_path=screenshot_path,
            status_code=status_code,
            duration_ms=duration_ms,
            error=error,
        )

    except HTTPException:
        raise
    except Exception as e:
        log.error("scrape_endpoint_error", url=body.url, error=str(e))
        job.status = JobStatus.failed
        job.error = str(e)
        await db.commit()
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/scrape/async", response_model=dict)
async def scrape_url_async(
    body: ScrapeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """Async scrape — returns job_id immediately, poll /jobs/{id} for result."""
    from datetime import datetime

    import arq
    from scrapemirror_core.core.queue.worker import get_redis_settings

    job = Job(
        project_id=api_key.project_id,
        job_type="scrape",
        status=JobStatus.queued,
        url=body.url,
        config=body.model_dump(),
        queued_at=datetime.utcnow(),
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)
    job_id = str(job.id)

    pool = await arq.create_pool(get_redis_settings())
    arq_job = await pool.enqueue_job(
        "task_scrape_url",
        job_id,
        body.url,
        body.model_dump(),
        _queue_name="queue:normal",
    )
    job.arq_job_id = arq_job.job_id
    await db.commit()
    await pool.aclose()

    return {"job_id": job_id, "status": "queued", "url": body.url}

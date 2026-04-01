import time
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
    url: str
    fetch_mode: str = Field(default="http", pattern="^(http|browser|auto)$")
    include_raw_html: bool = False
    include_links: bool = True
    screenshot: bool = False
    extraction_method: str = Field(default="auto")
    css_selectors: dict[str, str] | None = None
    xpath_selectors: dict[str, str] | None = None
    wait_for: str | None = None
    headers: dict[str, str] | None = None
    timeout_ms: int = 30000


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.post("/scrape")
async def scrape_single(
    body: ScrapeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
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

    html, status_code, screenshot_path, error = "", 0, None, None

    try:
        use_browser = body.fetch_mode == "browser" or (body.fetch_mode == "auto" and body.wait_for)
        if use_browser:
            pool = request.app.state.browser_pool
            if not pool:
                raise HTTPException(status_code=503, detail="Browser pool unavailable")
            result = await pool.fetch(
                body.url,
                screenshot=body.screenshot,
                wait_for=body.wait_for,
                headers=body.headers,
                timeout_ms=body.timeout_ms,
            )
            html, status_code, screenshot_path, error = (
                result.content,
                result.status_code,
                result.screenshot_path,
                result.error,
            )
        else:
            fetcher = request.app.state.http_fetcher
            result = await fetcher.fetch(body.url, headers=body.headers)
            html, status_code, error = result.content, result.status_code, result.error

        engine = request.app.state.extraction_engine
        extracted = engine.full_extract(html, url=body.url, config=body.model_dump())
        duration_ms = int((time.monotonic() - start) * 1000)

        page = Page(
            job_id=job.id,
            url=body.url,
            status_code=status_code,
            raw_html=html if body.include_raw_html else None,
            markdown=extracted.markdown,
            extracted_data=extracted.structured,
            metadata={
                "title": extracted.title,
                "links": extracted.links if body.include_links else [],
            },
            fetch_duration_ms=duration_ms,
            error=error,
        )
        db.add(page)
        job.status = JobStatus.completed if not error else JobStatus.failed
        job.completed_at = datetime.utcnow()
        await db.commit()

        return {
            "job_id": str(job.id),
            "url": body.url,
            "status_code": status_code,
            "markdown": extracted.markdown,
            "html": html if body.include_raw_html else None,
            "structured": extracted.structured,
            "title": extracted.title,
            "links": extracted.links if body.include_links else None,
            "content_hash": extracted.content_hash,
            "screenshot_path": screenshot_path,
            "duration_ms": duration_ms,
            "error": error,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error("crawler_scrape_error", url=body.url, error=str(e))
        job.status = JobStatus.failed
        job.error = str(e)
        await db.commit()
        raise HTTPException(status_code=500, detail=str(e)) from e

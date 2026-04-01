import asyncio
import re
import time
from collections import deque
from datetime import datetime
from urllib.parse import urljoin, urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.extraction.engine import ExtractionEngine
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Crawl, Job, JobStatus, Page
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class CrawlRequest(BaseModel):
    url: str = Field(..., description="Seed URL")
    max_depth: int = Field(default=3, ge=1, le=10)
    max_pages: int = Field(default=100, ge=1, le=10000)
    fetch_mode: str = Field(default="http", pattern="^(http|browser)$")
    include_raw_html: bool = False
    same_domain_only: bool = True
    exclude_patterns: list[str] = Field(default_factory=list)
    include_patterns: list[str] = Field(default_factory=list)
    headers: dict[str, str] | None = None
    concurrency: int = Field(default=5, ge=1, le=20)
    respect_robots: bool = True


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


def normalize_url(url: str) -> str:
    parsed = urlparse(url)
    # Remove fragment, normalize trailing slash on path
    path = parsed.path.rstrip("/") or "/"
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def should_crawl(
    url: str,
    base_domain: str,
    exclude_patterns: list[str],
    include_patterns: list[str],
    same_domain_only: bool,
) -> bool:
    parsed = urlparse(url)
    if not parsed.scheme.startswith("http"):
        return False
    if same_domain_only and parsed.netloc != base_domain:
        return False
    for pattern in exclude_patterns:
        if re.search(pattern, url):
            return False
    return not (include_patterns and not any(re.search(p, url) for p in include_patterns))


@router.post("/crawl")
async def crawl_site(
    body: CrawlRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """BFS recursive crawl. Returns all pages found up to max_depth/max_pages."""
    start = time.monotonic()
    parsed_seed = urlparse(body.url)
    base_domain = parsed_seed.netloc

    job = Job(
        project_id=api_key.project_id,
        job_type="crawl",
        status=JobStatus.running,
        url=body.url,
        config=body.model_dump(),
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)

    crawl = Crawl(
        project_id=api_key.project_id,
        job_id=job.id,
        seed_urls=[body.url],
        max_depth=body.max_depth,
        max_pages=body.max_pages,
        status=JobStatus.running,
        config=body.model_dump(),
        started_at=datetime.utcnow(),
    )
    db.add(crawl)
    await db.flush()
    await db.commit()

    engine = ExtractionEngine()
    fetcher = request.app.state.http_fetcher
    pool = request.app.state.browser_pool

    visited: set[str] = set()
    queue: deque = deque([(normalize_url(body.url), 0)])
    pages_fetched = 0
    pages_failed = 0
    results = []

    semaphore = asyncio.Semaphore(body.concurrency)

    async def fetch_page(url: str, depth: int):
        nonlocal pages_fetched, pages_failed
        async with semaphore:
            log.debug("crawl_fetch", url=url, depth=depth)
            try:
                if body.fetch_mode == "browser" and pool:
                    result = await pool.fetch(url, headers=body.headers)
                    html = result.content
                    status_code = result.status_code
                    error = result.error
                else:
                    result = await fetcher.fetch(url, headers=body.headers)
                    html = result.content
                    status_code = result.status_code
                    error = result.error

                extracted = engine.full_extract(html, url=url)
                pages_fetched += 1
                if error:
                    pages_failed += 1

                return url, status_code, html, extracted, error, depth
            except Exception as e:
                pages_failed += 1
                return url, 0, "", None, str(e), depth

    # BFS with async concurrency
    while queue and pages_fetched < body.max_pages:
        batch = []
        while (
            queue and len(batch) < body.concurrency and pages_fetched + len(batch) < body.max_pages
        ):
            url, depth = queue.popleft()
            norm = normalize_url(url)
            if norm in visited:
                continue
            visited.add(norm)
            batch.append((url, depth))

        if not batch:
            break

        tasks = [fetch_page(url, depth) for url, depth in batch]
        batch_results = await asyncio.gather(*tasks, return_exceptions=False)

        async with db.begin():
            for url, status_code, html, extracted, error, depth in batch_results:
                if extracted:
                    page = Page(
                        job_id=job.id,
                        url=url,
                        status_code=status_code,
                        raw_html=html if body.include_raw_html else None,
                        markdown=extracted.markdown,
                        extracted_data=None,
                        metadata={"title": extracted.title},
                        error=error,
                        crawl_depth=depth,
                    )
                    db.add(page)
                    results.append(
                        {
                            "url": url,
                            "title": extracted.title,
                            "markdown": extracted.markdown,
                            "depth": depth,
                            "status_code": status_code,
                            "error": error,
                        }
                    )

                    # Queue discovered links
                    if depth < body.max_depth and extracted.links:
                        for link in extracted.links:
                            full_link = urljoin(url, link)
                            norm_link = normalize_url(full_link)
                            if norm_link not in visited and should_crawl(
                                full_link,
                                base_domain,
                                body.exclude_patterns,
                                body.include_patterns,
                                body.same_domain_only,
                            ):
                                queue.append((full_link, depth + 1))

    duration_ms = int((time.monotonic() - start) * 1000)

    from sqlalchemy import update as sa_update

    await db.execute(
        sa_update(Crawl)
        .where(Crawl.id == crawl.id)
        .values(
            status=JobStatus.completed,
            pages_fetched=pages_fetched,
            pages_failed=pages_failed,
            pages_discovered=len(visited),
            completed_at=datetime.utcnow(),
        )
    )
    await db.execute(
        sa_update(Job)
        .where(Job.id == job.id)
        .values(
            status=JobStatus.completed,
            completed_at=datetime.utcnow(),
            result={
                "pages_fetched": pages_fetched,
                "pages_failed": pages_failed,
                "duration_ms": duration_ms,
            },
        )
    )
    await db.commit()

    log.info("crawl_complete", url=body.url, pages=pages_fetched, duration_ms=duration_ms)
    return {
        "job_id": str(job.id),
        "crawl_id": str(crawl.id),
        "seed_url": body.url,
        "pages_fetched": pages_fetched,
        "pages_failed": pages_failed,
        "pages_discovered": len(visited),
        "duration_ms": duration_ms,
        "pages": results,
    }

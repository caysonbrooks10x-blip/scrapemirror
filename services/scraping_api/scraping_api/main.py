from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from scrapemirror_core.core.browser.pool import BrowserWorkerPool
from scrapemirror_core.core.config import get_settings
from scrapemirror_core.core.extraction.engine import ExtractionEngine
from scrapemirror_core.core.fetcher.http import HTTPFetcher
from scrapemirror_core.core.observability.logging import configure_logging
from scrapemirror_core.core.storage.database import get_async_engine
from scrapemirror_core.core.storage.models import Base

from .routers import extract, jobs, keys, projects, scrape, screenshot, webhooks

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)

    # Create tables
    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Start shared fetcher and browser pool
    app.state.http_fetcher = HTTPFetcher()
    await app.state.http_fetcher.start()

    app.state.browser_pool = BrowserWorkerPool()
    try:
        await app.state.browser_pool.start()
        log.info("browser_pool_started")
    except Exception as e:
        log.warning("browser_pool_unavailable", error=str(e))
        app.state.browser_pool = None

    app.state.extraction_engine = ExtractionEngine()
    log.info("scraping_api_started", port=8001)
    yield

    await app.state.http_fetcher.stop()
    if app.state.browser_pool:
        await app.state.browser_pool.stop()
    log.info("scraping_api_stopped")


app = FastAPI(
    title="ScrapeMirror Scraping API",
    description="Infrastructure-level scraping API — Layer C",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    log.error("unhandled_exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=500, content={"error": "internal_server_error", "detail": str(exc)}
    )


app.include_router(projects.router, prefix="/v1/projects", tags=["Projects"])
app.include_router(keys.router, prefix="/v1/projects", tags=["API Keys"])
app.include_router(scrape.router, prefix="/v1", tags=["Scrape"])
app.include_router(screenshot.router, prefix="/v1", tags=["Screenshot"])
app.include_router(extract.router, prefix="/v1", tags=["Extract"])
app.include_router(jobs.router, prefix="/v1/jobs", tags=["Jobs"])
app.include_router(webhooks.router, prefix="/v1/projects", tags=["Webhooks"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "scraping_api", "version": "0.1.0"}

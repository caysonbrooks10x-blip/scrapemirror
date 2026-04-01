from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from scrapemirror_core.core.browser.pool import BrowserWorkerPool
from scrapemirror_core.core.config import get_settings
from scrapemirror_core.core.extraction.engine import ExtractionEngine
from scrapemirror_core.core.fetcher.http import HTTPFetcher
from scrapemirror_core.core.observability.logging import configure_logging
from scrapemirror_core.core.storage.database import get_async_engine
from scrapemirror_core.core.storage.models import Base

from .routers import crawl, exports, scrape, sitemap

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)

    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app.state.http_fetcher = HTTPFetcher()
    await app.state.http_fetcher.start()

    app.state.browser_pool = BrowserWorkerPool()
    try:
        await app.state.browser_pool.start()
    except Exception as e:
        log.warning("browser_pool_unavailable", error=str(e))
        app.state.browser_pool = None

    app.state.extraction_engine = ExtractionEngine()
    log.info("crawler_api_started", port=8002)
    yield

    await app.state.http_fetcher.stop()
    if app.state.browser_pool:
        await app.state.browser_pool.stop()


app = FastAPI(
    title="ScrapeMirror Crawler API",
    description="Crawler layer — single page scrape, recursive crawl, sitemap — Layer A",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(scrape.router, prefix="/v1", tags=["Scrape"])
app.include_router(crawl.router, prefix="/v1", tags=["Crawl"])
app.include_router(sitemap.router, prefix="/v1", tags=["Sitemap"])
app.include_router(exports.router, prefix="/v1", tags=["Exports"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "crawler_api", "version": "0.1.0"}

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from scrapemirror_core.core.config import get_settings
from scrapemirror_core.core.fetcher.http import HTTPFetcher
from scrapemirror_core.core.observability.logging import configure_logging
from scrapemirror_core.core.scheduler.scheduler import start_scheduler, stop_scheduler
from scrapemirror_core.core.storage.database import get_async_engine
from scrapemirror_core.core.storage.models import Base

from .routers import alerts, monitors, runs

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

    await start_scheduler()
    log.info("monitor_api_started", port=8003)
    yield

    await app.state.http_fetcher.stop()
    await stop_scheduler()
    log.info("monitor_api_stopped")


app = FastAPI(
    title="ScrapeMirror Monitor API",
    description="No-code monitoring layer — Layer B backend",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(monitors.router, prefix="/v1/monitors", tags=["Monitors"])
app.include_router(runs.router, prefix="/v1/monitors", tags=["Monitor Runs"])
app.include_router(alerts.router, prefix="/v1/alerts", tags=["Alerts"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "monitor_api", "version": "0.1.0"}

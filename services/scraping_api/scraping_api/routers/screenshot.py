import os
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.config import get_settings
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Artifact, Job, JobStatus
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class ScreenshotRequest(BaseModel):
    url: str
    full_page: bool = True
    wait_for: str | None = None
    actions: list[dict] | None = None
    timeout_ms: int = Field(default=30000, ge=1000, le=120000)
    width: int = Field(default=1280, ge=320, le=3840)
    height: int = Field(default=800, ge=200, le=2160)


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.post("/screenshot")
async def take_screenshot(
    body: ScreenshotRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """Take a screenshot of a URL. Returns PNG file."""
    settings = get_settings()
    pool = request.app.state.browser_pool
    if not pool:
        raise HTTPException(status_code=503, detail="Browser pool unavailable")

    job = Job(
        project_id=api_key.project_id,
        job_type="screenshot",
        status=JobStatus.running,
        url=body.url,
        config=body.model_dump(),
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)

    shot_dir = settings.artifacts_dir / "screenshots"
    shot_dir.mkdir(parents=True, exist_ok=True)
    shot_path = str(shot_dir / f"{job.id}.png")

    try:
        result = await pool.fetch(
            body.url,
            screenshot=True,
            screenshot_path=shot_path,
            wait_for=body.wait_for,
            actions=body.actions,
            timeout_ms=body.timeout_ms,
        )
        if result.error:
            raise HTTPException(status_code=502, detail=result.error)

        artifact = Artifact(
            job_id=job.id,
            artifact_type="screenshot",
            file_path=shot_path,
            file_size=os.path.getsize(shot_path) if os.path.exists(shot_path) else None,
            mime_type="image/png",
        )
        db.add(artifact)
        job.status = JobStatus.completed
        job.completed_at = datetime.utcnow()
        await db.commit()

        return FileResponse(shot_path, media_type="image/png", filename=f"screenshot_{job.id}.png")
    except HTTPException:
        raise
    except Exception as e:
        log.error("screenshot_error", url=body.url, error=str(e))
        job.status = JobStatus.failed
        job.error = str(e)
        await db.commit()
        raise HTTPException(status_code=500, detail=str(e)) from e

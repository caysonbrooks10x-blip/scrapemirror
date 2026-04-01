import csv
import io
import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Job, Page
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.get("/jobs/{job_id}/export/json")
async def export_job_json(
    job_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Job).where(Job.id == job_id, Job.project_id == api_key.project_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    pages_result = await db.execute(select(Page).where(Page.job_id == job_id))
    pages = pages_result.scalars().all()

    data = {
        "job_id": str(job.id),
        "url": job.url,
        "job_type": job.job_type,
        "status": job.status.value,
        "created_at": job.created_at.isoformat(),
        "pages": [
            {
                "url": p.url,
                "status_code": p.status_code,
                "markdown": p.markdown,
                "title": p.metadata.get("title") if p.metadata else None,
            }
            for p in pages
        ],
    }
    return StreamingResponse(
        io.StringIO(json.dumps(data, indent=2)),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=job_{job_id}.json"},
    )


@router.get("/jobs/{job_id}/export/csv")
async def export_job_csv(
    job_id: str, db: AsyncSession = Depends(get_db), api_key=Depends(get_api_key)
):
    result = await db.execute(
        select(Job).where(Job.id == job_id, Job.project_id == api_key.project_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    pages_result = await db.execute(select(Page).where(Page.job_id == job_id))
    pages = pages_result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["url", "status_code", "title", "content_hash", "error", "fetched_at"])
    for p in pages:
        writer.writerow(
            [
                p.url,
                p.status_code,
                p.metadata.get("title", "") if p.metadata else "",
                p.metadata.get("content_hash", "") if p.metadata else "",
                p.error or "",
                p.fetched_at.isoformat(),
            ]
        )
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=job_{job_id}.csv"},
    )

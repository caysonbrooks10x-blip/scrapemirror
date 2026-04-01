from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import Job
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class JobResponse(BaseModel):
    id: str
    project_id: str
    job_type: str
    status: str
    url: str | None
    result: dict | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    result = await db.execute(
        select(Job).where(Job.id == job_id, Job.project_id == api_key.project_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobResponse(
        id=str(job.id),
        project_id=str(job.project_id),
        job_type=job.job_type,
        status=job.status.value,
        url=job.url,
        result=job.result,
        error=job.error,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/", response_model=list[JobResponse])
async def list_jobs(
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
    limit: int = 20,
    offset: int = 0,
    status: str | None = None,
):
    query = (
        select(Job)
        .where(Job.project_id == api_key.project_id)
        .order_by(Job.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if status:
        query = query.where(Job.status == status)
    result = await db.execute(query)
    jobs = result.scalars().all()
    return [
        JobResponse(
            id=str(j.id),
            project_id=str(j.project_id),
            job_type=j.job_type,
            status=j.status.value,
            url=j.url,
            result=j.result,
            error=j.error,
            created_at=j.created_at,
            completed_at=j.completed_at,
        )
        for j in jobs
    ]

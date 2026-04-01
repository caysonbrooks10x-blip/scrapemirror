from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import create_api_key, revoke_api_key
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from scrapemirror_core.core.storage.models import ApiKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class ApiKeyResponse(BaseModel):
    id: str
    name: str
    key_prefix: str
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None


class ApiKeyCreatedResponse(ApiKeyResponse):
    full_key: str  # Only shown on creation


@router.post("/{project_id}/keys", response_model=ApiKeyCreatedResponse, status_code=201)
async def create_key(project_id: str, body: ApiKeyCreate, db: AsyncSession = Depends(get_db)):
    full_key, api_key = await create_api_key(db, project_id, body.name)
    await db.commit()
    return ApiKeyCreatedResponse(
        id=str(api_key.id),
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        is_active=api_key.is_active,
        created_at=api_key.created_at,
        last_used_at=api_key.last_used_at,
        full_key=full_key,
    )


@router.get("/{project_id}/keys", response_model=list[ApiKeyResponse])
async def list_keys(project_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ApiKey).where(ApiKey.project_id == project_id).order_by(ApiKey.created_at.desc())
    )
    keys = result.scalars().all()
    return [
        ApiKeyResponse(
            id=str(k.id),
            name=k.name,
            key_prefix=k.key_prefix,
            is_active=k.is_active,
            created_at=k.created_at,
            last_used_at=k.last_used_at,
        )
        for k in keys
    ]


@router.delete("/{project_id}/keys/{key_id}", status_code=204)
async def revoke_key(project_id: str, key_id: str, db: AsyncSession = Depends(get_db)):
    ok = await revoke_api_key(db, key_id, project_id)
    if not ok:
        raise HTTPException(status_code=404, detail="API key not found")
    await db.commit()

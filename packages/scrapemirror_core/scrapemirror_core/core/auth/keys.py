import hashlib
import secrets
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..observability.logging import get_logger
from ..storage.models import ApiKey

log = get_logger(__name__)


def generate_api_key() -> tuple[str, str, str]:
    """Returns (full_key, key_prefix, key_hash). Full key shown once, never stored."""
    random_part = secrets.token_urlsafe(24)
    full_key = f"sm_live_{random_part}"
    key_prefix = full_key[:12]
    key_hash = hashlib.sha256(full_key.encode()).hexdigest()
    return full_key, key_prefix, key_hash


def hash_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode()).hexdigest()


async def verify_api_key(db: AsyncSession, raw_key: str) -> ApiKey | None:
    """Verify API key and return the ApiKey row if valid and active."""
    if not raw_key.startswith("sm_live_"):
        return None
    key_hash = hash_key(raw_key)
    result = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active == True)  # noqa: E712
    )
    api_key = result.scalar_one_or_none()
    if api_key:
        await db.execute(
            update(ApiKey).where(ApiKey.id == api_key.id).values(last_used_at=datetime.utcnow())
        )
        await db.commit()
        log.info(
            "api_key_verified",
            prefix=api_key.key_prefix,
            project_id=str(api_key.project_id),
        )
    return api_key


async def create_api_key(db: AsyncSession, project_id: str, name: str) -> tuple[str, ApiKey]:
    """Create a new API key. Returns (full_key, ApiKey). full_key shown once."""
    full_key, key_prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        project_id=project_id,
        name=name,
        key_prefix=key_prefix,
        key_hash=key_hash,
    )
    db.add(api_key)
    await db.flush()
    await db.refresh(api_key)
    log.info("api_key_created", key_prefix=key_prefix, project_id=project_id)
    return full_key, api_key


async def revoke_api_key(db: AsyncSession, key_id: str, project_id: str) -> bool:
    result = await db.execute(
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.project_id == project_id)
        .values(is_active=False)
    )
    return result.rowcount > 0

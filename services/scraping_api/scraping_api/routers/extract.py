from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.extraction.engine import ExtractionEngine
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()


class ExtractRequest(BaseModel):
    url: str | None = None
    html: str | None = None
    extraction_method: str = Field(default="auto", pattern="^(auto|css|xpath)$")
    css_selectors: dict[str, str] | None = None
    xpath_selectors: dict[str, str] | None = None
    fetch_mode: str = Field(default="http", pattern="^(http|browser)$")


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


@router.post("/extract")
async def extract_structured(
    body: ExtractRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """Extract structured data from a URL or raw HTML."""
    if not body.url and not body.html:
        raise HTTPException(status_code=422, detail="Provide either 'url' or 'html'")

    html = body.html
    if not html and body.url:
        if body.fetch_mode == "browser":
            pool = request.app.state.browser_pool
            if not pool:
                raise HTTPException(status_code=503, detail="Browser pool unavailable")
            result = await pool.fetch(body.url)
            html = result.content
        else:
            fetcher = request.app.state.http_fetcher
            result = await fetcher.fetch(body.url)
            html = result.content
            if not result.ok:
                raise HTTPException(status_code=502, detail=f"Fetch failed: {result.error}")

    engine = ExtractionEngine()
    config = body.model_dump()
    extracted = engine.full_extract(html, url=body.url or "", config=config)

    return {
        "url": body.url,
        "title": extracted.title,
        "markdown": extracted.markdown,
        "text": extracted.text,
        "structured": extracted.structured,
        "content_hash": extracted.content_hash,
        "links_count": len(extracted.links),
    }

import xml.etree.ElementTree as ET

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from scrapemirror_core.core.auth.keys import verify_api_key
from scrapemirror_core.core.observability.logging import get_logger
from scrapemirror_core.core.storage.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession

log = get_logger(__name__)
router = APIRouter()

SITEMAP_NS = {
    "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "smi": "http://www.sitemaps.org/schemas/sitemap-image/1.1",
}


async def get_api_key(
    request: Request, db: AsyncSession = Depends(get_db), x_api_key: str = Header(alias="X-API-Key")
):
    api_key = await verify_api_key(db, x_api_key)
    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")
    return api_key


class SitemapRequest(BaseModel):
    url: str
    max_urls: int = 1000
    crawl_after: bool = False


@router.post("/sitemap")
async def parse_sitemap(
    body: SitemapRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    api_key=Depends(get_api_key),
):
    """Fetch and parse a sitemap.xml (including sitemap index)."""
    fetcher = request.app.state.http_fetcher

    async def fetch_sitemap_urls(sitemap_url: str, depth: int = 0) -> list[str]:
        if depth > 3:
            return []
        result = await fetcher.fetch(sitemap_url)
        if not result.ok:
            log.warning("sitemap_fetch_failed", url=sitemap_url, status=result.status_code)
            return []
        try:
            root = ET.fromstring(result.content)
            tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag

            if tag == "sitemapindex":
                urls = []
                for sitemap_el in root.findall(
                    ".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"
                ):
                    child_urls = await fetch_sitemap_urls(sitemap_el.text.strip(), depth + 1)
                    urls.extend(child_urls)
                    if len(urls) >= body.max_urls:
                        break
                return urls[: body.max_urls]
            else:
                return [
                    loc.text.strip()
                    for loc in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
                    if loc.text
                ][: body.max_urls]
        except ET.ParseError as e:
            log.error("sitemap_parse_error", url=sitemap_url, error=str(e))
            return []

    # Try explicit URL, fallback to /sitemap.xml
    sitemap_url = body.url
    if not sitemap_url.endswith(".xml"):
        from urllib.parse import urlparse

        parsed = urlparse(body.url)
        sitemap_url = f"{parsed.scheme}://{parsed.netloc}/sitemap.xml"

    urls = await fetch_sitemap_urls(sitemap_url)
    return {"sitemap_url": sitemap_url, "urls_found": len(urls), "urls": urls}

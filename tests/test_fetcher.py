import pytest
import pytest_asyncio
from scrapemirror_core.core.fetcher.http import FetchResult, HTTPFetcher


@pytest_asyncio.fixture
async def fetcher():
    f = HTTPFetcher()
    await f.start()
    yield f
    await f.stop()


@pytest.mark.asyncio
async def test_fetch_result_ok():
    result = FetchResult(
        url="https://example.com",
        status_code=200,
        content="<html>test</html>",
        content_type="text/html",
        headers={},
        duration_ms=100,
    )
    assert result.ok is True


@pytest.mark.asyncio
async def test_fetch_result_error():
    result = FetchResult(
        url="https://example.com",
        status_code=200,
        content="",
        content_type="",
        headers={},
        duration_ms=100,
        error="timeout",
    )
    assert result.ok is False


@pytest.mark.asyncio
async def test_fetch_result_4xx():
    result = FetchResult(
        url="https://example.com",
        status_code=404,
        content="",
        content_type="",
        headers={},
        duration_ms=100,
    )
    assert result.ok is False

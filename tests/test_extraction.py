import pytest
from scrapemirror_core.core.extraction.engine import ExtractionEngine

SAMPLE_HTML = """
<!DOCTYPE html>
<html>
<head><title>Test Page</title></head>
<body>
<h1>Hello World</h1>
<p>This is a test paragraph with some content.</p>
<a href="/about">About</a>
<a href="https://example.com/contact">Contact</a>
<a href="#anchor">Anchor (skip)</a>
</body>
</html>
"""


@pytest.fixture
def engine():
    return ExtractionEngine()


def test_extract_title(engine):
    title = engine.extract_title(SAMPLE_HTML)
    assert title == "Test Page"


def test_extract_links(engine):
    links = engine.extract_links(SAMPLE_HTML, base_url="https://example.com")
    assert "https://example.com/contact" in links
    # Anchor links should be excluded
    assert not any("#anchor" in link for link in links)


def test_extract_css(engine):
    result = engine.extract_css(SAMPLE_HTML, {"heading": "h1", "para": "p"})
    assert result["heading"] == "Hello World"
    assert "test paragraph" in result["para"]


def test_content_hash_stable(engine):
    h1 = engine.compute_content_hash("hello world")
    h2 = engine.compute_content_hash("hello world")
    assert h1 == h2


def test_content_hash_different(engine):
    h1 = engine.compute_content_hash("hello world")
    h2 = engine.compute_content_hash("hello world changed")
    assert h1 != h2


def test_full_extract(engine):
    result = engine.full_extract(SAMPLE_HTML, url="https://example.com")
    assert result.title == "Test Page"
    assert result.content_hash
    assert len(result.content_hash) == 64  # SHA-256 hex


def test_full_extract_css_selectors(engine):
    result = engine.full_extract(
        SAMPLE_HTML, config={"extraction_method": "css", "css_selectors": {"h": "h1"}}
    )
    assert result.structured is not None
    assert result.structured["h"] == "Hello World"

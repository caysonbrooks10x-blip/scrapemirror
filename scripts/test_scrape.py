#!/usr/bin/env python3
"""
Phase 0 validation script — proves fetch → extract pipeline works before any service code.
Usage: python scripts/test_scrape.py --url https://example.com [--browser]
"""
import argparse
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


async def test_http_fetch(url: str) -> bool:
    from packages.scrapemirror_core.core.fetcher.http import HTTPFetcher
    from packages.scrapemirror_core.core.extraction.engine import ExtractionEngine

    print(f"\n[1/3] Testing HTTP fetch → {url}")
    fetcher = HTTPFetcher()
    await fetcher.start()
    try:
        result = await fetcher.fetch(url)
        if not result.ok:
            print(f"  ✗ Fetch failed: HTTP {result.status_code} — {result.error}")
            return False
        print(f"  ✓ HTTP fetch OK — {result.status_code}, {len(result.content)} bytes, {result.duration_ms}ms")

        print("\n[2/3] Testing extraction engine")
        engine = ExtractionEngine()
        extracted = engine.full_extract(result.content, url=url)
        print(f"  ✓ Markdown: {len(extracted.markdown or '')} chars")
        print(f"  ✓ Title: {extracted.title!r}")
        print(f"  ✓ Links found: {len(extracted.links)}")
        print(f"  ✓ Content hash: {extracted.content_hash[:16]}...")
        return True
    finally:
        await fetcher.stop()


async def test_browser_fetch(url: str) -> bool:
    from packages.scrapemirror_core.core.browser.pool import BrowserWorkerPool

    print(f"\n[3/3] Testing browser fetch → {url}")
    pool = BrowserWorkerPool()
    try:
        await pool.start()
        result = await pool.fetch(url)
        if result.error:
            print(f"  ✗ Browser fetch failed: {result.error}")
            return False
        print(f"  ✓ Browser fetch OK — {result.status_code}, {len(result.content)} bytes, {result.duration_ms}ms")
        return True
    except Exception as e:
        print(f"  ✗ Browser pool unavailable: {e}")
        print("  → Is Browserless running? docker compose up -d browserless")
        return False
    finally:
        await pool.stop()


async def main():
    parser = argparse.ArgumentParser(description="ScrapeMirror Phase 0 validation")
    parser.add_argument("--url", default="https://example.com", help="URL to test")
    parser.add_argument("--browser", action="store_true", help="Also test browser pool")
    args = parser.parse_args()

    print("=" * 60)
    print("ScrapeMirror Phase 0 — Pipeline Validation")
    print("=" * 60)

    http_ok = await test_http_fetch(args.url)
    browser_ok = True
    if args.browser:
        browser_ok = await test_browser_fetch(args.url)

    print("\n" + "=" * 60)
    print("Results:")
    print(f"  HTTP fetch + extraction: {'✓ PASS' if http_ok else '✗ FAIL'}")
    if args.browser:
        print(f"  Browser fetch:           {'✓ PASS' if browser_ok else '✗ FAIL'}")
    print("=" * 60)

    if not http_ok:
        print("\n✗ Phase 0 FAILED — fix HTTP pipeline before proceeding")
        sys.exit(1)
    print("\n✓ Phase 0 PASSED — safe to build service code")


if __name__ == "__main__":
    asyncio.run(main())

# ScrapeMirror — Free, Scalable, AI-Powered Web Scraping Framework

> **Replace ScraperAPI, BrightData, Apify, and 2Captcha with zero-cost infrastructure that runs on your own hardware.**

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9+-green.svg)](https://www.python.org/)
[![Chat on Discord](https://img.shields.io/badge/Discord-Join-7289da.svg)](https://discord.gg/scrapemirror)

## What is ScrapeMirror?

ScrapeMirror is a fully open-source web scraping framework that eliminates every paid scraping service:

| Paid Service | ScrapeMirror Equivalent | Your Cost |
|---|---|---|
| ScraperAPI / BrightData ($300+/mo) | Free rotating proxy scraper | $0 |
| 2Captcha / Anti-Captcha ($2-3/1k CAPTCHAs) | Local Tesseract + OpenCV solver | $0 |
| Apify Actors ($49-499/mo) | Template + workflow engine | $0 |
| Ollama (free, local) | AI extraction engine | $0 |
| External scheduler ($) | Built-in APScheduler | $0 |
| Paid browser farms | Stealth Playwright pool | $0 |

ScrapeMirror orchestrates all of these into a single coherent framework. The only requirements: Python 3.9+ and Ollama (optional, for AI extraction).

## Quick Start

```bash
pip install scrapemirror-core[all]

# Initialize a project
scrapemirror init my-project
cd my-project

# Scrape a URL
scrapemirror scrape https://news.ycombinator.com

# Check health
scrapemirror health

# Run a workflow
scrapemirror workflow workflows/my-workflow.yaml
```

Or use it as a Python library:

```python
import asyncio
from scrapemirror_core import ScrapeMirror

async def main():
    sm = ScrapeMirror()

    # Simple scrape
    result = await sm.scrape("https://example.com")
    print(f"Title: {result.title}")

    # AI-powered extraction with Ollama
    result = await sm.scrape(
        "https://news.ycombinator.com",
        extract_ai=True
    )
    print(f"Extracted: {result.metadata['ai_extraction']}")

    await sm.close()

asyncio.run(main())
```

## Architecture

```
scrapemirror_core/
├── core/
│   ├── proxy_scraper/      # Free proxy scraper + rotator
│   ├── proxy/pool.py       # Proxy pool with health tracking
│   ├── browser_pool.py    # Playwright stealth browser pool
│   ├── stealth/            # Fingerprint randomization
│   ├── captcha/            # Free local CAPTCHA solving
│   ├── extraction/         # Ollama AI extraction engine
│   ├── scheduler/          # APScheduler cron jobs
│   ├── webhooks/           # Webhook system for notifications
│   ├── templates/          # Shareable scraper templates
│   └── events/             # Workflow automation engine
├── incremental/           # Deduplication + change detection
├── cli/                    # Typer CLI
└── crawler/
    └── autoscaling/        # CPU-aware task scheduler
```

## Key Features

### Free Proxy Rotation
Collect thousands of free proxies from public lists, validate them, and rotate automatically. No paid proxy service needed.

```python
from scrapemirror_core import FreeProxyRotator

rotator = FreeProxyRotator()
await rotator.initialize()
proxy = rotator.get_next()
```

### Stealth Browsers
Pool of Playwright browsers with fingerprint randomization:
- Rotated User-Agent headers
- Randomized viewport sizes
- JavaScript injection to mask automation signals
- Session persistence for cookie-based sites

```python
from scrapemirror_core import BrowserPool, BrowserConfig

pool = BrowserPool(BrowserConfig(headless=True, stealth_js=True))
await pool.initialize()
browser = await pool.get_browser()
```

### Local CAPTCHA Solving
Solve image CAPTCHAs without paid services. Uses Tesseract OCR + OpenCV preprocessing.

```python
from scrapemirror_core import ImageCaptchaSolver

solver = ImageCaptchaSolver()
result = await solver.solve(captcha_image_bytes)
print(result.text)  # The solved CAPTCHA text
```

### AI Extraction with Ollama
Point at any website and extract structured data using a local LLM. No OpenAI, no API keys.

```python
from scrapemirror_core import OllamaExtractor

extractor = OllamaExtractor()
result = await extractor.extract_with_fallback(
    html_content,
    schema_type="product",  # product, article, job, profile, generic
)
print(result.data)  # Structured JSON
```

### Incremental Crawling
Only re-scrape content that has actually changed. Track versions, detect modifications, and skip unchanged URLs.

```python
from scrapemirror_core import IncrementalCrawler

crawler = IncrementalCrawler(crawl_interval_hours=24.0)
snapshot, change = await crawler.crawl_and_diff(url, extractor)
if change.change_type == "modified":
    print(f"Fields changed: {change.changed_fields}")
```

### Workflow Automation
Multi-step scraping pipelines with branching, loops, and external integrations:

```python
from scrapemirror_core import WorkflowEngine, WorkflowStep, StepType

steps = [
    WorkflowStep(id="1", type=StepType.SCRAPE, config={"url": "https://..."}),
    WorkflowStep(id="2", type=StepType.TRANSFORM, config={"path": "$.items[*]"}),
    WorkflowStep(id="3", type=StepType.NOTION, config={"database_id": "xxx", "token": "secret-xxx"}),
]

engine = WorkflowEngine()
result = await engine.execute(steps, initial_data={"urls": ["https://..."]})
```

### Built-in Templates
Pre-configured scrapers for popular sites:

```python
from scrapemirror_core import BUILT_IN_TEMPLATES

# Twitter, Reddit, Amazon, GitHub, LinkedIn, and more
template = BUILT_IN_TEMPLATES["twitter-profile"]
```

## CLI Reference

```bash
# Scrape a URL
scrapemirror scrape <URL> [--template TEMPLATE] [--output FILE]

# List templates
scrapemirror templates [--category SOCIAL] [--search github]

# Proxy status
scrapemirror proxy-status

# Run workflow
scrapemirror workflow <FILE.yaml>

# Health check
scrapemirror health

# Initialize project
scrapemirror init [DIRECTORY]
```

## Requirements

| Dependency | Purpose | Required |
|---|---|---|
| Python 3.9+ | Runtime | Yes |
| httpx | HTTP client | Yes |
| BeautifulSoup4 | HTML parsing | Yes |
| Pydantic | Data validation | Yes |
| APScheduler | Job scheduling | Yes |
| Playwright | Browser automation | No (browser extra) |
| Ollama | Local LLM | No (ai extra) |
| Tesseract | OCR | No (for CAPTCHA) |
| OpenCV | Image preprocessing | No (for CAPTCHA) |

## Installation

```bash
# Core only (no browser/AI)
pip install scrapemirror-core

# With browser + AI support
pip install scrapemirror-core[all]

# Development
pip install scrapemirror-core[dev]
```

## Environment Variables

```bash
# Optional: Override Ollama endpoint
OLLAMA_BASE_URL=http://localhost:11434

# Optional: Redis for distributed caching
REDIS_URL=redis://localhost:6379
```

## License

MIT License — use it for anything, commercial or personal. No attribution required (but appreciated).

## Contributing

Pull requests welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for setup instructions.

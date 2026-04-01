# ScrapeMirror — CLAUDE.md

## Project Overview

ScrapeMirror is a private self-hosted web scraping platform with a shared core engine and three product layers:
- **Layer C** — Scraping API (port 8001) — inspired by Zyte, ScrapingBee, Bright Data
- **Layer A** — Crawler API (port 8002) — inspired by Firecrawl, Crawlee, Scrapy
- **Layer B** — No-Code Monitor (backend port 8003, frontend port 3001) — inspired by Browse AI, Octoparse

---

## Quick Start

```bash
# 1. Start infrastructure (requires Docker Desktop)
docker compose up -d postgres redis browserless

# 2. Create and activate venv (requires Python 3.12 via uv)
python3.12 -m venv .venv && source .venv/bin/activate

# 3. Install dependencies
make install
# Or manually:
#   uv pip install -e packages/scrapemirror_core[dev]
#   uv pip install -e services/scraping_api
#   uv pip install -e services/crawler_api
#   uv pip install -e services/monitor_api

# 4. Run Phase 0 validation (ALWAYS before service code)
make phase0

# 5. Start a service
make serve-scraping   # port 8001
make serve-crawler    # port 8002
make serve-monitor    # port 8003

# 6. Start ARQ worker
make worker

# 7. Frontend
cd frontend && npm install && npm run dev  # port 3001
```

## Known Bugs Fixed (do not re-introduce)
- `from slugify import slugify` — NOT `from python_slugify import slugify`
- `Page.metadata` renamed to `Page.page_metadata` — `metadata` is reserved by SQLAlchemy
- `reppy` removed — was uncompilable on macOS and unused in code
- `@radix-ui/react-badge` removed — non-existent package

---

## Project Structure

```
scrapemirror/
├── docker-compose.yml
├── packages/
│   └── scrapemirror_core/        # Shared Python package (NOT a network service)
│       ├── core/
│       │   ├── queue/            # ARQ job queue
│       │   ├── fetcher/          # HTTPFetcher + token bucket rate limiting
│       │   ├── browser/          # BrowserWorkerPool → Browserless CDP
│       │   ├── extraction/       # Parsel + Trafilatura + optional LLM
│       │   ├── session/          # Cookie jar + session persistence
│       │   ├── scheduler/        # APScheduler AsyncIOScheduler
│       │   ├── storage/          # SQLAlchemy 2.0 async models
│       │   ├── auth/             # API key hashing + rate limiting
│       │   ├── events/           # Webhook emission + HMAC signing
│       │   └── observability/    # structlog + metrics
│       └── pyproject.toml
├── services/
│   ├── scraping_api/             # Layer C — port 8001
│   ├── crawler_api/              # Layer A — port 8002
│   └── monitor_api/              # Layer B — port 8003
├── frontend/                     # Next.js 14 App Router — port 3001
├── scripts/
│   └── test_scrape.py            # Phase 0 validation script
├── migrations/                   # Alembic
├── tests/
└── docs/
```

---

## Dev Commands

```bash
# Linting / formatting
ruff check . && ruff format .

# Type checking
mypy packages/scrapemirror_core

# Tests
pytest tests/ -v
pytest tests/ -k "test_fetcher" -v    # targeted

# Migrations
alembic revision --autogenerate -m "description"
alembic upgrade head

# Docker
docker compose up -d                   # start all
docker compose down                    # stop all
docker compose logs -f browserless     # tail logs

# ARQ worker
arq packages.scrapemirror_core.core.queue.worker.WorkerSettings

# Frontend
cd frontend && npm run dev
cd frontend && npm run build && npm run start
```

---

## Code Style — Python

- Python 3.12+, async/await throughout
- FastAPI 0.110+, Pydantic v2 only (`model_validator`, `field_validator` — never v1 style)
- SQLAlchemy 2.0 async (`async_sessionmaker`, `AsyncSession`) — never `Session.query()`
- Use `asyncpg` for the async engine, `psycopg2` for APScheduler job store only
- Ruff for linting and formatting — line length 100
- `structlog` for all logging — never `print()` or `logging.basicConfig()`
- Always use `httpx.AsyncClient` with context manager, never `requests`
- Browser automation: always `playwright.connect(ws_url)` to Browserless — never `playwright.launch()`

---

## Code Style — TypeScript / Next.js

- TypeScript strict mode — no `any`, no `ts-ignore`
- Next.js 14 App Router — Server Components by default, `"use client"` only when needed
- Shadcn/ui + Tailwind CSS — use existing components, don't reinvent
- TanStack Query v5 for all server state
- react-hook-form + Zod for all forms
- No `useEffect` for data fetching — use TanStack Query
- `diff2html` for change detection diffs in the UI

---

## Key Rules

1. **Phase 0 first.** Never start service code before `scripts/test_scrape.py` passes.
2. **Core is a package, not a service.** `scrapemirror_core` is imported, never called over HTTP internally.
3. **Browser via Browserless only.** Never call `playwright.launch()` in service code.
4. **API keys: show once, store hash.** Format: `sm_live_<24-char-random>`. SHA-256 hash stored. Full key shown once at creation, never again.
5. **LLM extraction is opt-in.** Never default to LLM. Only trigger when `extraction_method: "llm"` is explicit.
6. **APScheduler uses psycopg2.** The SQLAlchemyJobStore requires a sync engine. Keep two engine instances — async (asyncpg) for all app code, sync (psycopg2) for APScheduler only.
7. **ARQ queues: high / normal / low.** Route by job type — browser jobs are normal, scheduled monitor runs are low.
8. **Rate limiting per domain in Redis.** Token bucket via Lua script — atomic, never per-process.
9. **Webhook HMAC.** All webhook payloads signed with `X-ScrapeMirror-Signature: sha256=<hmac>`.
10. **Change detection has three modes.** `exact`, `content_hash`, `numeric_threshold` — never invent a fourth without design review.

---

## Slash Commands

```
/phase0     Run Phase 0 validation script
/migrate    Run Alembic migrations
/lint       Run ruff check + format
/test       Run full test suite
/worker     Start ARQ worker
```

---

## Build Order

1. Phase 1 — Shared core engine + Layer C (Scraping API)
2. Phase 2 — Layer A (Crawler API)
3. Phase 3 — Layer B backend (Monitor API)
4. Phase 4 — Layer B frontend (Next.js dashboard)
5. Phase 5 — Polish, LLM extraction opt-in, hardening

---

## Infrastructure (docker-compose)

| Service | Image | Port |
|---------|-------|------|
| postgres | postgres:16-alpine | 5432 |
| redis | redis:7-alpine | 6379 |
| browserless | browserless/chrome:latest | 3000 |
| scraping_api | (local build) | 8001 |
| crawler_api | (local build) | 8002 |
| monitor_api | (local build) | 8003 |
| frontend | (local build) | 3001 |

Browserless CDP WebSocket: `ws://localhost:3000`

---

## What NOT to Build Initially

- Visual browser recorder (Layer B UX — Phase 4+ only)
- Actor/template marketplace
- Multi-tenancy / team accounts
- Residential proxy pool (infrastructure moat — use free proxies or skip)
- Enterprise anti-bot bypass (Cloudflare Enterprise, Akamai, Datadome — genuine moat)
- Global CDN / edge caching

.PHONY: up down logs install migrate worker lint test phase0 clean

## ── Infrastructure ──────────────────────────────────────────────────────
up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

logs-browserless:
	docker compose logs -f browserless

## ── Python setup ─────────────────────────────────────────────────────────
install:
	pip install -e "packages/scrapemirror_core[dev]"
	pip install -e services/scraping_api
	pip install -e services/crawler_api
	pip install -e services/monitor_api

## ── Database ─────────────────────────────────────────────────────────────
migrate:
	alembic upgrade head

migrate-create:
	@read -p "Migration name: " name; alembic revision --autogenerate -m "$$name"

## ── Workers ──────────────────────────────────────────────────────────────
worker:
	arq scrapemirror_core.core.queue.worker.WorkerSettings

## ── Services (local dev) ─────────────────────────────────────────────────
serve-scraping:
	uvicorn scraping_api.main:app --reload --port 8001

serve-crawler:
	uvicorn crawler_api.main:app --reload --port 8002

serve-monitor:
	uvicorn monitor_api.main:app --reload --port 8003

serve-frontend:
	cd frontend && npm run dev

## ── Code quality ─────────────────────────────────────────────────────────
lint:
	ruff check packages/ services/ scripts/ tests/
	ruff format --check packages/ services/ scripts/ tests/

format:
	ruff format packages/ services/ scripts/ tests/
	ruff check --fix packages/ services/ scripts/ tests/

typecheck:
	mypy packages/scrapemirror_core/core

## ── Tests ────────────────────────────────────────────────────────────────
test:
	pytest tests/ -v

test-watch:
	pytest tests/ -v --tb=short -f

## ── Phase 0 validation ───────────────────────────────────────────────────
phase0:
	python scripts/test_scrape.py --url https://example.com

phase0-browser:
	python scripts/test_scrape.py --url https://example.com --browser

## ── Clean ────────────────────────────────────────────────────────────────
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true

clean-artifacts:
	rm -rf artifacts/

## ── Frontend ─────────────────────────────────────────────────────────────
frontend-install:
	cd frontend && npm install

frontend-build:
	cd frontend && npm run build

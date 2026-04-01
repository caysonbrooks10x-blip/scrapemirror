import os

# Set test environment variables before any imports
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://scrapemirror:scrapemirror@localhost:5432/scrapemirror_test",
)
os.environ.setdefault(
    "DATABASE_SYNC_URL",
    "postgresql+psycopg2://scrapemirror:scrapemirror@localhost:5432/scrapemirror_test",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("BROWSERLESS_URL", "ws://localhost:3000")
os.environ.setdefault("SECRET_KEY", "test-secret-key-32-chars-minimum-x")
os.environ.setdefault("LOG_LEVEL", "WARNING")

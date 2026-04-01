from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = Field(
        default="postgresql+asyncpg://scrapemirror:scrapemirror@localhost:5432/scrapemirror"
    )
    database_sync_url: str = Field(
        default="postgresql+psycopg2://scrapemirror:scrapemirror@localhost:5432/scrapemirror"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    browserless_url: str = Field(default="ws://localhost:3000")
    secret_key: str = Field(default="changeme-in-production-32-chars-min")
    log_level: str = Field(default="INFO")
    artifacts_dir: Path = Field(default=Path("./artifacts"))
    ollama_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama3.2")

    # Rate limiting defaults
    default_rate_limit_rps: float = Field(default=1.0)
    default_crawl_delay_ms: int = Field(default=1000)

    # Worker settings
    max_browser_contexts: int = Field(default=10)
    max_http_connections: int = Field(default=50)

    # ARQ
    arq_max_jobs: int = Field(default=20)
    job_timeout_seconds: int = Field(default=300)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

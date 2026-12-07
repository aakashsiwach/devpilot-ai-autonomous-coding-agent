from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "DevPilot AI"
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173"
    database_url: str = "postgresql+psycopg://devpilot:devpilot@localhost:5432/devpilot"
    redis_url: str = "redis://localhost:6379/0"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    github_token: str | None = None
    index_max_files: int = 500
    index_max_file_bytes: int = 250_000
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    sandbox_enabled: bool = False
    sandbox_image: str = "devpilot-python-sandbox:latest"
    sandbox_timeout_seconds: int = Field(default=90, ge=5, le=300)
    sandbox_memory_limit: str = "512m"
    sandbox_cpus: float = Field(default=1.0, gt=0, le=4)
    sandbox_pids_limit: int = Field(default=64, ge=16, le=256)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

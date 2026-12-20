from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "DevPilot AI"
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173"
    database_url: str = "postgresql+psycopg://devpilot:devpilot@localhost:5432/devpilot"
    redis_url: str = "redis://localhost:6379/0"
    persistence_enabled: bool = False
    auto_migrate: bool = False
    langgraph_checkpointing_enabled: bool = False

    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str = "gpt-4.1-mini"
    reviewer_enabled: bool = False
    reviewer_model: str = "gpt-4.1"
    reviewer_api_key: str | None = None
    reviewer_base_url: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    github_token: str | None = None
    github_app_id: str | None = None
    github_app_installation_id: str | None = None
    github_app_private_key: str | None = None
    github_app_private_key_path: str | None = None
    github_webhook_secret: str | None = None
    github_oauth_client_id: str | None = None
    github_oauth_client_secret: str | None = None
    github_oauth_callback_url: str = "http://localhost:8000/api/v1/auth/github/callback"
    frontend_url: str = "http://localhost:5173"
    index_max_files: int = 500
    index_max_file_bytes: int = 250_000

    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    input_cost_usd_per_million: float = Field(default=0.0, ge=0)
    output_cost_usd_per_million: float = Field(default=0.0, ge=0)

    auth_required: bool = False
    auth_jwt_secret: str | None = None
    auth_jwt_issuer: str = "devpilot"
    auth_jwt_audience: str = "devpilot-api"
    auth_cookie_secure: bool = False
    rate_limit_enabled: bool = False
    rate_limit_requests_per_minute: int = Field(default=120, ge=1, le=10000)
    admin_principal_ids: str = ""

    sandbox_enabled: bool = False
    sandbox_backend: str = "local_docker"
    sandbox_remote_url: str | None = None
    sandbox_remote_token: str | None = None
    sandbox_image: str = "devpilot-python-sandbox:latest"
    sandbox_timeout_seconds: int = Field(default=90, ge=5, le=300)
    sandbox_memory_limit: str = "512m"
    sandbox_cpus: float = Field(default=1.0, gt=0, le=4)
    sandbox_pids_limit: int = Field(default=64, ge=16, le=256)

    auto_repair_enabled: bool = False
    max_repair_attempts: int = Field(default=2, ge=0, le=3)

    task_queue_enabled: bool = False
    worker_job_lease_seconds: int = Field(default=1200, ge=960, le=7200)
    worker_job_max_attempts: int = Field(default=3, ge=1, le=10)
    worker_dispatch_interval_seconds: int = Field(default=10, ge=2, le=300)
    worker_dispatch_retry_seconds: int = Field(default=30, ge=5, le=600)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def validate_security_configuration(self):
        if self.reviewer_enabled:
            if not self.reviewer_api_key:
                raise ValueError("REVIEWER_API_KEY is required when REVIEWER_ENABLED=true")
            if not self.reviewer_base_url or not self.reviewer_base_url.startswith("https://"):
                raise ValueError("REVIEWER_BASE_URL must be an HTTPS OpenAI-compatible endpoint")
            primary_url = (self.openai_base_url or "https://api.openai.com/v1").rstrip("/")
            reviewer_url = self.reviewer_base_url.rstrip("/")
            if primary_url == reviewer_url:
                raise ValueError("Independent reviewer must use a different endpoint from the generator")
            if self.openai_api_key and self.reviewer_api_key == self.openai_api_key:
                raise ValueError("Independent reviewer must use a separate API credential")
            if not self.reviewer_model.strip():
                raise ValueError("REVIEWER_MODEL cannot be empty")
        if self.auth_required and not self.persistence_enabled:
            raise ValueError("AUTH_REQUIRED requires PERSISTENCE_ENABLED=true for tenant isolation")
        if self.auth_required and (not self.auth_jwt_secret or len(self.auth_jwt_secret) < 32):
            raise ValueError("AUTH_JWT_SECRET must contain at least 32 characters when auth is enabled")
        if self.sandbox_backend not in {"local_docker", "remote"}:
            raise ValueError("SANDBOX_BACKEND must be local_docker or remote")
        if self.sandbox_backend == "remote" and self.sandbox_enabled:
            if not self.sandbox_remote_url or not self.sandbox_remote_token:
                raise ValueError("Remote sandbox requires SANDBOX_REMOTE_URL and SANDBOX_REMOTE_TOKEN")
        if self.langgraph_checkpointing_enabled and not self.persistence_enabled:
            raise ValueError("LangGraph checkpointing requires PERSISTENCE_ENABLED=true")
        if self.task_queue_enabled and not self.persistence_enabled:
            raise ValueError("TASK_QUEUE_ENABLED requires PERSISTENCE_ENABLED=true")
        if self.sandbox_backend == "remote" and self.sandbox_enabled and not self.persistence_enabled:
            raise ValueError("Remote sandbox execution requires persistence for test logs and artifacts")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

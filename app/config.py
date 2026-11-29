"""Central application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./copilot.db"
    checkpoint_db_path: str = "./checkpoints.sqlite"

    # "offline" uses a deterministic local model so the system runs and is
    # testable without API keys. "openai", "azure" and "gemini" use LangChain.
    llm_provider: str = "offline"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    openai_api_key: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    gemini_api_key: str | None = None

    jwt_secret: str = Field(default="dev-only-change-me-0123456789abcdef")
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60

    policy_dir: str = "data/policies"
    retrieval_top_k: int = 4

    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()

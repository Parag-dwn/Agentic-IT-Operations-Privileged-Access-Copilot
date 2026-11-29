"""Central application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEV_JWT_SECRET = "dev-only-change-me-0123456789abcdef"  # nosec B105 - placeholder, rejected outside development/test
LOCAL_ENVS = {"development", "test"}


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

    jwt_secret: str = Field(default=DEV_JWT_SECRET)
    jwt_issuer: str = "agentic-it-ops-copilot"
    jwt_audience: str = "agentic-it-ops-api"
    # The /auth/dev-token shortcut mints a token for ANY user, approvers included.
    # It is off unless explicitly enabled, and can never be enabled in production.
    enable_dev_auth: bool = False
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60

    policy_dir: str = "data/policies"
    retrieval_top_k: int = 4

    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    log_level: str = "INFO"

    @model_validator(mode="after")
    def _secure_defaults(self) -> "Settings":
        local = self.app_env in LOCAL_ENVS
        if not local and (self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32):
            raise ValueError(
                "JWT_SECRET must be set to a random value of at least 32 characters "
                f"when APP_ENV={self.app_env!r}"
            )
        if self.enable_dev_auth and not local:
            raise ValueError("ENABLE_DEV_AUTH is only allowed when APP_ENV is development or test")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

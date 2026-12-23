from decimal import Decimal
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Autonomous Customer Support Agent"
    app_env: str = "development"
    log_level: str = "INFO"
    secret_key: str = "dev-insecure-secret-change-me-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_exp_minutes: int = 480
    allow_dev_auth_headers: bool = True
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"

    # Database
    database_url: str = "sqlite:///./support_agent.db"

    # LLM Provider
    llm_provider: str = "fake"
    llm_model: str = "fake-deterministic-v1"
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 3
    llm_retry_base_delay_seconds: float = 0.5
    llm_call_delay_seconds: float = 0.0
    agent_max_steps: int = 10
    agent_max_execution_seconds: float = 120.0

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Groq
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Ollama
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"

    # Business Policy
    auto_refund_max_amount: Decimal = Decimal("100.00")
    refund_window_days: int = 30

    @field_validator("llm_provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def resolved_model_name(self) -> str:
        if self.llm_provider == "gemini":
            return self.gemini_model
        if self.llm_provider == "groq":
            return self.groq_model
        if self.llm_provider == "ollama":
            return self.ollama_model
        return self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()

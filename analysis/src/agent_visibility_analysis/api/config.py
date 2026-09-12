from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    """Process configuration loaded exclusively from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="",
        case_sensitive=False,
        extra="ignore",
    )

    analysis_database_url: SecretStr | None = Field(
        default=None,
        validation_alias="ANALYSIS_DATABASE_URL",
    )
    host: str = Field(
        default="127.0.0.1",
        validation_alias="ALLEAD_ENGINE_API_HOST",
    )
    port: int = Field(
        default=8090,
        ge=1,
        le=65535,
        validation_alias="ALLEAD_ENGINE_API_PORT",
    )
    database_pool_min_size: int = Field(
        default=1,
        ge=0,
        le=100,
        validation_alias="ANALYSIS_DATABASE_POOL_MIN_SIZE",
    )
    database_pool_max_size: int = Field(
        default=10,
        ge=1,
        le=100,
        validation_alias="ANALYSIS_DATABASE_POOL_MAX_SIZE",
    )
    database_pool_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=60,
        validation_alias="ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS",
    )
    analysis_internal_token: SecretStr | None = Field(
        default=None,
        validation_alias="ANALYSIS_INTERNAL_TOKEN",
    )
    analysis_judge_provider: Literal["gemini", "ollama"] = Field(
        default="gemini",
        validation_alias="ANALYSIS_JUDGE_PROVIDER",
    )
    analysis_judge_model: str | None = Field(
        default=None,
        validation_alias="ANALYSIS_JUDGE_MODEL",
    )
    analysis_judge_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        le=600,
        validation_alias="ANALYSIS_JUDGE_TIMEOUT_SECONDS",
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="GEMINI_API_KEY",
    )
    analysis_gemini_endpoint: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/models",
        validation_alias="ANALYSIS_GEMINI_ENDPOINT",
    )
    analysis_ollama_endpoint: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="ANALYSIS_OLLAMA_ENDPOINT",
    )
    analysis_worker_id: str | None = Field(
        default=None,
        validation_alias="ANALYSIS_WORKER_ID",
    )
    analysis_worker_lease_seconds: int = Field(
        default=300,
        ge=2,
        le=3600,
        validation_alias="ANALYSIS_WORKER_LEASE_SECONDS",
    )
    analysis_worker_heartbeat_seconds: float = Field(
        default=60.0,
        gt=0,
        validation_alias="ANALYSIS_WORKER_HEARTBEAT_SECONDS",
    )
    analysis_worker_poll_seconds: float = Field(
        default=1.0,
        gt=0,
        le=60,
        validation_alias="ANALYSIS_WORKER_POLL_SECONDS",
    )

    def database_url_value(self) -> str | None:
        if self.analysis_database_url is None:
            return None
        value = self.analysis_database_url.get_secret_value()
        return value if value.strip() else None

    def internal_token_value(self) -> str | None:
        if self.analysis_internal_token is None:
            return None
        value = self.analysis_internal_token.get_secret_value()
        return value if value else None

    def gemini_api_key_value(self) -> str | None:
        if self.gemini_api_key is None:
            return None
        value = self.gemini_api_key.get_secret_value()
        return value if value else None

from __future__ import annotations

from pydantic import Field, SecretStr, field_validator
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
    cors_origins: str = Field(
        default="http://localhost:3000",
        validation_alias="ALLEAD_ENGINE_CORS_ORIGINS",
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

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",")]
        if not all(origins) or "*" in origins:
            raise ValueError("CORS origins must be an explicit non-empty allowlist")
        return ",".join(origins)

    @property
    def allowed_origins(self) -> list[str]:
        return self.cors_origins.split(",")

    def database_url_value(self) -> str | None:
        if self.analysis_database_url is None:
            return None
        return self.analysis_database_url.get_secret_value()

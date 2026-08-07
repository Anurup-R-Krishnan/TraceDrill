from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="TRACEDRILL_",
        extra="ignore",
        case_sensitive=False,
    )

    environment: str = "development"
    database_url: str = "sqlite:///./tracedrill.db"
    otel_exporter: str = "otlp"
    otlp_endpoint: str = "http://localhost:4318"
    signoz_url: str = "http://localhost:8080"
    mcp_url: str = "http://localhost:8000/mcp"
    signoz_api_key: str = ""
    mcp_timeout_seconds: float = 20.0
    mcp_evidence_poll_attempts: int = 5
    mcp_evidence_poll_delay_seconds: float = 1.5
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:4173"]
    )
    log_level: str = "INFO"
    demo_reset_enabled: bool = True
    service_version: str = "0.6.0"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

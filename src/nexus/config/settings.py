from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NEXUS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    profile: Literal["edge", "standard", "production"] = "standard"
    environment: Literal["dev", "staging", "prod"] = "dev"
    log_level: str = "INFO"

    host: str = "127.0.0.1"
    port: int = 8000

    data_dir: Path = Field(default_factory=lambda: Path.home() / ".nexus")
    database_url: str | None = None

    # Request limits
    max_request_size_mb: int = 50
    request_timeout_s: int = 60

    # Security
    secret_pepper: str = "dev-pepper-change-in-production"
    bootstrap_admin_key: str | None = None

    # Rate limiting (per-key, per-minute)
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 30

    # CORS
    cors_enabled: bool = True
    cors_origins: str = "*"  # comma-separated; "*" allows all (dev)

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.data_dir / 'nexus.db'}"

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("logs", "models"):
            (self.data_dir / sub).mkdir(exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()

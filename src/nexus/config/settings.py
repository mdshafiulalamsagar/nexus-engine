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

    max_request_size_mb: int = 50
    request_timeout_s: int = 60

    # Security
    secret_pepper: str = "dev-pepper-change-in-production"
    bootstrap_admin_key: str | None = None

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.data_dir / 'nexus.db'}"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("logs", "models"):
            (self.data_dir / sub).mkdir(exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()

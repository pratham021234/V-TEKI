"""Centralized configuration for RegIntel (Product 02)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH: Path = PROJECT_ROOT / "data" / "regintel.db"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or optional `.env`."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="RegIntel")
    app_env: Literal["development", "testing", "production"] = Field(default="development")
    database_url: str = Field(
        default=f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
        description="SQLAlchemy database URL. Relative SQLite paths resolve inside the product directory.",
    )
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
    default_demo_role: str = Field(default="analyst")
    enable_external_llm: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    @field_validator("database_url")
    @classmethod
    def resolve_relative_sqlite_path(cls, value: str) -> str:
        """Ensure relative SQLite file paths always resolve inside the RegIntel directory."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL cannot be empty.")

        prefix = "sqlite:///"
        if cleaned.startswith(prefix) and cleaned != "sqlite:///:memory:":
            raw_path = cleaned[len(prefix) :]
            if raw_path != ":memory:":
                db_path = Path(raw_path)
                if not db_path.is_absolute():
                    resolved = (PROJECT_ROOT / db_path).resolve()
                    return f"{prefix}{resolved.as_posix()}"
        return cleaned

    @field_validator("default_demo_role")
    @classmethod
    def normalize_default_role(cls, value: str) -> str:
        """Normalize and validate default demo role value."""
        from app.core.constants import Role

        normalized = value.strip().lower()
        valid_roles = {role.value for role in Role}
        if normalized not in valid_roles:
            raise ValueError(
                f"Invalid DEFAULT_DEMO_ROLE '{value}'. Must be one of: {sorted(valid_roles)}."
            )
        return normalized

    @property
    def raw_documents_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "raw" / "documents"

    @property
    def processed_data_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "processed"

    @property
    def manifest_path(self) -> Path:
        return self.raw_documents_dir / "manifest.json"

    @property
    def sqlite_file_path(self) -> Path | None:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and ":memory:" not in self.database_url:
            return Path(self.database_url[len(prefix) :])
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

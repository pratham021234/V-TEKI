"""Centralized environment-based configuration for DataSentinel."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator

BASE_DIR: Path = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR: Path = BASE_DIR / "data"
DEFAULT_DB_PATH: Path = DEFAULT_DATA_DIR / "datasentinel.db"
DEFAULT_SOURCES_REGISTRY_PATH: Path = DEFAULT_DATA_DIR / "sources.json"
DEFAULT_POLICIES_PATH: Path = DEFAULT_DATA_DIR / "policies.yaml"
ENV_FILE_PATH: Path = BASE_DIR / ".env"

_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def _load_dotenv_file(env_path: Path) -> None:
    """Load simple KEY=VALUE entries from .env without overriding existing env vars."""
    if not env_path.is_file():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _resolve_project_path(raw_value: str | None, default: Path) -> Path:
    """Resolve a relative configuration path against the project root."""
    if not raw_value or not raw_value.strip():
        return default.resolve()
    candidate = Path(raw_value.strip())
    if candidate.is_absolute():
        return candidate.resolve()
    return (BASE_DIR / candidate).resolve()


def _parse_extensions(raw_value: str | None) -> tuple[str, ...]:
    if not raw_value or not raw_value.strip():
        return (".csv",)
    extensions: list[str] = []
    for item in raw_value.split(","):
        cleaned = item.strip().lower()
        if not cleaned:
            continue
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        if cleaned not in extensions:
            extensions.append(cleaned)
    return tuple(extensions) or (".csv",)


class Settings(BaseModel):
    """Immutable runtime settings derived from environment variables and .env."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    app_name: str = "DataSentinel"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    api_prefix: str = "/api"
    log_level: str = "INFO"
    data_dir: Path = DEFAULT_DATA_DIR.resolve()
    allowed_data_extensions: tuple[str, ...] = (".csv",)
    sources_registry_path: Path = DEFAULT_SOURCES_REGISTRY_PATH.resolve()
    policies_path: Path = DEFAULT_POLICIES_PATH.resolve()

    @field_validator("api_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized.startswith("/"):
            raise ValueError("API_PREFIX must start with '/'.")
        if normalized != "/":
            normalized = normalized.rstrip("/")
        return normalized

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _VALID_LOG_LEVELS:
            allowed = ", ".join(sorted(_VALID_LOG_LEVELS))
            raise ValueError(f"LOG_LEVEL must be one of: {allowed}.")
        return normalized

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("DATABASE_URL cannot be empty.")
        return normalized

    @field_validator("allowed_data_extensions")
    @classmethod
    def _validate_extensions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("ALLOWED_DATA_EXTENSIONS cannot be empty.")
        normalized = []
        for ext in value:
            cleaned = ext.strip().lower()
            if not cleaned.startswith(".") or len(cleaned) < 2:
                raise ValueError(f"Invalid file extension configured: {ext!r}")
            normalized.append(cleaned)
        return tuple(normalized)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from environment variables."""
    _load_dotenv_file(ENV_FILE_PATH)
    return Settings(
        app_name=os.getenv("APP_NAME", "DataSentinel"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "development"),
        database_url=os.getenv(
            "DATABASE_URL",
            f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
        ),
        api_prefix=os.getenv("API_PREFIX", "/api"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        data_dir=_resolve_project_path(os.getenv("DATA_DIR"), DEFAULT_DATA_DIR),
        allowed_data_extensions=_parse_extensions(os.getenv("ALLOWED_DATA_EXTENSIONS")),
        sources_registry_path=_resolve_project_path(
            os.getenv("SOURCES_REGISTRY_PATH"), DEFAULT_SOURCES_REGISTRY_PATH
        ),
        policies_path=_resolve_project_path(
            os.getenv("POLICIES_PATH"), DEFAULT_POLICIES_PATH
        ),
    )


settings: Settings = get_settings()

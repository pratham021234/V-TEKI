"""Centralized application configuration and synthetic policy loader."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

BASE_DIR: Path = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH: Path = BASE_DIR / "data" / "workflowguard.db"
DEFAULT_POLICY_PATH: Path = BASE_DIR / "data" / "approval_policy.yaml"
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


class Settings(BaseModel):
    """Typed runtime settings loaded from environment variables."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    app_name: str = "WorkFlowGuard"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    api_prefix: str = "/api"
    log_level: str = "INFO"
    approval_policy_path: Path = DEFAULT_POLICY_PATH
    dev_identity_header: str = "X-Employee-Id"
    execution_max_attempts: int = 3
    execution_stale_timeout_seconds: int = 300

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

    @field_validator("execution_max_attempts")
    @classmethod
    def _validate_max_attempts(cls, value: int) -> int:
        if value < 1:
            raise ValueError("EXECUTION_MAX_ATTEMPTS must be at least 1.")
        return value

    @field_validator("execution_stale_timeout_seconds")
    @classmethod
    def _validate_stale_timeout(cls, value: int) -> int:
        if value < 1:
            raise ValueError("EXECUTION_STALE_TIMEOUT_SECONDS must be at least 1.")
        return value


def _resolve_policy_path(raw_value: str | None) -> Path:
    if not raw_value:
        return DEFAULT_POLICY_PATH
    candidate = Path(raw_value.strip())
    if candidate.is_absolute():
        return candidate
    return (BASE_DIR / candidate).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings derived from environment and .env."""
    _load_dotenv_file(ENV_FILE_PATH)
    return Settings(
        app_name=os.getenv("APP_NAME", "WorkFlowGuard"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "development"),
        database_url=os.getenv(
            "DATABASE_URL",
            f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
        ),
        api_prefix=os.getenv("API_PREFIX", "/api"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        approval_policy_path=_resolve_policy_path(os.getenv("APPROVAL_POLICY_PATH")),
        dev_identity_header=os.getenv("DEV_IDENTITY_HEADER", "X-Employee-Id"),
        execution_max_attempts=int(os.getenv("EXECUTION_MAX_ATTEMPTS", "3")),
        execution_stale_timeout_seconds=int(
            os.getenv("EXECUTION_STALE_TIMEOUT_SECONDS", "300")
        ),
    )


def configure_logging(log_level: str | None = None) -> None:
    """Configure root Python logging consistently for the application."""
    level_name = (log_level or get_settings().log_level).upper()
    logging.basicConfig(
        level=getattr(logging, level_name, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def load_approval_policy(policy_path: Path | None = None) -> dict[str, Any]:
    """Read and minimally validate the YAML approval policy configuration file.

    This helper provides configuration access only; policy evaluation logic
    belongs to a later implementation stage.
    """
    target = policy_path or get_settings().approval_policy_path
    if not target.is_file():
        raise FileNotFoundError(f"Approval policy file not found: {target}")

    raw_data = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError(f"Approval policy file must contain a YAML mapping: {target}")
    if "policy_version" not in raw_data or "rules" not in raw_data or "security" not in raw_data:
        raise ValueError(
            "Approval policy YAML must define 'policy_version', 'rules', and 'security'."
        )
    return raw_data


settings: Settings = get_settings()

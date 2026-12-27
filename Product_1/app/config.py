"""Application configuration backed by environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Central runtime configuration loaded from environment or .env file."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RiskRadar"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'riskradar.db').as_posix()}"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_base_url: str = "http://127.0.0.1:8000"
    random_seed: int = 42
    risk_method_version: str = "risk-rules-v1.0"
    feature_version: str = "features-v1.0"
    auth_secret_key: str = "dev-only-change-in-production-riskradar-v1"
    token_ttl_minutes: int = 480
    log_level: str = "INFO"
    allowed_origins: str = "http://localhost:8501,http://127.0.0.1:8501"
    raw_data_dir: str = str(BASE_DIR / "data" / "raw")
    quarantine_export_dir: str = str(BASE_DIR / "data" / "quarantine")
    processed_data_dir: str = str(BASE_DIR / "data" / "processed")
    high_value_tx_threshold: float = 500_000.0
    high_topup_24h_threshold: float = 1_000_000.0
    anomaly_min_samples: int = 20
    demo_admin_password: str = "Admin!RiskRadar2026"
    demo_analyst_password: str = "Analyst!RiskRadar2026"

    @field_validator("api_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith("/"):
            raise ValueError("api_prefix must start with '/'.")
        return cleaned

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.strip().upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}.")
        return upper

    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def raw_data_path(self) -> Path:
        p = Path(self.raw_data_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def quarantine_export_path(self) -> Path:
        p = Path(self.quarantine_export_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def processed_data_path(self) -> Path:
        p = Path(self.processed_data_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

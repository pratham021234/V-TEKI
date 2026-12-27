"""Custom domain exceptions and sanitized HTTP error structures."""

from typing import Any, Optional


class RiskRadarError(Exception):
    """Base application error carrying safe public metadata."""

    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        error_code: Optional[str] = None,
        status_code: Optional[int] = None,
        details: Optional[Any] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class NotFoundError(RiskRadarError):
    status_code = 404
    error_code = "not_found"


class ValidationFailedError(RiskRadarError):
    status_code = 422
    error_code = "validation_error"


class ConflictError(RiskRadarError):
    status_code = 409
    error_code = "conflict"


class UnauthorizedError(RiskRadarError):
    status_code = 401
    error_code = "unauthorized"


class ForbiddenError(RiskRadarError):
    status_code = 403
    error_code = "forbidden"


class IngestionError(RiskRadarError):
    status_code = 422
    error_code = "ingestion_error"


class DatabaseUnavailableError(RiskRadarError):
    status_code = 503
    error_code = "database_unavailable"

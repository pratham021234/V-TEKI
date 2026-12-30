"""Typed application exception hierarchy with safe client-facing messages."""

from __future__ import annotations


class DataSentinelError(Exception):
    """Base exception for DataSentinel domain and security errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "datasentinel_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class SecurityError(DataSentinelError):
    """Raised when a file access or security boundary check fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "security_error",
    ) -> None:
        super().__init__(message, status_code=status_code, error_code=error_code)


class ConfigurationError(DataSentinelError):
    """Raised when registry or policy configuration is invalid or missing."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "configuration_error",
    ) -> None:
        super().__init__(message, status_code=status_code, error_code=error_code)

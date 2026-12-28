"""Domain-specific exception hierarchy for RegIntel."""

from __future__ import annotations


class RegIntelError(Exception):
    """Base exception for application domain errors."""


class UnknownRoleError(RegIntelError, PermissionError):
    """Raised when an unrecognized role name is supplied to the permission policy."""


class UnauthorizedAccessError(RegIntelError, PermissionError):
    """Raised when a role attempts to access a document classification it is not granted."""


class InvalidAccessLevelError(RegIntelError, ValueError):
    """Raised when an unsupported document access level is encountered."""


class DocumentValidationError(RegIntelError, ValueError):
    """Raised when document metadata or content fails validation."""


class DuplicateDocumentError(RegIntelError, ValueError):
    """Raised when attempting to persist a document with an already registered document_id."""

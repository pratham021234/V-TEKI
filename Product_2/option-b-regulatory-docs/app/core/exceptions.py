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


class ManifestValidationError(RegIntelError, ValueError):
    """Raised when a document manifest file or entry fails validation."""


class SectionExtractionError(RegIntelError, ValueError):
    """Raised when section headings or body boundaries cannot be parsed reliably."""


class SourceContentChangedError(RegIntelError, ValueError):
    """Raised when an already-ingested document ID has a different source content hash."""


class ObligationExtractionError(RegIntelError, ValueError):
    """Raised when obligation extraction or structured output validation fails."""


class ObligationNotFoundError(RegIntelError, LookupError):
    """Raised when an obligation ID cannot be found in the persistent register."""


class InvalidReviewActionError(RegIntelError, ValueError):
    """Raised when a review action uses an invalid status, reviewer, or missing rationale."""


class SourceIntegrityError(RegIntelError, ValueError):
    """Raised when an obligation's source hash, section ownership, or span fails verification."""


class InvalidIdentityError(RegIntelError, PermissionError):
    """Raised when a user identity is missing, unknown, or inactive."""


class CitationValidationError(RegIntelError, ValueError):
    """Raised when a citation fails source integrity, authorization, or support validation."""


class AnswerGenerationError(RegIntelError, ValueError):
    """Raised when an answer generator returns malformed or schema-invalid output."""






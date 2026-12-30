"""File access security controls and path validation for DataSentinel."""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.config import BASE_DIR, get_settings
from app.core.exceptions import SecurityError


def resolve_safe_data_path(
    raw_path: str | Path,
    *,
    allowed_dir: Path | None = None,
    allowed_extensions: tuple[str, ...] | None = None,
    must_exist: bool = True,
) -> Path:
    """Validate and resolve a dataset path strictly inside the approved data directory.

    Controls enforced:
    - Rejects empty paths and null bytes.
    - Resolves relative paths against the project root (or ``allowed_dir`` when the
      path is a bare filename such as ``customers.csv``).
    - Uses ``Path.resolve()`` to collapse traversal segments (``..``) and symlinks.
    - Verifies strict containment inside the resolved ``allowed_dir``.
    - Enforces allowed file extensions (``.csv`` by default).
    - Rejects directories and (when ``must_exist=True``) missing files.
    - Never echoes sensitive raw file contents in error messages.
    """
    settings = get_settings()
    base_data_dir = (allowed_dir or settings.data_dir).resolve()
    extensions = tuple(
        ext.lower() for ext in (allowed_extensions or settings.allowed_data_extensions)
    )

    path_str = str(raw_path).strip()
    if not path_str:
        raise SecurityError(
            "Dataset file path cannot be empty.",
            status_code=400,
            error_code="invalid_data_path",
        )
    if "\x00" in path_str:
        raise SecurityError(
            "Dataset file path contains invalid control characters.",
            status_code=400,
            error_code="invalid_data_path",
        )

    raw = Path(path_str)
    if raw.is_absolute():
        candidate = raw.resolve()
    else:
        # Support project-relative paths ("data/customers.csv") and bare filenames ("customers.csv").
        project_candidate = (BASE_DIR / raw).resolve()
        if project_candidate.is_relative_to(base_data_dir):
            candidate = project_candidate
        elif raw.parent == Path("."):
            candidate = (base_data_dir / raw).resolve()
        elif raw.parts and raw.parts[0] == "data":
            # Support normalized "data/<rel>" entries when validating against a custom allowed_dir.
            candidate = (base_data_dir / Path(*raw.parts[1:])).resolve()
        else:
            candidate = project_candidate

    if not candidate.is_relative_to(base_data_dir):
        raise SecurityError(
            "Access denied: dataset path must reside inside the approved data directory.",
            status_code=400,
            error_code="path_outside_data_dir",
        )

    if candidate == base_data_dir:
        raise SecurityError(
            "Dataset path must reference a file, not the data directory itself.",
            status_code=400,
            error_code="invalid_data_path",
        )

    if candidate.suffix.lower() not in extensions:
        allowed_label = ", ".join(extensions)
        raise SecurityError(
            f"Unsupported dataset file extension. Allowed extensions: {allowed_label}.",
            status_code=400,
            error_code="unsupported_file_type",
        )

    if must_exist:
        if not candidate.exists():
            raise SecurityError(
                "Registered dataset file does not exist inside the approved data directory.",
                status_code=404,
                error_code="data_file_not_found",
            )
        if not candidate.is_file():
            raise SecurityError(
                "Registered dataset path must point to a regular file.",
                status_code=400,
                error_code="invalid_data_path",
            )

    return candidate


def compute_file_sha256(
    file_path: Path,
    *,
    allowed_dir: Path | None = None,
) -> str:
    """Compute a SHA-256 fingerprint for a validated dataset file without storing contents."""
    resolved = resolve_safe_data_path(file_path, allowed_dir=allowed_dir, must_exist=True)
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def to_safe_relative_path(
    resolved_path: Path,
    *,
    allowed_dir: Path | None = None,
) -> str:
    """Return a non-absolute POSIX path safe to persist and expose in API responses."""
    settings = get_settings()
    base_data_dir = (allowed_dir or settings.data_dir).resolve()
    target = resolved_path.resolve()

    if not target.is_relative_to(base_data_dir):
        raise SecurityError(
            "Access denied: dataset path must reside inside the approved data directory.",
            status_code=400,
            error_code="path_outside_data_dir",
        )

    if target.is_relative_to(BASE_DIR.resolve()):
        return target.relative_to(BASE_DIR.resolve()).as_posix()

    return f"data/{target.relative_to(base_data_dir).as_posix()}"

"""Validated loaders for the JSON source registry and YAML policy configuration."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.exceptions import ConfigurationError
from app.core.security import resolve_safe_data_path
from app.schemas.policy import PolicyFileConfig
from app.schemas.source import SourceRegistryEntry


def load_source_registry(
    registry_path: Path | None = None,
    *,
    allowed_dir: Path | None = None,
    verify_files_exist: bool = True,
) -> list[SourceRegistryEntry]:
    """Load, schema-validate, and path-verify ``data/sources.json``.

    Missing optional metadata fields remain ``None`` and are never fabricated.
    """
    settings = get_settings()
    target = (registry_path or settings.sources_registry_path).resolve()
    if not target.is_file():
        raise ConfigurationError(f"Source registry file not found: {target.name}")

    try:
        raw_payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigurationError("Source registry JSON is malformed.") from exc

    if not isinstance(raw_payload, list):
        raise ConfigurationError("Source registry must be a JSON array of source objects.")

    entries: list[SourceRegistryEntry] = []
    seen_ids: set[str] = set()
    for item in raw_payload:
        try:
            entry = SourceRegistryEntry.model_validate(item)
        except ValidationError as exc:
            raise ConfigurationError("Source registry entry failed schema validation.") from exc

        if entry.source_id in seen_ids:
            raise ConfigurationError(f"Duplicate source_id in registry: {entry.source_id}")
        seen_ids.add(entry.source_id)

        # Enforce file-access security controls for every registered source path.
        resolve_safe_data_path(
            entry.file_path,
            allowed_dir=allowed_dir or settings.data_dir,
            must_exist=verify_files_exist,
        )
        entries.append(entry)

    return entries


def load_policies(policies_path: Path | None = None) -> PolicyFileConfig:
    """Load and validate privacy governance policies from ``data/policies.yaml``."""
    settings = get_settings()
    target = (policies_path or settings.policies_path).resolve()
    if not target.is_file():
        raise ConfigurationError(f"Policy configuration file not found: {target.name}")

    try:
        raw_data = yaml.safe_load(target.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError("Policy YAML file is malformed.") from exc

    if not isinstance(raw_data, dict):
        raise ConfigurationError("Policy YAML root must be a mapping.")

    try:
        return PolicyFileConfig.model_validate(raw_data)
    except ValidationError as exc:
        raise ConfigurationError("Policy YAML failed schema validation.") from exc

"""Deterministic SHA-256 content hashing helpers for document integrity."""

from __future__ import annotations

import hashlib


def calculate_content_hash(content: str) -> str:
    """Calculate the lowercase hexadecimal SHA-256 hash of UTF-8 text content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()

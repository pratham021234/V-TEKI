"""Canonical re-export of centralized application configuration.

Settings live in app.config; importing from app.core.config ensures a single source of truth.
"""

from app.config import BASE_DIR, Settings, get_settings

__all__ = ["BASE_DIR", "Settings", "get_settings"]

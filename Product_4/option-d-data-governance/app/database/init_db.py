"""Safe, repeatable database schema initialization for DataSentinel.

Usage (from ``option-d-data-governance``):
    python -m app.database.init_db
"""

from __future__ import annotations

import logging
import sys

from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.logging_config import configure_logging
from app.database.connection import Base, engine
import app.models  # noqa: F401  -- Register all ORM models on Base.metadata

logger = logging.getLogger(__name__)

EXPECTED_TABLES: tuple[str, ...] = (
    "data_sources",
    "scan_runs",
    "source_columns",
    "column_profiles",
    "classifications",
    "policy_rules",
    "policy_findings",
    "reviews",
    "remediation_actions",
    "audit_logs",
)


def _ensure_additive_columns(active_engine: Engine) -> None:
    """Safely add newly introduced optional columns on existing SQLite databases."""
    if active_engine.dialect.name != "sqlite":
        return
    inspector = inspect(active_engine)
    if "remediation_actions" not in inspector.get_table_names():
        return
    existing_cols = {col["name"] for col in inspector.get_columns("remediation_actions")}
    statements: list[str] = []
    if "priority" not in existing_cols:
        statements.append(
            "ALTER TABLE remediation_actions ADD COLUMN priority VARCHAR(16) NOT NULL DEFAULT 'medium'"
        )
    if "completion_notes" not in existing_cols:
        statements.append(
            "ALTER TABLE remediation_actions ADD COLUMN completion_notes TEXT"
        )
    if statements:
        with active_engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))
        logger.info("Applied %d additive column upgrade(s) to remediation_actions.", len(statements))


def init_database(target_engine: Engine | None = None) -> list[str]:
    """Create all missing database tables safely without dropping existing data."""
    active_engine = target_engine or engine
    try:
        Base.metadata.create_all(bind=active_engine, checkfirst=True)
        _ensure_additive_columns(active_engine)
        inspector = inspect(active_engine)
        existing_tables = sorted(inspector.get_table_names())
        missing = sorted(set(EXPECTED_TABLES) - set(existing_tables))
        if missing:
            raise RuntimeError(
                f"Database initialization incomplete; missing tables: {', '.join(missing)}"
            )
        logger.info("Database schema verified (%d tables present).", len(existing_tables))
        return existing_tables
    except SQLAlchemyError:
        logger.exception("Failed to initialize database schema.")
        raise


def main() -> int:
    """CLI entry point for ``python -m app.database.init_db``."""
    configure_logging()
    try:
        tables = init_database()
    except Exception as exc:
        print(f"[ERROR] Database initialization failed: {exc}", file=sys.stderr)
        return 1

    print(f"Database URL: {engine.url}")
    print(f"Tables verified ({len(tables)}): {', '.join(tables)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

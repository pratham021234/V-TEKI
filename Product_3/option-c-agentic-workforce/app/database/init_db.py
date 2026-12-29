"""Safe, repeatable database schema initialization for WorkFlowGuard.

Usage (from ``option-c-agentic-workforce``):
    python -m app.database.init_db
"""

from __future__ import annotations

import logging
import sys

from sqlalchemy import Engine, inspect
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import configure_logging
from app.database.connection import Base, engine
import app.models  # noqa: F401  -- Ensures all ORM models are registered on Base.metadata

logger = logging.getLogger(__name__)

EXPECTED_TABLES: tuple[str, ...] = (
    "employees",
    "requests",
    "request_extractions",
    "approvals",
    "tool_executions",
    "audit_logs",
    "idempotency_records",
)


def init_database(target_engine: Engine | None = None) -> list[str]:
    """Create all missing database tables safely without dropping existing data."""
    active_engine = target_engine or engine
    try:
        Base.metadata.create_all(bind=active_engine, checkfirst=True)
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

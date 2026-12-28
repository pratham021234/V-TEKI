"""Database schema initialization entrypoint for RegIntel.

Usage:
    python -m app.database.init_db
"""

from __future__ import annotations

from sqlalchemy import Engine, inspect

from app.config import get_settings
from app.database.base import Base
from app.database.connection import get_engine, supports_fts5


def init_db(engine: Engine | None = None) -> list[str]:
    """Create all registered SQLAlchemy tables and return their sorted names."""
    # Import models package to guarantee all tables are registered on Base.metadata.
    import app.models  # noqa: F401

    target = engine or get_engine()
    Base.metadata.create_all(bind=target, checkfirst=True)
    return sorted(inspect(target).get_table_names())


def main() -> None:
    settings = get_settings()
    engine = get_engine()
    tables = init_db(engine)
    fts5 = supports_fts5(engine)
    print(f"Database URL: {settings.database_url}")
    print(f"SQLite FTS5 available: {fts5}")
    print(f"Initialized tables ({len(tables)}): {', '.join(tables)}")


if __name__ == "__main__":
    main()

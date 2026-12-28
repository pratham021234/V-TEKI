"""Database schema initialization entrypoint for RegIntel.

Usage:
    python -m app.database.init_db
"""

from __future__ import annotations

from sqlalchemy import Engine, inspect, text

from app.config import get_settings
from app.database.base import Base
from app.database.connection import get_engine, supports_fts5

_ADDITIVE_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("document_sections", "body_start_offset", "INTEGER"),
    ("document_sections", "body_end_offset", "INTEGER"),
    ("document_sections", "body_text", "TEXT"),
    ("ingestion_runs", "outcome", "VARCHAR(32)"),
)


def _apply_additive_column_migrations(engine: Engine) -> None:
    """Safely add newly introduced nullable columns to existing SQLite tables."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table_name, column_name, column_sql_type in _ADDITIVE_COLUMNS:
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            if column_name not in existing_cols:
                conn.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        f"ADD COLUMN {column_name} {column_sql_type};"
                    )
                )


def init_db(engine: Engine | None = None) -> list[str]:
    """Create all registered SQLAlchemy tables, apply safe additive migrations, and return names."""
    # Import models package to guarantee all tables are registered on Base.metadata.
    import app.models  # noqa: F401

    target = engine or get_engine()
    Base.metadata.create_all(bind=target, checkfirst=True)
    _apply_additive_column_migrations(target)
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

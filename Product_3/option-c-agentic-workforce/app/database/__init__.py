"""Database connection, session management, and schema initialization package.

Import ``init_database`` and ``EXPECTED_TABLES`` directly from
``app.database.init_db`` so ``python -m app.database.init_db`` runs cleanly
without a ``runpy`` RuntimeWarning.
"""

from app.database.connection import (
    Base,
    SessionLocal,
    check_database_connection,
    create_database_engine,
    engine,
    get_db,
    normalize_database_url,
)

__all__ = [
    "Base",
    "SessionLocal",
    "check_database_connection",
    "create_database_engine",
    "engine",
    "get_db",
    "normalize_database_url",
]

"""Database connection, engine lifecycle, session factory, and Declarative Base."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import BASE_DIR, get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.x Declarative Base for all WorkFlowGuard models."""


def normalize_database_url(database_url: str) -> str:
    """Resolve relative SQLite file paths against the project root."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return database_url

    db_path_str = url.database
    if not db_path_str or db_path_str == ":memory:":
        return database_url

    db_path = Path(db_path_str)
    if not db_path.is_absolute():
        db_path = (BASE_DIR / db_path).resolve()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path.as_posix()}"


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enable strict SQLite foreign-key enforcement and safe concurrency settings."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON;")
            cursor.execute("PRAGMA busy_timeout = 5000;")
            cursor.execute("PRAGMA journal_mode = WAL;")
        finally:
            cursor.close()


def create_database_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine with SQLite safety pragmas."""
    raw_url = database_url or get_settings().database_url
    normalized_url = normalize_database_url(raw_url)
    url = make_url(normalized_url)

    engine_kwargs: dict[str, Any] = {
        "future": True,
        "pool_pre_ping": True,
    }

    if url.get_backend_name() == "sqlite":
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if url.database in (None, "", ":memory:"):
            engine_kwargs["poolclass"] = StaticPool

    db_engine = create_engine(normalized_url, **engine_kwargs)

    if url.get_backend_name() == "sqlite":
        event.listen(db_engine, "connect", _configure_sqlite_pragmas)

    return db_engine


engine: Engine = create_database_engine()

SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session and ensure rollback/cleanup on errors."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_connection(target_engine: Engine | None = None) -> tuple[bool, str | None, int | None]:
    """Verify active database connectivity and count visible user tables.

    Returns ``(connected, error_message, tables_count)``.
    """
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            dialect = active_engine.dialect.name
            if dialect == "sqlite":
                result = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM sqlite_master "
                        "WHERE type='table' AND name NOT LIKE 'sqlite_%';"
                    )
                )
                tables_count = int(result.scalar_one())
            else:
                tables_count = None
        return True, None, tables_count
    except SQLAlchemyError as exc:
        logger.error("Database connectivity check failed: %s", exc)
        return False, str(exc), None

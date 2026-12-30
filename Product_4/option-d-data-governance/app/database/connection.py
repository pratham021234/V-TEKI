"""SQLAlchemy 2.x engine, session management, SQLite safety pragmas, and Base."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import BASE_DIR, get_settings

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.x Declarative Base for all DataSentinel models."""


class TimestampMixin:
    """Standard created/updated UTC timestamps for mutable governance records."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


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
    """Enforce SQLite foreign keys and safe transactional/concurrency pragmas."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON;")
            cursor.execute("PRAGMA busy_timeout = 5000;")
            cursor.execute("PRAGMA journal_mode = WAL;")
        finally:
            cursor.close()


def create_database_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine with SQLite safety enforcement."""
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
    """Yield a managed SQLAlchemy session with rollback on unhandled errors."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_connection(
    target_engine: Engine | None = None,
) -> tuple[bool, str | None, int | None, bool | None]:
    """Verify database connectivity, table count, and SQLite foreign-key status.

    Returns ``(connected, error_message, tables_count, foreign_keys_enabled)``.
    """
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            dialect = active_engine.dialect.name
            if dialect == "sqlite":
                table_result = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM sqlite_master "
                        "WHERE type='table' AND name NOT LIKE 'sqlite_%';"
                    )
                )
                tables_count = int(table_result.scalar_one())
                fk_result = conn.execute(text("PRAGMA foreign_keys;"))
                foreign_keys_enabled = bool(fk_result.scalar_one())
            else:
                tables_count = None
                foreign_keys_enabled = None
        return True, None, tables_count, foreign_keys_enabled
    except SQLAlchemyError:
        logger.exception("Database connectivity check failed.")
        return False, "Database connectivity check failed.", None, None

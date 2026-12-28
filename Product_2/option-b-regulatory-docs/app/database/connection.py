"""Database engine creation, SQLite pragmas, and transactional sessions."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enforce foreign keys and safe SQLite defaults on every new connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and ":memory:" not in database_url:
        db_file = Path(database_url[len(prefix) :])
        db_file.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite (or other URLs)."""
    url = database_url or get_settings().database_url
    is_sqlite = url.startswith("sqlite:")

    kwargs: dict[str, Any] = {"future": True}
    if is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False}
        if url == "sqlite:///:memory:":
            kwargs["poolclass"] = StaticPool
        else:
            _ensure_sqlite_parent_dir(url)

    engine = create_engine(url, **kwargs)
    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Return lazily initialized default SQLAlchemy engine."""
    global _engine
    if _engine is None:
        _engine = create_db_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return lazily initialized sessionmaker bound to the default engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def reset_database_state() -> None:
    """Dispose cached engine/sessionmaker (useful in tests and reconfiguration)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


@contextmanager
def db_transaction(session_factory: sessionmaker[Session] | None = None) -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy session scope with automatic rollback."""
    factory = session_factory or get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI-compatible session dependency."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def supports_fts5(engine: Engine | None = None) -> bool:
    """Return True when the underlying SQLite build supports the FTS5 extension."""
    target = engine or get_engine()
    if target.dialect.name != "sqlite":
        return False
    try:
        with target.begin() as conn:
            conn.execute(text("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(content);"))
            conn.execute(text("DROP TABLE IF EXISTS _fts5_probe;"))
        return True
    except Exception:
        return False

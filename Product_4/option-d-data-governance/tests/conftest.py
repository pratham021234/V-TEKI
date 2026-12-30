"""Shared pytest fixtures for DataSentinel foundation tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.database.connection import create_database_engine
from app.database.init_db import init_database


@pytest.fixture()
def test_engine() -> Generator[Engine, None, None]:
    """Provide an isolated in-memory SQLite engine with foreign keys enabled."""
    engine = create_database_engine("sqlite:///:memory:")
    init_database(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy session bound to the test engine."""
    factory = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()

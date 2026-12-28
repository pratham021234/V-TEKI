"""Shared pytest fixtures for RegIntel Phase 1 tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.database.connection import create_db_engine
from app.database.init_db import init_db
from scripts.generate_documents import generate_documents


@pytest.fixture()
def temp_db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Provide an isolated file-backed SQLite engine initialized with all tables."""
    db_file = tmp_path / "test_regintel.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(temp_db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session bound to the isolated test database."""
    factory = sessionmaker(
        bind=temp_db_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def generated_corpus_dir(tmp_path: Path) -> Path:
    """Generate the five synthetic documents and manifest into an isolated directory."""
    corpus_dir = tmp_path / "documents"
    generate_documents(corpus_dir)
    return corpus_dir

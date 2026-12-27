"""Shared Pytest fixtures using isolated temporary SQLite databases."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.core.security import create_access_token
from app.database.connection import create_db_engine, get_db
from app.database.init_db import init_database
from app.main import create_app


@pytest.fixture()
def temp_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_riskradar.db"


@pytest.fixture()
def db_engine(temp_db_path: Path):
    eng = create_db_engine(f"sqlite:///{temp_db_path.as_posix()}")
    init_database(target_engine=eng, seed_users=True)
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(db_engine) -> Generator[Session, None, None]:
    TestingSession = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_engine) -> Generator[TestClient, None, None]:
    TestingSession = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    token, _ = create_access_token(username="admin", role="admin", display_name="Risk Administrator Demo")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def analyst_headers() -> dict[str, str]:
    token, _ = create_access_token(username="analyst", role="analyst", display_name="Risk Analyst Demo")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def sample_raw_dir(tmp_path: Path) -> Path:
    """Create a small deterministic raw CSV dataset directory for fast isolated tests."""
    import sys

    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from scripts.generate_data import generate_dataset

    out = tmp_path / "raw"
    generate_dataset(seed=42, out_dir=out)
    return out


@pytest.fixture()
def demo_passwords() -> tuple[str, str]:
    s = get_settings()
    return s.demo_admin_password, s.demo_analyst_password

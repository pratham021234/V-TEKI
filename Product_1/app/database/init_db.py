"""Database initialization and demo user seeding.

Usage:
    python -m app.database.init_db
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import SCHEMA_VERSION, UserRole
from app.core.security import hash_password
from app.database.base import Base
from app.database.connection import SessionLocal, engine
import app.models  # noqa: F401  (register all ORM models)
from app.models.audit import SchemaMetadata, User


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_demo_users(db: Session) -> list[str]:
    """Seed local demo Analyst and Admin accounts idempotently using PBKDF2 hashes."""
    settings = get_settings()
    now = utc_now_iso()
    accounts = [
        ("analyst", "Risk Analyst Demo", UserRole.ANALYST.value, settings.demo_analyst_password),
        ("analyst2", "Senior Risk Analyst", UserRole.ANALYST.value, settings.demo_analyst_password),
        ("admin", "Risk Administrator Demo", UserRole.ADMIN.value, settings.demo_admin_password),
    ]
    created: list[str] = []
    for username, display_name, role, raw_password in accounts:
        existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if existing is None:
            db.add(
                User(
                    username=username,
                    display_name=display_name,
                    role=role,
                    password_hash=hash_password(raw_password),
                    is_active=True,
                    created_at=now,
                )
            )
            created.append(username)
    db.commit()
    return created


def init_database(target_engine: Engine | None = None, *, seed_users: bool = True) -> None:
    """Create all tables, record schema version, and optionally seed demo users."""
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    with Session(eng) as db:
        existing_meta = db.execute(
            select(SchemaMetadata).where(SchemaMetadata.schema_version == SCHEMA_VERSION)
        ).scalar_one_or_none()
        if existing_meta is None:
            db.add(SchemaMetadata(schema_version=SCHEMA_VERSION, applied_at=utc_now_iso()))
            db.commit()
        if seed_users:
            seed_demo_users(db)


def main() -> None:
    init_database(seed_users=True)
    settings = get_settings()
    print(f"Database initialized successfully: {settings.database_url} (schema v{SCHEMA_VERSION})")
    with SessionLocal() as db:
        users = db.execute(select(User)).scalars().all()
        print(f"Seeded users: {', '.join(f'{u.username} ({u.role})' for u in users)}")


if __name__ == "__main__":
    main()

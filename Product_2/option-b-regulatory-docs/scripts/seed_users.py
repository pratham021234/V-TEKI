"""Seed the three assessment-only demo user identities into SQLite.

DEMO IDENTITY NOTICE:
These accounts exist solely for local technical assessment role-switching and
are NOT production authentication.

Usage:
    python scripts/seed_users.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker

from app.core.constants import DEMO_AUTH_NOTICE, DEMO_IDENTITIES
from app.core.permissions import get_allowed_level_values, resolve_role
from app.database.connection import db_transaction, get_engine
from app.database.init_db import init_db
from app.models.user import User


def seed_demo_users(engine: Engine | None = None) -> list[dict[str, object]]:
    """Idempotently create or update the three assessment demo identities."""
    target_engine = engine or get_engine()
    init_db(target_engine)
    factory = sessionmaker(
        bind=target_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    results: list[dict[str, object]] = []
    with db_transaction(factory) as session:
        for identity in DEMO_IDENTITIES:
            resolved_role = resolve_role(identity.role)
            existing = session.scalar(select(User).where(User.user_id == identity.user_id))
            if existing is None:
                user = User(
                    user_id=identity.user_id,
                    username=identity.username,
                    display_name=identity.display_name,
                    email=identity.email,
                    role=resolved_role.value,
                    description=identity.description,
                    is_demo=True,
                    is_active=True,
                )
                session.add(user)
                action = "created"
            else:
                existing.username = identity.username
                existing.display_name = identity.display_name
                existing.email = identity.email
                existing.role = resolved_role.value
                existing.description = identity.description
                existing.is_demo = True
                existing.is_active = True
                action = "updated"

            results.append(
                {
                    "user_id": identity.user_id,
                    "username": identity.username,
                    "display_name": identity.display_name,
                    "email": identity.email,
                    "role": resolved_role.value,
                    "allowed_access_levels": get_allowed_level_values(resolved_role),
                    "action": action,
                }
            )

    return results


def main() -> None:
    print(DEMO_AUTH_NOTICE)
    seeded = seed_demo_users()
    print(f"Seeded {len(seeded)} demo identities:")
    for item in seeded:
        print(
            f"  - {item['user_id']} | {item['display_name']:18s} | "
            f"role={item['role']:18s} | access={item['allowed_access_levels']} | "
            f"({item['action']})"
        )


if __name__ == "__main__":
    main()

"""Seed local demo users idempotently.

Usage:
    python scripts/seed_demo_users.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.database.connection import SessionLocal
from app.database.init_db import init_database, seed_demo_users


def main() -> None:
    init_database(seed_users=False)
    with SessionLocal() as db:
        created = seed_demo_users(db)
    print(f"Seeded demo users: {created if created else 'all already present'}")


if __name__ == "__main__":
    main()

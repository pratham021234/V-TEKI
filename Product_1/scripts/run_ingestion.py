"""CLI script to initialize DB and run idempotent ingestion.

Usage:
    python scripts/run_ingestion.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.database.connection import SessionLocal
from app.database.init_db import init_database
from app.services.ingestion_service import run_ingestion


def main() -> None:
    init_database(seed_users=True)
    with SessionLocal() as db:
        result = run_ingestion(db, triggered_by="cli-admin", actor_role="admin")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Safely reset (and optionally recreate) the isolated WorkFlowGuard demo database.

Safety guards:
- Explicitly REFUSES to delete ``data/workflowguard.db`` or any path outside
  ``option-c-agentic-workforce/data/``.
- Requires interactive confirmation (``RESET DEMO``) unless ``--yes`` is given.

Usage (from ``option-c-agentic-workforce``):
    python scripts/reset_demo.py
    python scripts/reset_demo.py --recreate
    python scripts/reset_demo.py --yes --recreate
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import DEFAULT_DB_PATH
from scripts.setup_demo import (
    DEFAULT_DEMO_DB_PATH,
    DEFAULT_MANIFEST_PATH,
    build_demo_environment,
)


def _validate_reset_target(target_db: Path) -> Path:
    resolved = target_db.resolve()
    primary = DEFAULT_DB_PATH.resolve()
    data_dir = (PROJECT_ROOT / "data").resolve()

    if resolved == primary:
        raise ValueError(f"Refusing to delete the primary database: {primary}")
    if data_dir not in resolved.parents:
        raise ValueError(
            f"Refusing to delete file outside project data directory ({data_dir}): {resolved}"
        )
    if resolved.suffix.lower() != ".db":
        raise ValueError(f"Refusing to delete non-.db target: {resolved}")
    return resolved


def reset_demo_database(
    target_db: Path = DEFAULT_DEMO_DB_PATH,
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    recreate: bool = False,
) -> dict[str, object]:
    resolved = _validate_reset_target(target_db)
    removed: list[str] = []

    for candidate in (
        resolved,
        Path(f"{resolved}-wal"),
        Path(f"{resolved}-shm"),
    ):
        if candidate.exists():
            candidate.unlink()
            removed.append(candidate.name)

    if manifest_path.exists():
        manifest_path.unlink()
        removed.append(manifest_path.name)

    recreated_manifest = None
    if recreate:
        recreated_manifest = build_demo_environment(resolved, manifest_path=manifest_path)

    return {
        "target_db": str(resolved),
        "removed_files": removed,
        "recreated": recreate,
        "scenario_count": recreated_manifest["scenario_count"] if recreated_manifest else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely reset the isolated WorkFlowGuard demo database.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DEMO_DB_PATH, help="Demo SQLite DB path to reset.")
    parser.add_argument("--manifest-path", type=Path, default=DEFAULT_MANIFEST_PATH, help="Demo manifest path.")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt.")
    parser.add_argument("--recreate", action="store_true", help="Rebuild all 10 demo scenarios immediately after reset.")
    args = parser.parse_args()

    try:
        resolved = _validate_reset_target(args.db_path)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if not args.yes:
        print(f"This will permanently delete the isolated demo database: {resolved}")
        answer = input("Type 'RESET DEMO' to confirm: ").strip()
        if answer != "RESET DEMO":
            print("Reset cancelled.")
            return 2

    try:
        result = reset_demo_database(resolved, manifest_path=args.manifest_path, recreate=args.recreate)
    except Exception as exc:
        print(f"[ERROR] Demo reset failed: {exc}", file=sys.stderr)
        return 1

    print(f"Demo reset complete for: {result['target_db']}")
    print(f"Removed files: {result['removed_files'] or 'none (already absent)'}")
    if result["recreated"]:
        print(f"Recreated demo environment with {result['scenario_count']} scenarios.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

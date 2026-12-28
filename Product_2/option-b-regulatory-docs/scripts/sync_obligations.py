"""CLI entrypoint for idempotent synchronization of Phase 3 obligations into SQLite.

Usage:
    python scripts/sync_obligations.py
    python scripts/sync_obligations.py --summary-output evidence/phase-04-registry-summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.exceptions import ObligationExtractionError
from app.services.obligation_extractor import DEFAULT_EXTRACTION_OUTPUT_PATH
from app.services.obligation_registry_service import (
    list_obligations,
    sync_extraction_to_registry,
    verify_persisted_obligations_integrity,
)

DEFAULT_REGISTRY_SUMMARY_PATH: Path = PROJECT_ROOT / "evidence" / "phase-04-registry-summary.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Idempotently synchronize Phase 3 extraction JSON into the SQLite obligation register."
    )
    parser.add_argument(
        "--extraction-json",
        type=Path,
        default=DEFAULT_EXTRACTION_OUTPUT_PATH,
        help="Path to Phase 3 obligation_extraction.json.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=None,
        help="Optional path to write JSON summary report.",
    )
    parser.add_argument(
        "--actor-user-id",
        type=str,
        default="USER-003",
        help="Seeded demo user ID recorded as actor in audit logs.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = sync_extraction_to_registry(
            extraction_path=args.extraction_json,
            actor_user_id=args.actor_user_id,
        )
    except ObligationExtractionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    checked, integrity_errors = verify_persisted_obligations_integrity()
    register_snapshot = list_obligations()

    print(f"Source artifact: {summary.source_artifact}")
    print(
        f"Sync outcome: statements_examined={summary.statements_examined}, "
        f"inserted={summary.inserted}, unchanged={summary.unchanged}, "
        f"requirements={summary.requirements_persisted}, prohibitions={summary.prohibitions_persisted}, "
        f"permissions_excluded={summary.permissions_excluded}, "
        f"guidance_excluded={summary.guidance_excluded}, "
        f"uncertain_excluded={summary.uncertain_excluded}, "
        f"low_confidence_excluded={summary.low_confidence_excluded}, "
        f"revision_conflicts={summary.revision_conflicts}, "
        f"failed={summary.failed}, rolled_back={summary.rolled_back}"
    )
    for err in summary.errors:
        print(f"  ERROR: {err}", file=sys.stderr)
    print(f"Source integrity check: checked={checked}, errors={len(integrity_errors)}")
    for err in integrity_errors:
        print(f"  INTEGRITY ERROR: {err}", file=sys.stderr)
    print(
        f"Register totals: total={register_snapshot.total}, "
        f"by_type={register_snapshot.summary_counts.by_type}, "
        f"by_review_status={register_snapshot.summary_counts.by_review_status}, "
        f"by_deadline_type={register_snapshot.summary_counts.by_deadline_type}"
    )

    if args.summary_output is not None:
        args.summary_output.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "sync_summary": summary.model_dump(mode="json"),
            "integrity_check": {
                "checked": checked,
                "error_count": len(integrity_errors),
                "errors": integrity_errors,
            },
            "register_counts": register_snapshot.summary_counts.model_dump(mode="json"),
        }
        with args.summary_output.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
        print(f"Summary written to: {args.summary_output}")

    return 1 if (summary.has_errors or integrity_errors) else 0


if __name__ == "__main__":
    raise SystemExit(main())

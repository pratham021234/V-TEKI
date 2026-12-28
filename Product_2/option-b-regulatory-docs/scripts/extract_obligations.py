"""CLI entrypoint for deterministic RegIntel obligation extraction (Phase 3).

Usage:
    python scripts/extract_obligations.py
    python scripts/extract_obligations.py --output data/processed/obligation_extraction.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.exceptions import ObligationExtractionError
from app.services.obligation_extractor import (
    DEFAULT_EXTRACTION_OUTPUT_PATH,
    DEFAULT_SUMMARY_OUTPUT_PATH,
    run_extraction_for_ingested_documents,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run deterministic obligation extraction over all ingested SQLite documents."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_EXTRACTION_OUTPUT_PATH,
        help="Path to write full obligation extraction JSON.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=DEFAULT_SUMMARY_OUTPUT_PATH,
        help="Path to write concise extraction summary JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run_extraction_for_ingested_documents(
            output_path=args.output,
            summary_path=args.summary_output,
            write_artifacts=True,
        )
    except ObligationExtractionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Extractor: {result.extractor_name}")
    print(f"Documents processed: {result.total_documents} | Sections examined: {result.total_sections_examined}")
    for doc in result.documents:
        print(
            f"  - {doc.document_id} ({doc.access_level:10s}) | "
            f"sections={doc.sections_examined} | stmts={doc.statements_classified:2d} | "
            f"mandatory={doc.mandatory_obligations:2d} | "
            f"req={doc.counts_by_type['requirement']} pro={doc.counts_by_type['prohibition']} "
            f"perm={doc.counts_by_type['permission']} guid={doc.counts_by_type['guidance']} "
            f"unc={doc.counts_by_type['uncertain']} | "
            f"deadlines={doc.deadlines_extracted} | review={doc.review_required_count}"
        )
        for stmt in doc.statements:
            dl = (
                f" | deadline={stmt.deadline_type.value}({stmt.deadline_text!r})"
                if stmt.deadline_type is not None
                else ""
            )
            flag = " [REVIEW]" if stmt.review_required else ""
            reg = "REG" if stmt.in_mandatory_register else "EXC"
            print(
                f"      [{reg}] {stmt.statement_id} | {stmt.obligation_type.value:11s} | "
                f"conf={stmt.confidence:.2f} ({stmt.confidence_level.value:6s}) | "
                f"span=[{stmt.start_offset},{stmt.end_offset}){dl}{flag}"
            )

    print(
        f"Totals: statements={result.total_statements_classified}, "
        f"mandatory={result.mandatory_obligation_count}, "
        f"requirement={result.requirement_count}, "
        f"prohibition={result.prohibition_count}, "
        f"permission={result.permission_count}, "
        f"guidance={result.guidance_count}, "
        f"uncertain={result.uncertain_count}, "
        f"deadlines={result.total_deadlines_extracted}, "
        f"review_required={result.review_required_count}"
    )
    print(f"Deadline breakdown: {result.deadline_counts_by_kind}")
    print(f"Full output written to: {args.output}")
    print(f"Summary written to: {args.summary_output}")
    return 0 if not result.validation_errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

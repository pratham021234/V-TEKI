"""CLI entrypoint for deterministic RegIntel document ingestion.

Usage:
    python scripts/ingest_documents.py
    python scripts/ingest_documents.py --manifest data/raw/documents/manifest.json
    python scripts/ingest_documents.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.exceptions import ManifestValidationError
from app.services.ingestion_service import ingest_from_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministically ingest RegIntel synthetic documents from manifest.json."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Path to manifest.json (defaults to configured data/raw/documents/manifest.json).",
    )
    parser.add_argument(
        "--documents-dir",
        type=Path,
        default=None,
        help="Directory containing source .txt files (defaults to manifest parent directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the complete IngestionSummary as JSON instead of human-readable text.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = ingest_from_manifest(
            manifest_path=args.manifest,
            documents_dir=args.documents_dir,
        )
    except ManifestValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary.model_dump(mode="json"), indent=2))
    else:
        print(f"Manifest: {summary.manifest_path}")
        for result in summary.results:
            doc_label = result.document_id or "<invalid>"
            hash_preview = f"{result.content_hash[:12]}..." if result.content_hash else "n/a"
            print(
                f"  - {doc_label:8s} | {result.outcome.value:14s} | "
                f"sections={result.sections_extracted:<2d} | sha256={hash_preview}"
            )
            for warning in result.warnings:
                print(f"      WARNING: {warning}")
            if result.error_message:
                print(f"      ERROR: {result.error_message}")

        print(
            "Summary: "
            f"discovered={summary.discovered}, "
            f"processed={summary.processed}, "
            f"ingested={summary.ingested}, "
            f"unchanged={summary.unchanged}, "
            f"source_changed={summary.source_changed}, "
            f"failed={summary.failed}, "
            f"sections_extracted={summary.total_sections_extracted}"
        )

    return 1 if summary.has_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

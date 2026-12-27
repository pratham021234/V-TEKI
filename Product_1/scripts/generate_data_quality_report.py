"""CLI script to compute and save a structured raw-data quality report (read-only).

Usage:
    python scripts/generate_data_quality_report.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.data_quality_service import generate_data_quality_report


def main() -> None:
    report = generate_data_quality_report(BASE_DIR / "data" / "raw")
    out_path = BASE_DIR / "evidence" / "data-quality-report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Data quality report written to {out_path}")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()

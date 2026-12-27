"""Prompt 02 comprehensive tests: synthetic data generation, manifest, privacy, and data quality reporting."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from app.services.data_quality_service import generate_data_quality_report
from app.services.validation_service import validate_transaction_row
from scripts.generate_data import generate_dataset


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_same_seed_produces_identical_datasets(tmp_path: Path):
    d1, d2 = tmp_path / "run1", tmp_path / "run2"
    m1 = generate_dataset(seed=42, out_dir=d1)
    m2 = generate_dataset(seed=42, out_dir=d2)
    h1 = {k: v["sha256"] for k, v in m1["files"].items()}
    h2 = {k: v["sha256"] for k, v in m2["files"].items()}
    assert h1 == h2


def test_different_seeds_produce_different_datasets(tmp_path: Path):
    d1, d2 = tmp_path / "seed42", tmp_path / "seed99"
    m1 = generate_dataset(seed=42, out_dir=d1)
    m2 = generate_dataset(seed=99, out_dir=d2)
    assert m1["files"]["transactions.csv"]["sha256"] != m2["files"]["transactions.csv"]["sha256"]
    assert m1["files"]["login_events.csv"]["sha256"] != m2["files"]["login_events.csv"]["sha256"]


def test_manifest_matches_actual_csv_counts_and_required_fields(tmp_path: Path):
    out = tmp_path / "raw"
    manifest = generate_dataset(seed=42, out_dir=out)
    assert manifest["dataset_version"] == "1.0.0"
    assert manifest["seed"] == 42
    assert manifest["event_period"]["start"] == "2026-09-01T00:00:00Z"
    assert manifest["event_period"]["end"] == "2026-10-31T23:59:59Z"
    assert manifest["review_period"]["start"] == "2026-11-01T00:00:00Z"

    for fname, meta in manifest["files"].items():
        actual_rows = len(_read_csv(out / fname))
        assert meta["actual_record_count"] == actual_rows
        assert meta["row_count"] == actual_rows
        assert meta["expected_record_count"] > 0
        assert meta["primary_key"]
        assert meta["file_path"]
        assert meta["date_range"]["start"] <= meta["date_range"]["end"]
        assert isinstance(meta["injected_issues"], list)


def test_no_real_personal_information_present(tmp_path: Path):
    out = tmp_path / "raw"
    generate_dataset(seed=42, out_dir=out)
    customers = _read_csv(out / "customers.csv")
    for row in customers:
        if row["email"]:
            assert row["email"].endswith("@example.test")
        if row["phone"]:
            assert row["phone"].startswith("+6281100") or row["phone"].startswith("+6289900")
        assert "Synthetic" in row["full_name"] or "Missing" in row["full_name"] or "Bad Date" in row["full_name"]


def test_expected_sizes_and_valid_relationships_majority(tmp_path: Path):
    out = tmp_path / "raw"
    generate_dataset(seed=42, out_dir=out)
    report = generate_data_quality_report(out)

    assert report["datasets"]["customers"]["valid_clean"] + report["datasets"]["customers"]["normalized"] == 300
    assert report["datasets"]["devices"]["valid_clean"] + report["datasets"]["devices"]["normalized"] == 450
    assert report["datasets"]["login_events"]["valid_clean"] + report["datasets"]["login_events"]["normalized"] == 3000
    assert report["datasets"]["transactions"]["valid_clean"] + report["datasets"]["transactions"]["normalized"] == 2500
    assert report["datasets"]["reviewed_outcomes"]["valid_clean"] + report["datasets"]["reviewed_outcomes"]["normalized"] == 40
    assert report["datasets"]["login_events"]["duplicates"] == 45
    assert report["datasets"]["transactions"]["duplicates"] == 40
    assert report["summary"]["missing_identifier_count"] >= 35
    assert report["summary"]["invalid_timestamp_count"] >= 20
    assert report["summary"]["invalid_relationship_count"] >= 25
    assert report["summary"]["normalized"] >= 100
    assert report["summary"]["overall_quality_score"] >= 90.0

    # Verify transparent formula strictly matches computed score
    s = report["summary"]
    expected_score = round(100.0 * (s["valid_clean"] + s["normalized"]) / s["total_received"], 2)
    assert s["overall_quality_score"] == expected_score


def test_invalid_currency_rejected():
    res = validate_transaction_row(
        {
            "transaction_id": "TXN-CUR",
            "customer_id": "CUST-1",
            "device_id": "DEV-1",
            "transaction_timestamp": "2026-10-10T10:00:00Z",
            "transaction_type": "top_up",
            "amount": "50000",
            "currency": "12$",
            "status": "successful",
            "merchant_id": "MER-1",
        },
        {"CUST-1"},
        {"DEV-1"},
    )
    assert res.valid is False
    assert res.reason_code == "INVALID_CURRENCY"


def test_cli_safe_overwrite_refuses_without_flag(tmp_path: Path):
    out = tmp_path / "raw"
    script = Path(__file__).resolve().parent.parent.parent / "scripts" / "generate_data.py"
    r1 = subprocess.run([sys.executable, str(script), "--seed", "42", "--output-dir", str(out)], capture_output=True, text=True)
    assert r1.returncode == 0
    r2 = subprocess.run([sys.executable, str(script), "--seed", "42", "--output-dir", str(out)], capture_output=True, text=True)
    assert r2.returncode == 1
    assert "--overwrite" in r2.stdout
    r3 = subprocess.run([sys.executable, str(script), "--seed", "42", "--output-dir", str(out), "--overwrite"], capture_output=True, text=True)
    assert r3.returncode == 0
    assert json.loads((out / "dataset_manifest.json").read_text(encoding="utf-8"))["dataset_version"] == "1.0.0"

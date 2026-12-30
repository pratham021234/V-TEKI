"""Tests for synthetic data generation, source registry, policies, and path security."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from app.core.config import BASE_DIR, get_settings
from app.core.exceptions import SecurityError
from app.core.security import resolve_safe_data_path
from app.services.config_loader import load_policies, load_source_registry
from scripts.generate_data import DEFAULT_SEED, generate_all_datasets

EXPECTED_SCHEMA: dict[str, list[str]] = {
    "customers.csv": [
        "customer_id",
        "customer_name",
        "email_address",
        "phone_number",
        "city",
        "registration_date",
        "field_01",
    ],
    "employees.csv": [
        "employee_id",
        "employee_name",
        "work_email",
        "national_id",
        "salary",
        "department",
        "employment_status",
    ],
    "orders.csv": [
        "order_number",
        "customer_id",
        "total_amount",
        "shipping_address",
        "payment_reference",
        "order_date",
        "payment_status",
    ],
    "application_logs.csv": [
        "log_id",
        "event_type",
        "event_details",
        "metadata",
        "field_02",
        "created_at",
    ],
}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def test_synthetic_data_generation_and_reproducibility(tmp_path: Path) -> None:
    """Generator creates all 4 datasets deterministically with identical bytes."""
    run_a = tmp_path / "run_a"
    run_b = tmp_path / "run_b"

    counts_a = generate_all_datasets(run_a, seed=DEFAULT_SEED, row_count=100)
    counts_b = generate_all_datasets(run_b, seed=DEFAULT_SEED, row_count=100)

    assert counts_a == counts_b
    assert set(counts_a.keys()) == set(EXPECTED_SCHEMA.keys())
    for filename, expected_columns in EXPECTED_SCHEMA.items():
        path_a = run_a / filename
        path_b = run_b / filename
        assert path_a.is_file()
        assert path_a.read_bytes() == path_b.read_bytes()

        columns, rows = _read_csv_rows(path_a)
        assert columns == expected_columns
        assert len(rows) == 100


def test_workspace_datasets_exist_with_required_columns_and_patterns() -> None:
    """Generated data/ CSVs contain expected schemas, nulls, duplicates, and edge cases."""
    data_dir = get_settings().data_dir
    for filename, expected_columns in EXPECTED_SCHEMA.items():
        path = data_dir / filename
        assert path.is_file(), f"Missing dataset: {path}"
        columns, rows = _read_csv_rows(path)
        assert columns == expected_columns
        assert 90 <= len(rows) <= 120

    # Customers: nulls, duplicates, and uninformative field_01.
    _, customers = _read_csv_rows(data_dir / "customers.csv")
    emails = [row["email_address"] for row in customers if row["email_address"]]
    assert len(emails) < len(customers)  # nulls present
    assert len(set(emails)) < len(emails)  # duplicates present
    assert any(row["field_01"] == "" for row in customers)

    # Employees: fictional national IDs and nulls.
    _, employees = _read_csv_rows(data_dir / "employees.csv")
    nids = [row["national_id"] for row in employees if row["national_id"]]
    assert len(nids) < len(employees)
    assert all(len(nid) == 16 and nid.isdigit() for nid in nids)

    # Orders: 16-digit numeric order numbers distinct from fictional national ID prefix.
    _, orders = _read_csv_rows(data_dir / "orders.csv")
    order_numbers = [row["order_number"] for row in orders]
    assert all(len(num) == 16 and num.isdigit() for num in order_numbers)
    assert all(not num.startswith("9900") for num in order_numbers)

    # Application logs: partial emails in free text (some with, some without).
    _, logs = _read_csv_rows(data_dir / "application_logs.csv")
    details_with_email = [row["event_details"] for row in logs if EMAIL_RE.search(row["event_details"])]
    assert 0 < len(details_with_email) < len(logs)


def test_no_real_personal_identifiers_in_generated_data() -> None:
    """All emails, phones, and national IDs use reserved fictional patterns."""
    data_dir = get_settings().data_dir
    all_emails: list[str] = []
    for filename in EXPECTED_SCHEMA:
        _, rows = _read_csv_rows(data_dir / filename)
        for row in rows:
            for value in row.values():
                all_emails.extend(EMAIL_RE.findall(value))

    assert all_emails, "Expected synthetic emails to be present."
    for email in all_emails:
        domain = email.rsplit("@", 1)[1].lower()
        assert domain == "example.test" or domain.endswith(".example.test"), (
            f"Non-reserved email domain detected: {domain}"
        )

    _, customers = _read_csv_rows(data_dir / "customers.csv")
    for row in customers:
        if row["phone_number"]:
            assert "-555-01" in row["phone_number"], "Phone must use reserved 555-01xx block."

    _, employees = _read_csv_rows(data_dir / "employees.csv")
    for row in employees:
        if row["national_id"]:
            assert row["national_id"].startswith("9900"), (
                "Synthetic national_id must use fictional 9900 prefix."
            )


def test_source_registry_validation_and_missing_metadata_preserved() -> None:
    """sources.json validates cleanly and keeps missing metadata genuinely None."""
    entries = load_source_registry()
    assert len(entries) == 4
    by_name = {entry.source_name: entry for entry in entries}

    assert set(by_name.keys()) == {
        "Customer CRM",
        "HR Records",
        "E-Commerce Orders",
        "Application Logs",
    }
    # Deliberately missing metadata must remain None.
    assert by_name["HR Records"].owner is None
    assert by_name["Application Logs"].description is None
    assert by_name["Application Logs"].business_purpose is None
    # Complete metadata sources remain populated.
    assert by_name["Customer CRM"].owner is not None
    assert by_name["E-Commerce Orders"].owner is not None


def test_policy_yaml_loading_and_required_policies() -> None:
    """policies.yaml defines POL-001..POL-005 with all required attributes."""
    config = load_policies()
    assert config.policy_version == "1.0"
    ids = {policy.id for policy in config.policies}
    assert {"POL-001", "POL-002", "POL-003", "POL-004", "POL-005"}.issubset(ids)
    for policy in config.policies:
        assert policy.name
        assert policy.description
        assert policy.condition
        assert policy.severity in {"low", "medium", "high", "critical"}
        assert policy.recommendation
        assert isinstance(policy.enabled, bool)


def test_reject_paths_outside_approved_data_directory(tmp_path: Path) -> None:
    """File security helper rejects traversal, external paths, bad extensions, and missing files."""
    approved = tmp_path / "data"
    approved.mkdir()
    valid_csv = approved / "valid.csv"
    valid_csv.write_text("id,name\n1,test\n", encoding="utf-8")

    bad_txt = approved / "notes.txt"
    bad_txt.write_text("not csv", encoding="utf-8")

    sibling = tmp_path / "data_evil"
    sibling.mkdir()
    sibling_csv = sibling / "evil.csv"
    sibling_csv.write_text("id\n1\n", encoding="utf-8")

    # Valid inside approved dir resolves correctly.
    assert resolve_safe_data_path("valid.csv", allowed_dir=approved) == valid_csv.resolve()
    assert resolve_safe_data_path(valid_csv, allowed_dir=approved) == valid_csv.resolve()

    # Path traversal and external paths must raise SecurityError.
    for rejected in (
        "../data_evil/evil.csv",
        str(sibling_csv),
        str(BASE_DIR / "README.md"),
        "valid.csv\x00.csv",
        "",
        "C:\\Windows\\System32\\drivers\\etc\\hosts",
    ):
        with pytest.raises(SecurityError):
            resolve_safe_data_path(rejected, allowed_dir=approved)

    # Disallowed extension rejected.
    with pytest.raises(SecurityError) as ext_exc:
        resolve_safe_data_path("notes.txt", allowed_dir=approved)
    assert ext_exc.value.error_code == "unsupported_file_type"

    # Missing file rejected when must_exist=True.
    with pytest.raises(SecurityError) as missing_exc:
        resolve_safe_data_path("missing.csv", allowed_dir=approved)
    assert missing_exc.value.error_code == "data_file_not_found"


def test_source_registry_rejects_path_traversal(tmp_path: Path) -> None:
    """Registry loader rejects source entries pointing outside the data directory."""
    approved = tmp_path / "data"
    approved.mkdir()
    registry = tmp_path / "bad_sources.json"
    registry.write_text(
        json.dumps(
            [
                {
                    "source_id": "SRC-BAD",
                    "source_name": "Escape Attempt",
                    "source_type": "CSV",
                    "file_path": "../secret.csv",
                    "owner": None,
                    "description": None,
                    "access_level": "internal",
                    "business_purpose": None,
                }
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(SecurityError) as exc_info:
        load_source_registry(registry, allowed_dir=approved)
    assert exc_info.value.error_code == "path_outside_data_dir"

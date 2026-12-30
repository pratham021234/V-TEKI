"""Integration tests for scan orchestration, history, failure handling, and privacy leakage."""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, get_settings
from app.core.exceptions import DataSentinelError
from app.database.connection import get_db
from app.main import app
from app.models import AuditLog, ColumnProfile, ScanRun, SourceColumn
from app.schemas.source import SourceCreateRequest
from app.services.scan_service import run_source_scan
from app.services.source_registry import register_source


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient using an isolated in-memory database session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_full_scan_flow_for_all_four_synthetic_sources(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Register and scan all four synthetic datasets; verify persisted results."""
    specs = [
        ("Customer CRM", "data/customers.csv", "Customer Operations", "all_staff", 7),
        ("HR Records", "data/employees.csv", None, "all_staff", 7),
        ("E-Commerce Orders", "data/orders.csv", "Commerce Operations", "internal", 7),
        ("Application Logs", "data/application_logs.csv", "Platform Engineering", "internal", 6),
    ]

    for name, path, owner, access_level, expected_cols in specs:
        reg = api_client.post(
            "/api/sources",
            json={
                "source_name": name,
                "source_type": "CSV",
                "file_path": path,
                "owner": owner,
                "access_level": access_level,
            },
        )
        assert reg.status_code == 201
        source_id = reg.json()["source_id"]

        scan = api_client.post(f"/api/sources/{source_id}/scan")
        assert scan.status_code == 200
        scan_body = scan.json()
        assert scan_body["status"] == "COMPLETED"
        assert scan_body["rows_processed"] == 100
        assert scan_body["columns_discovered"] == expected_cols
        assert scan_body["file_hash"] and len(scan_body["file_hash"]) == 64

        profile = api_client.get(f"/api/sources/{source_id}/profile")
        assert profile.status_code == 200
        prof_body = profile.json()
        assert prof_body["scan_id"] == scan_body["scan_id"]
        assert prof_body["column_count"] == expected_cols
        assert len(prof_body["columns"]) == expected_cols

        single_scan = api_client.get(f"/api/scans/{scan_body['scan_id']}")
        assert single_scan.status_code == 200
        assert single_scan.json()["status"] == "COMPLETED"

    assert len(db_session.scalars(select(SourceColumn)).all()) == 27
    assert len(db_session.scalars(select(ColumnProfile)).all()) == 27


def test_repeat_scan_preserves_history_without_duplicate_columns_or_current_profiles(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Repeated scans increment scan_version, keep history, and return unique current columns."""
    reg = api_client.post(
        "/api/sources",
        json={
            "source_name": "Orders",
            "source_type": "CSV",
            "file_path": "data/orders.csv",
            "access_level": "internal",
        },
    )
    source_id = reg.json()["source_id"]

    first_scan = api_client.post(f"/api/sources/{source_id}/scan").json()
    second_scan = api_client.post(f"/api/sources/{source_id}/scan").json()

    assert first_scan["scan_version"] == 1
    assert second_scan["scan_version"] == 2
    assert first_scan["scan_id"] != second_scan["scan_id"]

    # SourceColumn records are not duplicated across repeated scans.
    cols = db_session.scalars(
        select(SourceColumn).where(SourceColumn.source_id == source_id)
    ).all()
    assert len(cols) == 7

    # Current profile endpoint returns latest scan only (7 columns, no duplicates).
    profile = api_client.get(f"/api/sources/{source_id}/profile").json()
    assert profile["scan_id"] == second_scan["scan_id"]
    assert profile["scan_version"] == 2
    col_names = [c["column_name"] for c in profile["columns"]]
    assert len(col_names) == 7
    assert len(set(col_names)) == 7

    # Scan history contains both runs newest first.
    history = api_client.get(f"/api/sources/{source_id}/scans").json()
    assert [h["scan_version"] for h in history] == [2, 1]


def test_failed_scan_recorded_safely_without_leaking_raw_csv_values(
    db_session: Session,
    tmp_path: Path,
) -> None:
    """Malformed CSV records FAILED status with safe error category and no raw values."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    bad_csv = data_dir / "broken.csv"
    secret_email = "leak.check.999@example.test"
    bad_csv.write_text(
        f"id,email\n1,{secret_email}\n2,{secret_email},extra_column\n",
        encoding="utf-8",
    )

    source = register_source(
        db_session,
        SourceCreateRequest(
            source_name="Broken Source",
            source_type="CSV",
            file_path="broken.csv",
            access_level="internal",
        ),
        allowed_dir=data_dir,
    )

    with pytest.raises(DataSentinelError) as exc_info:
        run_source_scan(db_session, source.source_id, allowed_dir=data_dir)
    assert exc_info.value.status_code == 422
    assert secret_email not in exc_info.value.message

    db_session.refresh(source)
    assert source.scan_status == "FAILED"

    scans = db_session.scalars(
        select(ScanRun).where(ScanRun.source_id == source.source_id)
    ).all()
    assert len(scans) == 1
    assert scans[0].status == "FAILED"
    assert scans[0].error_message == "MALFORMED_CSV"
    assert secret_email not in (scans[0].error_message or "")

    audits = db_session.scalars(
        select(AuditLog).where(AuditLog.source_id == source.source_id)
    ).all()
    assert any(a.action == "SCAN_FAILED" for a in audits)
    assert secret_email not in json.dumps([a.details for a in audits])


def test_unknown_source_and_scan_ids_return_404(api_client: TestClient) -> None:
    """Scan/profile endpoints return 404 for unknown source/scan IDs."""
    assert api_client.post("/api/sources/SRC-MISSING/scan").status_code == 404
    assert api_client.get("/api/sources/SRC-MISSING/profile").status_code == 404
    assert api_client.get("/api/sources/SRC-MISSING/scans").status_code == 404
    assert api_client.get("/api/scans/SCAN-MISSING").status_code == 404


def test_privacy_leakage_across_apis_and_persisted_profiles(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Known synthetic sensitive values never appear in API responses or stored rows."""
    data_dir = get_settings().data_dir
    sensitive_samples: set[str] = set()
    dataset_specs = [
        ("customers.csv", ("email_address", "phone_number", "customer_name")),
        ("employees.csv", ("work_email", "national_id", "employee_name")),
        ("orders.csv", ("shipping_address", "order_number")),
    ]
    for filename, cols in dataset_specs:
        with (data_dir / filename).open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for col in cols:
                    val = row[col].strip()
                    if val:
                        sensitive_samples.add(val)

    assert len(sensitive_samples) > 100

    all_serialized_outputs: list[str] = []
    for filename, source_name in [
        ("customers.csv", "CRM Privacy Check"),
        ("employees.csv", "HR Privacy Check"),
        ("orders.csv", "Orders Privacy Check"),
        ("application_logs.csv", "Logs Privacy Check"),
    ]:
        reg = api_client.post(
            "/api/sources",
            json={
                "source_name": source_name,
                "source_type": "CSV",
                "file_path": f"data/{filename}",
                "access_level": "internal",
            },
        )
        assert reg.status_code == 201
        source_body = reg.json()
        source_id = source_body["source_id"]
        all_serialized_outputs.append(json.dumps(source_body))
        assert str(BASE_DIR).lower() not in source_body["file_path"].lower()

        scan_resp = api_client.post(f"/api/sources/{source_id}/scan")
        assert scan_resp.status_code == 200
        all_serialized_outputs.append(json.dumps(scan_resp.json()))

        profile_resp = api_client.get(f"/api/sources/{source_id}/profile")
        assert profile_resp.status_code == 200
        all_serialized_outputs.append(json.dumps(profile_resp.json()))

        scans_resp = api_client.get(f"/api/sources/{source_id}/scans")
        assert scans_resp.status_code == 200
        all_serialized_outputs.append(json.dumps(scans_resp.json()))

    # Also inspect raw persisted ColumnProfile and AuditLog database records.
    persisted_profiles = db_session.scalars(select(ColumnProfile)).all()
    all_serialized_outputs.append(
        json.dumps([p.format_distribution for p in persisted_profiles])
    )
    persisted_audits = db_session.scalars(select(AuditLog)).all()
    all_serialized_outputs.append(
        json.dumps([a.details for a in persisted_audits])
    )

    combined = "\n".join(all_serialized_outputs)
    leaked = [sample for sample in sensitive_samples if sample in combined]
    assert leaked == [], f"Sensitive synthetic values leaked into outputs: {len(leaked)}"


def test_openapi_exposes_all_expected_routes(api_client: TestClient) -> None:
    """FastAPI OpenAPI specification lists all health, source, and scan routes."""
    schema = api_client.get("/openapi.json").json()
    paths = set(schema["paths"].keys())
    expected = {
        "/health",
        "/api/sources",
        "/api/sources/{source_id}",
        "/api/sources/{source_id}/scan",
        "/api/sources/{source_id}/profile",
        "/api/sources/{source_id}/scans",
        "/api/scans/{scan_id}",
    }
    assert expected.issubset(paths)

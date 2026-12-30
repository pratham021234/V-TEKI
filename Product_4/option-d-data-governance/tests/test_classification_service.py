"""Integration tests for classification persistence, APIs, rescans, and privacy."""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import get_db
from app.main import app
from app.models import (
    AuditLog,
    Classification,
    PolicyFinding,
    PolicyRule,
    Review,
    SourceColumn,
)
from app.schemas.source import SourceCreateRequest
from app.services.classification_service import classify_source
from app.services.config_loader import load_source_registry
from app.services.scan_service import run_source_scan
from app.services.source_registry import register_source


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to an isolated in-memory SQLite session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _register_and_scan_all(api_client: TestClient) -> dict[str, str]:
    ids_by_name: dict[str, str] = {}
    for entry in load_source_registry():
        reg = api_client.post(
            "/api/sources",
            json={
                "source_name": entry.source_name,
                "source_type": entry.source_type,
                "file_path": entry.file_path,
                "owner": entry.owner,
                "description": entry.description,
                "access_level": entry.access_level,
                "business_purpose": entry.business_purpose,
            },
        )
        assert reg.status_code == 201
        source_id = reg.json()["source_id"]
        scan = api_client.post(f"/api/sources/{source_id}/scan")
        assert scan.status_code == 200
        ids_by_name[entry.source_name] = source_id
    return ids_by_name


def test_classify_all_four_synthetic_sources_expected_outcomes(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Classifying all four synthetic sources produces expected categories and sensitivities."""
    ids = _register_and_scan_all(api_client)
    results: dict[str, dict[str, dict]] = {}

    for name, source_id in ids.items():
        resp = api_client.post(f"/api/sources/{source_id}/classify")
        assert resp.status_code == 200
        body = resp.json()
        assert body["source_id"] == source_id
        assert body["total_columns_evaluated"] == len(body["classifications"])
        assert (
            body["classified_columns"] + body["unknown_columns"]
            == body["total_columns_evaluated"]
        )
        assert sum(body["counts_by_category"].values()) == body["total_columns_evaluated"]
        assert sum(body["counts_by_sensitivity"].values()) == body["total_columns_evaluated"]
        assert "not statistically calibrated" in body["confidence_note"].lower()
        results[name] = {c["column_name"]: c for c in body["classifications"]}

    # Customer CRM
    crm = results["Customer CRM"]
    assert crm["email_address"]["detected_type"] == "EMAIL"
    assert crm["email_address"]["sensitivity_level"] == "CONFIDENTIAL"
    assert crm["phone_number"]["detected_type"] == "PHONE"
    assert crm["phone_number"]["sensitivity_level"] == "CONFIDENTIAL"
    assert crm["customer_name"]["detected_type"] == "PERSON_NAME"
    assert crm["customer_id"]["detected_type"] == "INTERNAL_IDENTIFIER"
    assert crm["city"]["detected_type"] == "ORGANIZATIONAL_DATA"
    assert crm["field_01"]["detected_type"] == "UNKNOWN"
    assert crm["field_01"]["requires_review"] is True

    # HR Records
    hr = results["HR Records"]
    assert hr["national_id"]["detected_type"] == "NATIONAL_ID"
    assert hr["national_id"]["sensitivity_level"] == "RESTRICTED"
    assert hr["work_email"]["detected_type"] == "EMAIL"
    assert hr["employee_name"]["detected_type"] == "PERSON_NAME"
    assert hr["salary"]["detected_type"] == "FINANCIAL_DATA"
    assert hr["salary"]["sensitivity_level"] == "CONFIDENTIAL"
    assert hr["department"]["detected_type"] == "ORGANIZATIONAL_DATA"

    # E-Commerce Orders
    orders = results["E-Commerce Orders"]
    assert orders["order_number"]["detected_type"] == "INTERNAL_IDENTIFIER"
    assert orders["order_number"]["detected_type"] != "NATIONAL_ID"
    assert orders["order_number"]["sensitivity_level"] == "INTERNAL"
    assert orders["shipping_address"]["detected_type"] == "ADDRESS"
    assert orders["shipping_address"]["sensitivity_level"] == "CONFIDENTIAL"
    assert orders["payment_reference"]["detected_type"] == "INTERNAL_IDENTIFIER"

    # Application Logs
    logs = results["Application Logs"]
    assert logs["event_details"]["detected_type"] == "FREE_TEXT_PII"
    assert logs["event_details"]["requires_review"] is True
    assert logs["metadata"]["detected_type"] == "FREE_TEXT_PII"
    assert logs["metadata"]["requires_review"] is True
    assert logs["field_02"]["detected_type"] == "UNKNOWN"
    assert logs["field_02"]["requires_review"] is True

    # Verify read endpoints return persisted classifications.
    all_resp = api_client.get("/api/classifications")
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 27

    sample_id = crm["email_address"]["classification_id"]
    single_resp = api_client.get(f"/api/classifications/{sample_id}")
    assert single_resp.status_code == 200
    assert single_resp.json()["classification_id"] == sample_id

    persisted_count = len(db_session.scalars(select(Classification)).all())
    assert persisted_count == 27


def test_repeat_classification_and_rescan_do_not_duplicate_active_records(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Re-running classification and rescanning preserves uniqueness of active records."""
    reg = api_client.post(
        "/api/sources",
        json={
            "source_name": "HR Records",
            "source_type": "CSV",
            "file_path": "data/employees.csv",
            "access_level": "all_staff",
        },
    )
    source_id = reg.json()["source_id"]
    assert api_client.post(f"/api/sources/{source_id}/scan").status_code == 200

    first = api_client.post(f"/api/sources/{source_id}/classify").json()
    second = api_client.post(f"/api/sources/{source_id}/classify").json()
    assert len(db_session.scalars(select(Classification)).all()) == 7
    assert (
        [c["classification_id"] for c in first["classifications"]]
        == [c["classification_id"] for c in second["classifications"]]
    )

    # Rescanning and classifying again reconciles unreviewed active rows cleanly.
    assert api_client.post(f"/api/sources/{source_id}/scan").status_code == 200
    third = api_client.post(f"/api/sources/{source_id}/classify").json()
    assert third["total_columns_evaluated"] == 7
    assert len(db_session.scalars(select(Classification)).all()) == 7


def test_rescan_preserves_reviewed_classification_and_deactivates_removed_column(
    db_session: Session,
    tmp_path: Path,
) -> None:
    """Reviewed history is preserved across rescans; removed columns become inactive."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    csv_path = data_dir / "evolving.csv"
    csv_path.write_text(
        "employee_id,national_id,legacy_note\nEMP-1,9900202601010001,ok\n",
        encoding="utf-8",
    )

    source = register_source(
        db_session,
        SourceCreateRequest(
            source_name="HR Evolving",
            source_type="CSV",
            file_path="evolving.csv",
            access_level="all_staff",
        ),
        allowed_dir=data_dir,
    )
    run_source_scan(db_session, source.source_id, allowed_dir=data_dir)
    first_summary = classify_source(db_session, source.source_id)
    nid_cls_id = next(
        c.classification_id
        for c in first_summary.classifications
        if c.column_name == "national_id"
    )
    nid_col = db_session.scalar(
        select(SourceColumn).where(
            SourceColumn.source_id == source.source_id,
            SourceColumn.column_name == "national_id",
        )
    )
    assert nid_col is not None

    # Attach a PolicyRule -> PolicyFinding -> Review to simulate prior human review.
    db_session.add(
        PolicyRule(
            policy_id="POL-TEST",
            name="Test rule",
            description="Test",
            condition={"scope": "column"},
            severity="high",
            recommendation="Restrict",
            enabled=True,
        )
    )
    db_session.flush()
    db_session.add(
        PolicyFinding(
            finding_id="FND-TEST-1",
            source_id=source.source_id,
            column_id=nid_col.column_id,
            classification_id=nid_cls_id,
            policy_id="POL-TEST",
            column_scope="national_id",
            severity="high",
            title="Restricted column",
            description="Test finding",
            recommendation="Restrict",
            status="CONFIRMED",
            is_active=True,
        )
    )
    db_session.flush()
    db_session.add(
        Review(
            review_id="REV-TEST-1",
            finding_id="FND-TEST-1",
            reviewer="analyst_01",
            decision="CONFIRMED",
            previous_status="OPEN",
            new_status="CONFIRMED",
            comment="Verified synthetic ID.",
        )
    )
    db_session.commit()

    # Evolve CSV by removing legacy_note and rescanning.
    csv_path.write_text(
        "employee_id,national_id\nEMP-1,9900202601010001\n",
        encoding="utf-8",
    )
    run_source_scan(db_session, source.source_id, allowed_dir=data_dir)
    second_summary = classify_source(db_session, source.source_id)
    assert second_summary.total_columns_evaluated == 2

    # Reviewed old classification must still exist (marked inactive), and new active one created.
    old_nid = db_session.get(Classification, nid_cls_id)
    assert old_nid is not None
    assert old_nid.evidence["is_active"] is False

    # Removed column classification must be inactive.
    legacy_cls = db_session.scalar(
        select(Classification)
        .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
        .where(
            SourceColumn.source_id == source.source_id,
            SourceColumn.column_name == "legacy_note",
        )
    )
    assert legacy_cls is not None
    assert legacy_cls.evidence["is_active"] is False
    assert legacy_cls.evidence["stale_reason"] == "COLUMN_NOT_IN_LATEST_SCAN"


def test_missing_source_and_missing_scan_error_handling(api_client: TestClient) -> None:
    """Missing source returns 404; unscanned source returns 409; unknown cls returns 404."""
    assert api_client.post("/api/sources/SRC-NOPE/classify").status_code == 404
    assert api_client.get("/api/sources/SRC-NOPE/classifications").status_code == 404
    assert api_client.get("/api/classifications/CLS-NOPE").status_code == 404

    reg = api_client.post(
        "/api/sources",
        json={
            "source_name": "Unscanned",
            "source_type": "CSV",
            "file_path": "data/customers.csv",
            "access_level": "internal",
        },
    )
    source_id = reg.json()["source_id"]
    unscanned_resp = api_client.post(f"/api/sources/{source_id}/classify")
    assert unscanned_resp.status_code == 409


def test_no_raw_pii_leakage_in_classifications_evidence_or_audit(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """No synthetic raw PII value appears in classification responses, DB rows, or audit logs."""
    data_dir = get_settings().data_dir
    raw_sensitive: set[str] = set()
    for filename, cols in [
        ("customers.csv", ("email_address", "phone_number", "customer_name")),
        ("employees.csv", ("work_email", "national_id", "employee_name", "salary")),
        ("orders.csv", ("shipping_address", "order_number")),
    ]:
        with (data_dir / filename).open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for col in cols:
                    val = row[col].strip()
                    # Avoid short generic numbers colliding with counts; focus on realistic sensitive values.
                    if val and len(val) >= 6:
                        raw_sensitive.add(val)

    ids = _register_and_scan_all(api_client)
    blobs: list[str] = []
    for source_id in ids.values():
        blobs.append(json.dumps(api_client.post(f"/api/sources/{source_id}/classify").json()))
        blobs.append(json.dumps(api_client.get(f"/api/sources/{source_id}/classifications").json()))
    blobs.append(json.dumps(api_client.get("/api/classifications").json()))

    for cls_row in db_session.scalars(select(Classification)).all():
        blobs.append(json.dumps(cls_row.evidence))
        blobs.append(cls_row.rationale)
    for audit_row in db_session.scalars(select(AuditLog)).all():
        blobs.append(json.dumps(audit_row.details))

    combined = "\n".join(blobs)
    leaked = [val for val in raw_sensitive if val in combined]
    assert leaked == [], f"Sensitive values leaked into classification outputs: {len(leaked)}"


def test_openapi_includes_classification_routes(api_client: TestClient) -> None:
    """OpenAPI spec documents all classification endpoints."""
    paths = set(api_client.get("/openapi.json").json()["paths"].keys())
    assert {
        "/api/sources/{source_id}/classify",
        "/api/sources/{source_id}/classifications",
        "/api/classifications",
        "/api/classifications/{classification_id}",
    }.issubset(paths)

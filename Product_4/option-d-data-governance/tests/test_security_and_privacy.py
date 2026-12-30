"""Additional security, privacy, and zero-raw-sample-persistence tests for DataSentinel."""

from __future__ import annotations

import csv
import json
import logging
import re
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import SecurityError
from app.core.logging_config import SensitiveDataFilter, configure_logging
from app.core.security import resolve_safe_data_path
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.main import app
from app.models import AuditLog
from app.services.config_loader import load_source_registry

_EMBEDDED_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")


def _collect_all_synthetic_sensitive_samples(data_dir: Path) -> set[str]:
    """Collect raw sensitive values from all four CSVs, including embedded log emails."""
    samples: set[str] = set()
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
                    if val and len(val) >= 6:
                        samples.add(val)

    # Also capture emails embedded inside free-text/semi-structured application_logs.csv columns.
    with (data_dir / "application_logs.csv").open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for col in ("event_details", "metadata"):
                for match in _EMBEDDED_EMAIL_RE.findall(row.get(col, "")):
                    samples.add(match)

    return samples


def test_zero_raw_sample_persistence_in_sqlite_db_apis_and_logs(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Full pipeline persists zero raw sensitive values in SQLite bytes, APIs, or logs."""
    db_file = tmp_path / "privacy_audit.db"
    engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def _override_get_db() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    configure_logging("DEBUG")
    caplog.set_level(logging.DEBUG)
    app.dependency_overrides[get_db] = _override_get_db

    api_payloads: list[str] = []
    try:
        with TestClient(app) as client:
            for entry in load_source_registry():
                reg = client.post(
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
                sid = reg.json()["source_id"]
                api_payloads.append(reg.text)

                scan_resp = client.post(f"/api/sources/{sid}/scan")
                assert scan_resp.status_code == 200
                api_payloads.append(scan_resp.text)

                api_payloads.append(client.get(f"/api/sources/{sid}/profile").text)
                api_payloads.append(client.post(f"/api/sources/{sid}/classify").text)
                api_payloads.append(client.get(f"/api/sources/{sid}/classifications").text)

            eval_resp = client.post("/api/policies/evaluate")
            assert eval_resp.status_code == 200
            api_payloads.append(eval_resp.text)

            findings_resp = client.get("/api/findings")
            assert findings_resp.status_code == 200
            api_payloads.append(findings_resp.text)
            findings = findings_resp.json()
            assert findings

            target = findings[0]
            review_resp = client.post(
                f"/api/findings/{target['finding_id']}/review",
                json={
                    "decision": "CONFIRMED",
                    "reviewer": "privacy_auditor",
                    "comment": "Verified metadata gap.",
                },
            )
            assert review_resp.status_code == 200
            api_payloads.append(review_resp.text)

            rem_resp = client.post(
                f"/api/findings/{target['finding_id']}/remediations",
                json={
                    "action_type": "ASSIGN_OWNER",
                    "assigned_to": "data_governance_team",
                    "description": "Assign accountable owner.",
                    "priority": "high",
                },
            )
            assert rem_resp.status_code == 201
            api_payloads.append(rem_resp.text)

            api_payloads.append(client.get("/api/analytics/governance").text)
            api_payloads.append(client.get("/api/audit-logs?limit=500").text)

        # Dump every row of every table from the file-backed SQLite database.
        all_db_rows: list[str] = []
        inspector = inspect(engine)
        with engine.connect() as conn:
            for table_name in inspector.get_table_names():
                rows = conn.execute(text(f'SELECT * FROM "{table_name}"')).fetchall()
                for row in rows:
                    all_db_rows.append(json.dumps([str(v) for v in row]))
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    raw_db_text = db_file.read_bytes().decode("latin-1", errors="ignore")
    combined_api = "\n".join(api_payloads)
    combined_rows = "\n".join(all_db_rows)
    combined_logs = "\n".join(record.getMessage() for record in caplog.records)

    sensitive_samples = _collect_all_synthetic_sensitive_samples(get_settings().data_dir)
    assert len(sensitive_samples) >= 300

    assert [s for s in sensitive_samples if s in raw_db_text] == []
    assert [s for s in sensitive_samples if s in combined_rows] == []
    assert [s for s in sensitive_samples if s in combined_api] == []
    assert [s for s in sensitive_samples if s in combined_logs] == []


def test_validation_errors_do_not_echo_sensitive_inputs(db_session: Session) -> None:
    """HTTP 422 validation errors omit raw payload values to prevent PII echo leaks."""
    canary_email = "canary.sensitive@example.test"
    canary_nid = "9900123456789012"
    canary_phone = "555-0199-8877"

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/sources",
                json={
                    "source_name": "Invalid Payload",
                    "source_type": "CSV",
                    "file_path": "data/customers.csv",
                    "unexpected_pii": f"{canary_email} {canary_nid} {canary_phone}",
                },
            )
            assert resp.status_code == 422
            assert canary_email not in resp.text
            assert canary_nid not in resp.text
            assert canary_phone not in resp.text
            assert all("input" not in err for err in resp.json().get("metadata", {}).get("errors", []))

            review_resp = client.post(
                "/api/findings/FND-ANY/review",
                json={
                    "decision": f"INVALID_{canary_email}",
                    "reviewer": canary_nid,
                },
            )
            assert review_resp.status_code == 422
            assert canary_email not in review_resp.text
            assert canary_nid not in review_resp.text
    finally:
        app.dependency_overrides.clear()


def test_audit_logs_immutable_via_orm_and_readonly_http(db_session: Session) -> None:
    """AuditLog blocks ORM update/delete and HTTP write methods return 405."""
    entry = AuditLog(
        event_id="AUD-IMMUT-1",
        source_id=None,
        finding_id=None,
        actor="system",
        action="TEST_EVENT",
        entity_type="system",
        entity_id="SYS-1",
        previous_status=None,
        new_status="OK",
        details={"safe": True},
    )
    db_session.add(entry)
    db_session.commit()

    # ORM update must fail.
    entry.action = "TAMPERED"
    with pytest.raises(ValueError, match="append-only"):
        db_session.commit()
    db_session.rollback()

    # ORM delete must fail.
    reloaded = db_session.scalar(select(AuditLog).where(AuditLog.event_id == "AUD-IMMUT-1"))
    assert reloaded is not None
    db_session.delete(reloaded)
    with pytest.raises(ValueError, match="append-only"):
        db_session.commit()
    db_session.rollback()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            assert client.post("/api/audit-logs", json={}).status_code == 405
            assert client.put("/api/audit-logs", json={}).status_code == 405
            assert client.patch("/api/audit-logs", json={}).status_code == 405
            assert client.delete("/api/audit-logs").status_code == 405
    finally:
        app.dependency_overrides.clear()


def test_directory_as_file_and_null_byte_path_rejected(tmp_path: Path) -> None:
    """Directory paths and null bytes cannot bypass data-directory containment."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    nested_dir = data_dir / "subdir.csv"
    nested_dir.mkdir()

    with pytest.raises(SecurityError):
        resolve_safe_data_path(data_dir, allowed_dir=data_dir)
    with pytest.raises(SecurityError):
        resolve_safe_data_path(nested_dir, allowed_dir=data_dir)
    with pytest.raises(SecurityError):
        resolve_safe_data_path("subdir.csv\x00.csv", allowed_dir=data_dir)


def test_configure_logging_attaches_sensitive_data_filter() -> None:
    """configure_logging attaches SensitiveDataFilter on root handlers."""
    configure_logging("INFO")
    root_logger = logging.getLogger()
    assert root_logger.handlers
    assert all(
        any(isinstance(flt, SensitiveDataFilter) for flt in handler.filters)
        for handler in root_logger.handlers
    )

"""Tests for FastAPI startup, health check, SQLite constraints, and safe logging."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging_config import SensitiveDataFilter, redact_sensitive_text
from app.database.connection import check_database_connection
from app.database.init_db import EXPECTED_TABLES, init_database
from app.main import app
from app.models import (
    DataSource,
    PolicyFinding,
    PolicyRule,
    ScanRun,
    SourceColumn,
)


def test_app_startup_and_health_endpoint() -> None:
    """App starts cleanly and /health reports real database connectivity."""
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "DataSentinel"
    assert body["database"]["connected"] is True
    assert body["database"]["dialect"] == "sqlite"
    assert body["database"]["foreign_keys_enabled"] is True
    assert body["database"]["tables_count"] >= len(EXPECTED_TABLES)


def test_database_connectivity_and_expected_tables(test_engine: Engine) -> None:
    """Schema initialization is idempotent and creates all required tables."""
    tables_first = init_database(test_engine)
    tables_second = init_database(test_engine)
    assert tables_first == tables_second
    assert set(EXPECTED_TABLES).issubset(set(tables_first))

    connected, error, tables_count, fk_enabled = check_database_connection(test_engine)
    assert connected is True
    assert error is None
    assert tables_count == len(EXPECTED_TABLES)
    assert fk_enabled is True


def test_sqlite_foreign_key_enforcement(test_engine: Engine, db_session: Session) -> None:
    """SQLite enforces PRAGMA foreign_keys=ON and rejects orphan child rows."""
    with test_engine.connect() as conn:
        pragma_value = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()
    assert pragma_value == 1

    orphan_scan = ScanRun(
        scan_id="SCAN-ORPHAN-1",
        source_id="SRC-DOES-NOT-EXIST",
        scan_version=1,
        status="STARTED",
    )
    db_session.add(orphan_scan)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    orphan_column = SourceColumn(
        column_id="COL-ORPHAN-1",
        source_id="SRC-DOES-NOT-EXIST",
        column_name="email_address",
        ordinal_position=0,
    )
    db_session.add(orphan_column)
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_duplicate_active_policy_finding_rejected(db_session: Session) -> None:
    """Partial unique index blocks duplicate active findings (including source-level)."""
    source = DataSource(
        source_id="SRC-TEST-1",
        source_name="Test Source",
        source_type="CSV",
        file_path="data/test.csv",
        owner=None,
        access_level="internal",
    )
    rule = PolicyRule(
        policy_id="POL-002",
        name="Missing data owner",
        description="Flags missing owner.",
        condition={"scope": "source", "missing_field": "owner"},
        severity="medium",
        recommendation="Assign an owner.",
        enabled=True,
    )
    db_session.add_all([source, rule])
    db_session.commit()

    finding_1 = PolicyFinding(
        finding_id="FND-001",
        source_id=source.source_id,
        column_id=None,
        policy_id=rule.policy_id,
        column_scope="__SOURCE__",
        severity="medium",
        title="Missing data owner",
        description="Source has no owner assigned.",
        recommendation="Assign an owner.",
        status="OPEN",
        is_active=True,
    )
    db_session.add(finding_1)
    db_session.commit()

    duplicate_active = PolicyFinding(
        finding_id="FND-002",
        source_id=source.source_id,
        column_id=None,
        policy_id=rule.policy_id,
        column_scope="__SOURCE__",
        severity="medium",
        title="Missing data owner",
        description="Duplicate active finding.",
        recommendation="Assign an owner.",
        status="OPEN",
        is_active=True,
    )
    db_session.add(duplicate_active)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Once archived/inactive, a subsequent active finding is allowed.
    finding_1.is_active = False
    finding_1.status = "RESOLVED"
    db_session.commit()

    replacement = PolicyFinding(
        finding_id="FND-003",
        source_id=source.source_id,
        column_id=None,
        policy_id=rule.policy_id,
        column_scope="__SOURCE__",
        severity="medium",
        title="Missing data owner",
        description="Re-opened finding after regression.",
        recommendation="Assign an owner.",
        status="OPEN",
        is_active=True,
    )
    db_session.add(replacement)
    db_session.commit()


def test_sensitive_data_log_filter_redacts_pii_patterns() -> None:
    """Logging filter redacts accidental emails, phones, and 16-digit IDs."""
    sample_email = "alex.morgan.1@example.test"
    sample_phone = "+1-202-555-0101"
    sample_id = "9900202601010001"
    raw = f"Debug msg email={sample_email} phone={sample_phone} id={sample_id}"

    redacted = redact_sensitive_text(raw)
    assert sample_email not in redacted
    assert sample_phone not in redacted
    assert sample_id not in redacted

    record = logging.LogRecord(
        name="datasentinel.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Saw value %s and %s",
        args=(sample_email, sample_id),
        exc_info=None,
    )
    assert SensitiveDataFilter().filter(record) is True
    rendered = record.getMessage()
    assert sample_email not in rendered
    assert sample_id not in rendered

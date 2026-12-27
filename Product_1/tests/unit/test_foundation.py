"""Foundation verification tests covering Prompt 01 acceptance criteria."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect, text

from app.core.config import Settings
from app.database.base import Base
import app.models  # noqa: F401
from app.models.transaction import Transaction


REQUIRED_13_TABLES = {
    "customers",
    "devices",
    "login_events",
    "transactions",
    "ingestion_runs",
    "quarantine_records",
    "feature_snapshots",
    "risk_snapshots",
    "risk_reasons",
    "investigations",
    "investigation_history",
    "reviewed_outcomes",
    "audit_logs",
}


def test_app_imports_and_registers_all_required_tables():
    registered = set(Base.metadata.tables.keys())
    missing = REQUIRED_13_TABLES - registered
    assert not missing, f"Missing registered SQLAlchemy tables: {sorted(missing)}"


def test_database_init_creates_all_tables_and_enforces_foreign_keys(db_engine):
    insp = inspect(db_engine)
    existing = set(insp.get_table_names())
    missing = REQUIRED_13_TABLES - existing
    assert not missing, f"Missing initialized SQLite tables: {sorted(missing)}"

    with db_engine.connect() as conn:
        fk_status = conn.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk_status == 1, f"Expected PRAGMA foreign_keys=1, got {fk_status}"
        ping = conn.execute(text("SELECT 1")).scalar()
        assert ping == 1


def test_transaction_amount_uses_decimal_numeric_column():
    col = Transaction.__table__.c.amount
    assert col.type.__class__.__name__ == "Numeric"
    assert getattr(col.type, "precision", None) == 18
    assert getattr(col.type, "scale", None) == 2


def test_both_health_endpoints_succeed_and_include_request_id(client):
    r_root = client.get("/health")
    assert r_root.status_code == 200
    assert r_root.json()["status"] == "ok"
    assert r_root.json()["database_connected"] is True
    assert "x-request-id" in r_root.headers

    r_v1 = client.get("/api/v1/health", headers={"X-Request-ID": "trace-p01-check"})
    assert r_v1.status_code == 200
    assert r_v1.json()["status"] == "ok"
    assert r_v1.headers["x-request-id"] == "trace-p01-check"


def test_invalid_configuration_rejected():
    with pytest.raises(ValidationError):
        Settings(api_prefix="api/v1")  # missing leading slash
    with pytest.raises(ValidationError):
        Settings(log_level="LOUD")  # invalid log level


def test_structured_error_response_on_not_found(client, analyst_headers):
    resp = client.get("/api/v1/customers/CUST-DOES-NOT-EXIST", headers=analyst_headers)
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body
    assert body["error"]["code"] == "customer_not_found"
    assert "message" in body["error"]
    assert "x-request-id" in resp.headers

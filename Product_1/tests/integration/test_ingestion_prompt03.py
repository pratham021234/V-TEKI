"""Comprehensive Prompt 03 integration & edge-case tests for ingestion, conflicts, recovery, and API."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.transaction import Transaction
from app.services.ingestion_service import recover_stale_running_runs, run_ingestion


def test_exact_blueprint_counts_and_decimal_storage(db_session, sample_raw_dir):
    summary = run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    assert summary["status"] == "completed"
    assert summary["total_rows_processed"] == 6506
    assert summary["total_inserted"] == 6290
    assert summary["duplicates_skipped"] == 85
    assert summary["quarantined_records"] == 131
    assert summary["total_normalized"] == 146

    assert db_session.scalar(select(func.count()).select_from(Customer)) == 300
    assert db_session.scalar(select(func.count()).select_from(Device)) == 450
    assert db_session.scalar(select(func.count()).select_from(LoginEvent)) == 3000
    assert db_session.scalar(select(func.count()).select_from(Transaction)) == 2500
    assert db_session.scalar(select(func.count()).select_from(ReviewedOutcome)) == 40
    assert db_session.scalar(select(func.count()).select_from(QuarantineRecord)) == 131

    sample_tx = db_session.execute(select(Transaction).limit(1)).scalar_one()
    assert isinstance(sample_tx.amount, Decimal)


def test_single_dataset_ingestion_and_dependency_ordering(db_session, sample_raw_dir):
    # Ingesting transactions BEFORE customers/devices must quarantine unknown FK refs safely
    res_tx_early = run_ingestion(db_session, source_dir=sample_raw_dir, dataset_name="transactions", export_artifacts=False)
    assert res_tx_early["dataset_scope"] == "transactions"
    assert res_tx_early["transactions_inserted"] == 0
    assert res_tx_early["quarantine_reason_counts"]["UNKNOWN_CUSTOMER_REFERENCE"] > 0

    # Now ingest in dependency order individually and verify exact idempotency on repeat
    for ds in ["customers", "devices", "login_events", "transactions", "reviewed_outcomes"]:
        run_ingestion(db_session, source_dir=sample_raw_dir, dataset_name=ds, export_artifacts=False)
    assert db_session.scalar(select(func.count()).select_from(Transaction)) == 2500

    repeat_tx = run_ingestion(db_session, source_dir=sample_raw_dir, dataset_name="transactions", export_artifacts=False)
    assert repeat_tx["transactions_inserted"] == 0
    assert repeat_tx["duplicates_skipped"] == 2540


def test_conflicting_source_id_is_quarantined_and_not_overwritten(db_session, tmp_path: Path):
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    cust_headers = ["customer_id", "full_name", "email", "phone", "account_created_at", "account_status", "legacy_blocked", "country", "created_at"]
    with (base_dir / "customers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cust_headers)
        w.writeheader()
        w.writerow({
            "customer_id": "CUST-CONF-1",
            "full_name": "Original Name",
            "email": "orig@example.test",
            "phone": "+628111",
            "account_created_at": "2026-09-01T00:00:00Z",
            "account_status": "active",
            "legacy_blocked": "false",
            "country": "ID",
            "created_at": "2026-09-01T00:00:00Z",
        })
    run_ingestion(db_session, source_dir=base_dir, dataset_name="customers", export_artifacts=False)

    # Re-ingest same customer_id with conflicting full_name
    conflict_dir = tmp_path / "conflict"
    conflict_dir.mkdir()
    with (conflict_dir / "customers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cust_headers)
        w.writeheader()
        w.writerow({
            "customer_id": "CUST-CONF-1",
            "full_name": "Tampered Name",
            "email": "orig@example.test",
            "phone": "+628111",
            "account_created_at": "2026-09-01T00:00:00Z",
            "account_status": "active",
            "legacy_blocked": "false",
            "country": "ID",
            "created_at": "2026-09-01T00:00:00Z",
        })
    res = run_ingestion(db_session, source_dir=conflict_dir, dataset_name="customers", export_artifacts=False)
    assert res["customers_inserted"] == 0
    assert res["conflicts_quarantined"] == 1
    assert res["quarantine_reason_counts"]["CONFLICTING_EXISTING_RECORD"] == 1

    persisted = db_session.get(Customer, "CUST-CONF-1")
    assert persisted is not None and persisted.full_name == "Original Name"


def test_recover_stale_running_runs(db_session):
    db_session.add(
        IngestionRun(
            run_id="ING-STALE-1",
            status="running",
            triggered_by="system",
            source_dir="data/raw",
            started_at="2026-10-10T10:00:00Z",
            summary_json="{}",
        )
    )
    db_session.commit()
    recovered = recover_stale_running_runs(db_session)
    assert recovered == ["ING-STALE-1"]
    run = db_session.get(IngestionRun, "ING-STALE-1")
    assert run is not None and run.status == "failed"
    assert run.completed_at is not None


def test_invalid_dataset_name_rejected(db_session):
    from app.core.exceptions import ValidationFailedError

    with pytest.raises(ValidationFailedError):
        run_ingestion(db_session, dataset_name="nonexistent_table", export_artifacts=False)


def test_ingestion_api_pagination_filtering_detail_and_quality(client, db_session, admin_headers, analyst_headers, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)

    # Quality endpoint (Analyst allowed)
    qual = client.get("/api/v1/ingestion/quality", headers=analyst_headers)
    assert qual.status_code == 200
    body = qual.json()
    assert body["summary"]["overall_quality_score"] == 96.68
    assert body["database_counts"]["customers"] == 300
    assert body["database_counts"]["transactions"] == 2500

    # Runs list filter + pagination
    runs = client.get("/api/v1/ingestion/runs?status=completed&offset=0&limit=10", headers=analyst_headers)
    assert runs.status_code == 200
    assert runs.json()["total"] == 1
    run_id = runs.json()["items"][0]["run_id"]
    r_detail = client.get(f"/api/v1/ingestion/runs/{run_id}", headers=analyst_headers)
    assert r_detail.status_code == 200
    assert r_detail.json()["run_id"] == run_id
    assert client.get("/api/v1/ingestion/runs/ING-999", headers=analyst_headers).status_code == 404

    # Quarantine filtering & single-record detail (Admin only)
    q_list = client.get("/api/v1/ingestion/quarantine?dataset=transactions&offset=0&limit=5", headers=admin_headers)
    assert q_list.status_code == 200
    assert q_list.json()["total"] == 65
    rec_id = q_list.json()["items"][0]["id"]
    q_one = client.get(f"/api/v1/ingestion/quarantine/{rec_id}", headers=admin_headers)
    assert q_one.status_code == 200
    assert q_one.json()["id"] == rec_id
    assert client.get("/api/v1/ingestion/quarantine/999999", headers=admin_headers).status_code == 404

    # Analyst blocked from single-record quarantine detail too
    assert client.get(f"/api/v1/ingestion/quarantine/{rec_id}", headers=analyst_headers).status_code == 403

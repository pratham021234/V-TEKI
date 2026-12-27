"""Integration tests for investigation lifecycle, conflicts, and append-only history."""

from sqlalchemy import func, select

from app.models.reviewed_outcome import ReviewedOutcome
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_customer


def test_investigation_lifecycle_preserves_history_and_original_labels(client, db_session, analyst_headers, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    snap = score_customer(db_session, customer_id="CUST-1001", as_of="2026-10-31T23:59:59Z")
    before_reviews = db_session.scalar(select(func.count()).select_from(ReviewedOutcome))

    # Open case
    c_resp = client.post(
        "/api/v1/investigations",
        headers=analyst_headers,
        json={
            "customer_id": "CUST-1001",
            "risk_snapshot_id": snap["snapshot_id"],
            "notes": "Opening triage review.",
        },
    )
    assert c_resp.status_code == 201
    inv_id = c_resp.json()["id"]

    # Duplicate active case -> 409 Conflict
    dup = client.post(
        "/api/v1/investigations",
        headers=analyst_headers,
        json={"customer_id": "CUST-1001", "risk_snapshot_id": snap["snapshot_id"]},
    )
    assert dup.status_code == 409

    # Closing without outcome -> 422
    bad_close = client.patch(
        f"/api/v1/investigations/{inv_id}",
        headers=analyst_headers,
        json={"status": "closed"},
    )
    assert bad_close.status_code == 422

    # Move to under_review then close with outcome
    u1 = client.patch(
        f"/api/v1/investigations/{inv_id}",
        headers=analyst_headers,
        json={"status": "under_review", "assigned_to": "analyst2", "notes": "Escalating for verification."},
    )
    assert u1.status_code == 200

    u2 = client.patch(
        f"/api/v1/investigations/{inv_id}",
        headers=analyst_headers,
        json={"status": "closed", "outcome": "requires_follow_up", "notes": "Awaiting customer callback."},
    )
    assert u2.status_code == 200
    assert u2.json()["outcome"] == "requires_follow_up"

    # Append-only history contains all 3 transitions
    h = client.get(f"/api/v1/investigations/{inv_id}/history", headers=analyst_headers)
    assert h.status_code == 200
    hist = h.json()["history"]
    assert len(hist) == 3
    assert [e["new_status"] for e in hist] == ["open", "under_review", "closed"]

    # Original synthetic reviewed_outcomes untouched
    after_reviews = db_session.scalar(select(func.count()).select_from(ReviewedOutcome))
    assert after_reviews == before_reviews

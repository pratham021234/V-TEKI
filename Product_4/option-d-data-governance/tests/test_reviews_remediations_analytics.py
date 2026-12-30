"""Integration tests for human review, remediation, analytics, and privacy safety."""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import get_db
from app.main import app
from app.models import AuditLog, PolicyFinding
from app.services.config_loader import load_source_registry


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _bootstrap(api_client: TestClient) -> dict[str, str]:
    ids: dict[str, str] = {}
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
        sid = reg.json()["source_id"]
        assert api_client.post(f"/api/sources/{sid}/scan").status_code == 200
        assert api_client.post(f"/api/sources/{sid}/classify").status_code == 200
        ids[entry.source_name] = sid
    assert api_client.post("/api/policies/evaluate").status_code == 200
    return ids


def test_human_review_workflow_history_and_fp_suppression(
    api_client: TestClient,
) -> None:
    """CONFIRMED, FALSE_POSITIVE, NEEDS_MORE_INFORMATION, 404/409/422, and FP suppression work."""
    ids = _bootstrap(api_client)
    findings = api_client.get("/api/findings").json()
    pol002 = next(f for f in findings if f["policy_id"] == "POL-002")
    pol003 = next(f for f in findings if f["policy_id"] == "POL-003")
    pol004 = next(f for f in findings if f["policy_id"] == "POL-004")

    # Missing finding & invalid decision.
    assert (
        api_client.post(
            "/api/findings/FND-MISSING/review",
            json={"decision": "CONFIRMED", "reviewer": "analyst_01"},
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/findings/{pol002['finding_id']}/review",
            json={"decision": "APPROVE_ALL", "reviewer": "analyst_01"},
        ).status_code
        == 422
    )

    # NEEDS_MORE_INFORMATION keeps finding OPEN.
    nmi = api_client.post(
        f"/api/findings/{pol004['finding_id']}/review",
        json={
            "decision": "NEEDS_MORE_INFORMATION",
            "reviewer": "analyst_01",
            "comment": "Awaiting platform team input.",
        },
    )
    assert nmi.status_code == 200
    assert nmi.json()["finding"]["status"] == "OPEN"
    assert nmi.json()["finding"]["review_status"] == "NEEDS_MORE_INFORMATION"

    # Follow up with CONFIRMED; review history preserves BOTH entries.
    conf = api_client.post(
        f"/api/findings/{pol004['finding_id']}/review",
        json={
            "decision": "CONFIRMED",
            "reviewer": "analyst_02",
            "comment": "Purpose genuinely missing.",
        },
    )
    assert conf.status_code == 200
    assert conf.json()["finding"]["status"] == "CONFIRMED"
    history = api_client.get(f"/api/findings/{pol004['finding_id']}/reviews").json()
    assert [h["decision"] for h in history] == ["NEEDS_MORE_INFORMATION", "CONFIRMED"]

    # Redundant CONFIRMED -> CONFIRMED rejected (409).
    assert (
        api_client.post(
            f"/api/findings/{pol004['finding_id']}/review",
            json={"decision": "CONFIRMED", "reviewer": "analyst_02"},
        ).status_code
        == 409
    )

    # FALSE_POSITIVE dismisses finding and prevents re-creation without new evidence.
    fp = api_client.post(
        f"/api/findings/{pol003['finding_id']}/review",
        json={
            "decision": "FALSE_POSITIVE",
            "reviewer": "analyst_01",
            "reason": "Covered externally",
            "comment": "Documented in separate internal wiki.",
        },
    )
    assert fp.status_code == 200
    assert fp.json()["finding"]["status"] == "FALSE_POSITIVE"
    assert fp.json()["finding"]["is_active"] is False

    # Re-reviewing a dismissed finding is rejected (409).
    assert (
        api_client.post(
            f"/api/findings/{pol003['finding_id']}/review",
            json={"decision": "CONFIRMED", "reviewer": "analyst_01"},
        ).status_code
        == 409
    )

    reeval = api_client.post(f"/api/sources/{ids['Application Logs']}/evaluate-policies").json()
    assert reeval["suppressed_false_positives"] >= 1
    assert reeval["findings_created"] == 0

    # Filtering by review_status works.
    confirmed_list = api_client.get("/api/findings?review_status=CONFIRMED").json()
    assert any(f["finding_id"] == pol004["finding_id"] for f in confirmed_list)


def test_remediation_workflow_validation_and_csv_immutability(
    api_client: TestClient,
) -> None:
    """Remediation CRUD, transitions, completion notes, overdue, and read-only CSVs."""
    data_dir = get_settings().data_dir
    before_bytes = {p.name: p.read_bytes() for p in sorted(data_dir.glob("*.csv"))}

    _bootstrap(api_client)
    findings = api_client.get("/api/findings").json()
    pol001 = next(f for f in findings if f["policy_id"] == "POL-001")
    pol003 = next(f for f in findings if f["policy_id"] == "POL-003")

    # Dismiss POL-003 to confirm remediation creation is blocked (409).
    api_client.post(
        f"/api/findings/{pol003['finding_id']}/review",
        json={"decision": "FALSE_POSITIVE", "reviewer": "analyst_01"},
    )
    assert (
        api_client.post(
            f"/api/findings/{pol003['finding_id']}/remediations",
            json={
                "action_type": "DOCUMENT_DESCRIPTION",
                "assigned_to": "Platform Team",
                "description": "Add description",
            },
        ).status_code
        == 409
    )

    # Unknown finding returns 404.
    assert (
        api_client.post(
            "/api/findings/FND-MISSING/remediations",
            json={
                "action_type": "ACCESS_REVIEW",
                "assigned_to": "Security",
                "description": "Review ACLs",
            },
        ).status_code
        == 404
    )

    past_due = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    created = api_client.post(
        f"/api/findings/{pol001['finding_id']}/remediations",
        json={
            "action_type": "RESTRICT_ACCESS",
            "assigned_to": "IAM Engineering",
            "description": "Restrict HR Records access to authorized HR roles.",
            "priority": "high",
            "due_date": past_due,
        },
    )
    assert created.status_code == 201
    rem_id = created.json()["remediation_id"]
    assert created.json()["status"] == "OPEN"
    assert created.json()["priority"] == "high"

    # Completing without completion_notes returns 422.
    assert (
        api_client.patch(
            f"/api/remediations/{rem_id}",
            json={"status": "COMPLETED"},
        ).status_code
        == 422
    )

    # OPEN -> IN_PROGRESS -> COMPLETED.
    in_prog = api_client.patch(
        f"/api/remediations/{rem_id}",
        json={"status": "IN_PROGRESS"},
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "IN_PROGRESS"

    # Verify overdue count reflects past-due IN_PROGRESS item.
    mid_analytics = api_client.get("/api/analytics/governance").json()
    assert mid_analytics["remediations"]["overdue"] == 1
    assert mid_analytics["remediations"]["in_progress"] == 1

    done = api_client.patch(
        f"/api/remediations/{rem_id}",
        json={
            "status": "COMPLETED",
            "completion_notes": "Access control review ticket filed with IAM team.",
        },
    )
    assert done.status_code == 200
    assert done.json()["status"] == "COMPLETED"
    assert done.json()["completed_at"] is not None

    # Terminal state blocks further transitions (409).
    assert (
        api_client.patch(
            f"/api/remediations/{rem_id}",
            json={"status": "OPEN"},
        ).status_code
        == 409
    )

    # Verify source CSV files were NEVER altered.
    after_bytes = {p.name: p.read_bytes() for p in sorted(data_dir.glob("*.csv"))}
    assert before_bytes == after_bytes


def test_governance_analytics_and_privacy_safety_and_openapi(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Analytics match live DB state; zero raw PII leaks across governance endpoints/audits."""
    _bootstrap(api_client)
    findings = api_client.get("/api/findings").json()
    pol002 = next(f for f in findings if f["policy_id"] == "POL-002")

    api_client.post(
        f"/api/findings/{pol002['finding_id']}/review",
        json={"decision": "CONFIRMED", "reviewer": "gov_lead", "comment": "Confirmed missing owner."},
    )
    api_client.post(
        f"/api/findings/{pol002['finding_id']}/remediations",
        json={
            "action_type": "ASSIGN_OWNER",
            "assigned_to": "HR Operations",
            "description": "Nominate an accountable data owner.",
            "priority": "medium",
        },
    )

    analytics = api_client.get("/api/analytics/governance").json()
    assert analytics["inventory"]["total_sources"] == 4
    assert analytics["inventory"]["total_discovered_columns"] == 27
    assert analytics["inventory"]["total_completed_scans"] == 4
    assert analytics["inventory"]["total_active_classifications"] == 27
    assert sum(analytics["sensitivity_overview"].values()) == 27
    assert analytics["sensitivity_overview"]["RESTRICTED"] == 1
    assert analytics["findings"]["confirmed_findings"] == 1
    assert analytics["findings"]["total_active_findings"] == len(
        api_client.get("/api/findings?active_only=true").json()
    )
    assert analytics["remediations"]["total_remediations"] == 1
    assert analytics["remediations"]["open"] == 1
    assert analytics["governance_health"]["metadata_completeness_ratio"] == round(9 / 12, 4)
    assert "not" in analytics["disclaimer"].lower() and "compliance" in analytics["disclaimer"].lower()

    # Privacy leakage sweep across findings, reviews, remediations, analytics, and audit logs.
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
                    if val and len(val) >= 6:
                        raw_sensitive.add(val)

    blobs = [
        json.dumps(api_client.get("/api/findings").json()),
        json.dumps(api_client.get("/api/remediations").json()),
        json.dumps(analytics),
        json.dumps(
            [
                {"desc": f.description, "ev": f.evidence_summary}
                for f in db_session.scalars(select(PolicyFinding)).all()
            ]
        ),
        json.dumps(
            [
                {"action": a.action, "details": a.details}
                for a in db_session.scalars(select(AuditLog)).all()
            ]
        ),
    ]
    combined = "\n".join(blobs)
    leaked = [val for val in raw_sensitive if val in combined]
    assert leaked == [], f"Sensitive values leaked into governance outputs: {len(leaked)}"

    # Confirm all expected Prompt 4 routes appear in OpenAPI.
    paths = set(api_client.get("/openapi.json").json()["paths"].keys())
    assert {
        "/api/policies",
        "/api/policies/evaluate",
        "/api/sources/{source_id}/evaluate-policies",
        "/api/findings",
        "/api/findings/{finding_id}",
        "/api/sources/{source_id}/findings",
        "/api/findings/{finding_id}/review",
        "/api/findings/{finding_id}/reviews",
        "/api/findings/{finding_id}/remediations",
        "/api/remediations",
        "/api/remediations/{remediation_id}",
        "/api/analytics/governance",
    }.issubset(paths)

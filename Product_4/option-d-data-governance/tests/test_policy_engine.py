"""Tests for YAML policy validation, evaluation, deduplication, and resolution."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConfigurationError
from app.database.connection import get_db
from app.main import app
from app.models import PolicyFinding
from app.services.config_loader import load_source_registry
from app.services.policy_engine import evaluate_policies, load_and_validate_policies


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


def _seed_full_pipeline(api_client: TestClient) -> dict[str, str]:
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
        assert reg.status_code == 201
        sid = reg.json()["source_id"]
        assert api_client.post(f"/api/sources/{sid}/scan").status_code == 200
        assert api_client.post(f"/api/sources/{sid}/classify").status_code == 200
        ids[entry.source_name] = sid
    return ids


def test_yaml_policy_validation_errors(tmp_path: Path) -> None:
    """Missing, malformed, duplicate-ID, invalid-severity, and bad-condition YAMLs fail safely."""
    with pytest.raises(ConfigurationError):
        load_and_validate_policies(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "malformed.yaml"
    bad_yaml.write_text("policies: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_and_validate_policies(bad_yaml)

    dup_yaml = tmp_path / "dup.yaml"
    dup_yaml.write_text(
        """policy_version: "1.0"
policies:
  - id: POL-001
    name: One
    description: One
    condition: {scope: source, missing_field: owner}
    severity: low
    recommendation: Fix
    enabled: true
  - id: POL-001
    name: Two
    description: Two
    condition: {scope: source, missing_field: description}
    severity: low
    recommendation: Fix
    enabled: true
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError):
        load_and_validate_policies(dup_yaml)

    bad_sev = tmp_path / "sev.yaml"
    bad_sev.write_text(
        """policy_version: "1.0"
policies:
  - id: POL-001
    name: One
    description: One
    condition: {scope: source, missing_field: owner}
    severity: extreme
    recommendation: Fix
    enabled: true
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError):
        load_and_validate_policies(bad_sev)

    bad_cond = tmp_path / "cond.yaml"
    bad_cond.write_text(
        """policy_version: "1.0"
policies:
  - id: POL-001
    name: One
    description: One
    condition: {scope: source, unknown_operator: true}
    severity: low
    recommendation: Fix
    enabled: true
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError):
        load_and_validate_policies(bad_cond)


def test_disabled_policies_are_not_evaluated(
    api_client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    """Disabled policies in YAML generate zero findings."""
    _seed_full_pipeline(api_client)
    disabled_yaml = tmp_path / "disabled.yaml"
    disabled_yaml.write_text(
        """policy_version: "1.0"
policies:
  - id: POL-002
    name: Missing data owner
    description: Flags missing owner.
    condition:
      scope: source
      missing_field: owner
    severity: medium
    recommendation: Assign owner.
    enabled: false
""",
        encoding="utf-8",
    )
    summary = evaluate_policies(db_session, policies_path=disabled_yaml)
    assert summary.policies_evaluated == 0
    assert summary.findings_created == 0
    assert summary.active_findings_count == 0


def test_policy_evaluation_across_all_four_sources_and_overlap_suppression(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """POL-001..POL-005 evaluate accurately, avoid duplicates, and keep internal IDs clean."""
    ids = _seed_full_pipeline(api_client)

    pol_list = api_client.get("/api/policies")
    assert pol_list.status_code == 200
    assert {p["policy_id"] for p in pol_list.json()} == {
        "POL-001", "POL-002", "POL-003", "POL-004", "POL-005"
    }

    first = api_client.post("/api/policies/evaluate")
    assert first.status_code == 200
    body = first.json()
    assert body["sources_evaluated"] == 4
    assert body["policies_evaluated"] == 5
    assert body["overlapping_policies_suppressed"] == 1  # national_id POL-005 suppressed by POL-001

    findings = body["findings"]
    keys = {(f["source_id"], f["policy_id"], f["column_scope"]) for f in findings}

    # Source-level metadata findings.
    assert (ids["HR Records"], "POL-002", "__SOURCE__") in keys
    assert (ids["Application Logs"], "POL-003", "__SOURCE__") in keys
    assert (ids["Application Logs"], "POL-004", "__SOURCE__") in keys

    # Restricted national_id triggers POL-001 and NOT duplicate POL-005.
    assert (ids["HR Records"], "POL-001", "national_id") in keys
    assert (ids["HR Records"], "POL-005", "national_id") not in keys

    # Honest access-control wording (runtime IAM/ACL not verified).
    nid_finding = next(
        f for f in findings
        if f["source_id"] == ids["HR Records"] and f["policy_id"] == "POL-001"
    )
    assert nid_finding["evidence_summary"]["access_controls_verified"] is False
    assert "not inspected" in nid_finding["description"].lower()

    # Internal identifiers (order_number, customer_id, payment_reference) never trigger POL-001/POL-005.
    assert not any(f["column_scope"] == "order_number" for f in findings)
    assert not any(f["column_scope"] == "payment_reference" for f in findings)
    assert not any(f["column_scope"] == "customer_id" for f in findings)

    # Re-evaluating policies produces zero duplicate active findings.
    second = api_client.post("/api/policies/evaluate").json()
    assert second["findings_created"] == 0
    assert second["active_findings_count"] == body["active_findings_count"]
    assert len(db_session.scalars(select(PolicyFinding)).all()) == body["active_findings_count"]

    # Correcting missing HR owner resolves POL-002 automatically on reevaluation.
    hr_id = ids["HR Records"]
    patch_resp = api_client.patch(f"/api/sources/{hr_id}", json={"owner": "HR Governance"})
    assert patch_resp.status_code == 200
    after_fix = api_client.post(f"/api/sources/{hr_id}/evaluate-policies").json()
    assert after_fix["findings_resolved"] == 1
    pol002_all = api_client.get(f"/api/findings?source_id={hr_id}&policy_id=POL-002").json()
    assert len(pol002_all) == 1
    assert pol002_all[0]["status"] == "RESOLVED"
    assert pol002_all[0]["is_active"] is False


def test_missing_access_level_reported_honestly(
    api_client: TestClient,
) -> None:
    """When access_level is missing, findings state restrictions could not be verified."""
    reg = api_client.post(
        "/api/sources",
        json={
            "source_name": "HR Missing Access",
            "source_type": "CSV",
            "file_path": "data/employees.csv",
            "owner": "People Ops",
            "description": "Test missing access",
            "access_level": None,
            "business_purpose": "Payroll",
        },
    )
    sid = reg.json()["source_id"]
    assert api_client.post(f"/api/sources/{sid}/scan").status_code == 200
    assert api_client.post(f"/api/sources/{sid}/classify").status_code == 200
    ev = api_client.post(f"/api/sources/{sid}/evaluate-policies").json()
    nid_f = next(f for f in ev["findings"] if f["column_scope"] == "national_id")
    assert "could not be verified" in nid_f["description"].lower()
    assert nid_f["evidence_summary"]["access_controls_verified"] is False

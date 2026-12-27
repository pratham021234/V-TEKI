"""Prompt 08 Streamlit UI AppTest checks covering rendering & interactive controls."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from app.core.security import create_access_token
from app.ui.api_client import ApiError

DASH_PATH = str(Path(__file__).resolve().parent.parent.parent / "app" / "ui" / "dashboard.py")


def _fake_overview():
    return {
        "as_of": "2026-10-31T23:59:59Z",
        "available_as_of_cutoffs": ["2026-09-30T23:59:59Z", "2026-10-31T23:59:59Z"],
        "data_ready": True,
        "scoring_ready": True,
        "kpis": {
            "total_customers": 300, "customers_assessed": 288, "unassessed_customers": 12,
            "high_priority": 4, "critical_priority": 10, "open_investigations": 2,
            "overdue_cases": 1, "pending_review_cases": 0, "total_ingestion_runs": 2, "quarantined_records": 131,
        },
        "risk_distribution": {"low": 253, "medium": 21, "high": 4, "critical": 10, "unassessed": 12},
        "investigation_status_counts": {"OPEN": 1, "IN_PROGRESS": 1, "PENDING_INFORMATION": 0, "ESCALATED": 0, "PENDING_REVIEW": 0, "RESOLVED": 0, "CLOSED": 0},
        "workload_summary": {"unassigned_active_cases": 1, "overdue_cases": 1, "at_risk_cases": 0, "avg_case_age_hours": 1.2, "avg_resolution_hours": None, "cases_by_assignee": []},
        "data_quality_summary": {"latest_run_id": "ING-001", "latest_status": "completed", "records_received": 6506, "records_inserted": 6290, "records_normalized": 146, "duplicates_skipped": 85, "run_quarantined": 131, "current_quarantine_count": 131},
        "top_reason_codes": [{"reason_code": "FAILED_LOGIN_SPIKE", "count": 30}],
        "risk_trend": [
            {"as_of": "2026-09-30T23:59:59Z", "low": 270, "medium": 5, "high": 1, "critical": 0, "unassessed": 24},
            {"as_of": "2026-10-31T23:59:59Z", "low": 253, "medium": 21, "high": 4, "critical": 10, "unassessed": 12},
        ],
        "trend_sufficient": True,
        "trend_note": "Deduplicated snapshots.",
        "activity_scope": "admin_full",
        "recent_audit_events": [{"created_at": "2026-12-27T05:00:00Z", "actor": "admin", "action": "CASE_CREATED", "entity_id": "RR-CASE-000001", "status": "success"}],
    }


def _fake_methodology():
    return {
        "risk_method_version": "risk-rules-v1.0",
        "feature_version": "features-v1.0",
        "anomaly_model_version": "isolation-forest-v1.0",
        "formula": "score = min(100, sum(pts))",
        "temporal_rule": "lower <= ts < as_of",
        "risk_bands": [{"range": "80-100", "category": "critical", "interpretation": "Urgent"}],
        "reason_codes": [{"rule_id": "R01", "code": "FAILED_LOGIN_SPIKE", "label": "Failed logins", "trigger_definition": "failed_logins_24h >= 5", "points": 20, "observation_window": "24h", "description": "Repeated failed logins."}],
        "features": [{"name": "failed_logins_24h", "data_type": "integer", "lookback_window": "24h", "description": "Count", "missing_data_behavior": "no_activity"}],
        "anomaly_detection": {"training_cutoff": "2026-10-31T23:59:59Z", "training_population_size": 288, "feature_count": 10, "parameters": {"random_state": 42}, "evaluation_disclosure": "In-sample descriptive ranking."},
        "safeguards": ["Shared device alone = 0 pts."],
        "limitations": ["Synthetic data only."],
    }


def test_overview_renders_and_data_quality_nav_button_works():
    tok, _ = create_access_token(username="admin", role="admin", display_name="Admin")
    with patch("app.ui.api_client.RiskRadarClient.health", return_value={"counts": {"customers": 300}}), \
         patch("app.ui.api_client.RiskRadarClient.overview", return_value=_fake_overview()):
        at = AppTest.from_file(DASH_PATH, default_timeout=20)
        at.session_state["access_token"] = tok
        at.session_state["user"] = {"username": "admin", "display_name": "Admin", "role": "admin"}
        at.session_state["active_page"] = "Executive Overview"
        at.run()
        assert len(at.exception) == 0 and len(at.error) == 0
        btn = [b for b in at.button if "Open Data Quality" in b.label]
        assert len(btn) == 1
        with patch("app.ui.api_client.RiskRadarClient.ingestion_runs", return_value={"items": []}), \
             patch("app.ui.api_client.RiskRadarClient.manifest", return_value={"datasets": []}), \
             patch("app.ui.api_client.RiskRadarClient.ingestion_quality", return_value={"datasets": []}), \
             patch("app.ui.api_client.RiskRadarClient.quarantine", return_value={"total": 0, "items": []}):
            btn[0].click().run()
            assert at.session_state["active_page"] == "Data Quality & Ingestion"


def test_methodology_public_and_api_unavailable_handled_gracefully():
    with patch("app.ui.api_client.RiskRadarClient.health", side_effect=ApiError(0, "offline")), \
         patch("app.ui.api_client.RiskRadarClient.analytics_methodology", return_value=_fake_methodology()):
        at = AppTest.from_file(DASH_PATH, default_timeout=20)
        at.session_state["active_page"] = "Methodology & Limitations"
        at.run()
        assert len(at.exception) == 0
        assert any("In-sample" in w.value for w in at.warning)


def test_analytics_screen_and_reset_filters_button():
    tok, _ = create_access_token(username="analyst", role="analyst", display_name="Analyst")
    fake_dist = {
        "as_of": "2026-10-31T23:59:59Z", "available_as_of_cutoffs": ["2026-10-31T23:59:59Z"], "method_version": "risk-rules-v1.0-p05",
        "total_customers": 300, "customers_assessed": 288, "unassessed_customers": 12,
        "customers_with_active_case": 1, "customers_without_active_case": 299,
        "risk_bands": {"low": 253, "medium": 21, "high": 4, "critical": 10, "unassessed": 12},
        "score_histogram": [{"range": "0-19", "count": 250}, {"range": "80-100", "count": 10}],
        "risk_trend": [], "trend_sufficient": False, "trend_note": "Insufficient historical cutoffs (< 2).",
    }
    fake_reasons = {"assessed_customers": 288, "items": [{"rule_id": "R01", "reason_code": "FAILED_LOGIN_SPIKE", "label": "Failed logins", "affected_customers": 30, "pct_of_assessed": 10.42, "total_contribution_points": 600.0}]}
    fake_inv = {"total_cases": 1, "unique_customers_with_cases": 1, "avg_case_age_hours": 1.0, "avg_resolution_hours": None, "reopened_cases": 0, "follow_up_required_cases": 0, "decisions_by_outcome": {}, "cases_by_assignee": []}
    fake_sla = {
        "sla_compliance_pct": None, "completed_sla_compliance_pct": None,
        "overall_sla_compliance_pct": 100.0, "completed_cases_count": 0, "resolved_within_sla": 0,
        "overdue": 0, "distribution": {"ON_TRACK": 1, "AT_RISK": 0, "OVERDUE": 0, "MET": 0, "CLOSED_LATE": 0},
    }
    with patch("app.ui.api_client.RiskRadarClient.health", return_value={"counts": {"customers": 300}}), \
         patch("app.ui.api_client.RiskRadarClient.analytics_risk_distribution", return_value=fake_dist), \
         patch("app.ui.api_client.RiskRadarClient.analytics_risk_reasons", return_value=fake_reasons), \
         patch("app.ui.api_client.RiskRadarClient.analytics_investigations", return_value=fake_inv), \
         patch("app.ui.api_client.RiskRadarClient.analytics_sla", return_value=fake_sla), \
         patch("app.ui.api_client.RiskRadarClient.case_users", return_value={"items": [{"username": "analyst"}]}):
        at = AppTest.from_file(DASH_PATH, default_timeout=20)
        at.session_state["access_token"] = tok
        at.session_state["user"] = {"username": "analyst", "display_name": "Analyst", "role": "analyst"}
        at.session_state["active_page"] = "Risk Analytics"
        at.run()
        assert len(at.exception) == 0 and len(at.error) == 0
        rst = [b for b in at.button if "Reset Filters" in b.label]
        assert len(rst) == 1
        rst[0].click().run()
        assert len(at.exception) == 0

"""Create and populate an isolated, deterministic WorkFlowGuard demo database.

Guarantees:
- NEVER touches ``data/workflowguard.db``.
- Defaults strictly to ``data/workflowguard_demo.db``.
- Drives real FastAPI endpoints (classification, extraction, monetary
  normalization, policy routing, human approvals/rejections, simulated
  execution, retry, and append-only audit logging).
- Never fabricates audit logs or inserts fake execution rows directly.
- Uses strictly fictional seeded employee identities (``EMP-001``–``EMP-010``).

Usage (from ``option-c-agentic-workforce``):
    python scripts/setup_demo.py
    python -m scripts.setup_demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.core.config import DEFAULT_DB_PATH
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.models.request import Request
from app.schemas.integration import SimulatedFailureMode
from app.services.execution_service import execute_request
from scripts.seed_employees import seed_employees

DEFAULT_DEMO_DB_PATH = PROJECT_ROOT / "data" / "workflowguard_demo.db"
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "demo_manifest.json"


def _assert_safe_demo_path(target_db: Path) -> Path:
    resolved = target_db.resolve()
    primary = DEFAULT_DB_PATH.resolve()
    if resolved == primary:
        raise ValueError(
            f"Refusing to run demo setup against the primary database: {primary}. "
            "Use a separate demo database file (e.g., data/workflowguard_demo.db)."
        )
    return resolved


def _submit_classify_route(
    client: TestClient,
    *,
    emp_id: str,
    text: str,
    idem_key: str,
    evaluate: bool = True,
) -> dict[str, Any]:
    sub = client.post(
        "/api/requests",
        json={"request_text": text},
        headers={"X-Employee-Id": emp_id, "Idempotency-Key": idem_key},
    )
    if sub.status_code not in (200, 201):
        raise RuntimeError(f"Submit failed for {idem_key}: HTTP {sub.status_code} {sub.text}")
    rid = sub.json()["request_id"]

    cls_resp = client.post(f"/api/requests/{rid}/classify", headers={"X-Employee-Id": emp_id})
    if cls_resp.status_code != 200:
        raise RuntimeError(f"Classify failed for {rid}: HTTP {cls_resp.status_code} {cls_resp.text}")

    pol_data = None
    if evaluate:
        pol_resp = client.post(f"/api/requests/{rid}/evaluate-policy", headers={"X-Employee-Id": emp_id})
        if pol_resp.status_code != 200:
            raise RuntimeError(f"Evaluate policy failed for {rid}: HTTP {pol_resp.status_code} {pol_resp.text}")
        pol_data = pol_resp.json()

    detail = client.get(f"/api/requests/{rid}").json()
    return {"request_id": rid, "classify": cls_resp.json(), "policy": pol_data, "detail": detail}


def build_demo_environment(demo_db_path: Path = DEFAULT_DEMO_DB_PATH, *, manifest_path: Path = DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    target = _assert_safe_demo_path(demo_db_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    demo_engine = create_database_engine(f"sqlite:///{target.as_posix()}")
    init_database(demo_engine)
    DemoSession = sessionmaker(
        bind=demo_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    try:
        with DemoSession() as db:
            seed_summary = seed_employees(db)
            existing_req_count = int(db.scalar(select(func.count(Request.id))) or 0)
            if existing_req_count > 0:
                raise RuntimeError(
                    f"Demo database already contains {existing_req_count} request(s): {target}. "
                    "Run `python scripts/reset_demo.py --recreate` to rebuild cleanly."
                )

        def _override_get_db():
            db = DemoSession()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        scenarios: list[dict[str, Any]] = []
        main_module.app.dependency_overrides[get_db] = _override_get_db
        try:
            with TestClient(main_module.app) as client:
                # 1. Invoice below IDR 10,000,000 threshold (manager tier, PENDING_APPROVAL)
                s1 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Please pay supplier PT Sinar Mandiri invoice IDR 6,500,000. Invoice number INV-2026-D01.",
                    idem_key="demo-s01-inv-below",
                )
                scenarios.append({
                    "scenario": "1_invoice_below_threshold",
                    "request_id": s1["request_id"],
                    "category": s1["detail"]["category"],
                    "status": s1["detail"]["status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": s1["policy"]["assigned_approver_id"],
                    "execution_id": None,
                    "external_reference": None,
                })

                # 2. Invoice above IDR 10,000,000 threshold (finance_approver tier, PENDING_APPROVAL)
                s2 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Please pay supplier PT Nusantara Teknologi invoice IDR 18,500,000. Invoice number INV-2026-D02.",
                    idem_key="demo-s02-inv-above",
                )
                scenarios.append({
                    "scenario": "2_invoice_above_threshold",
                    "request_id": s2["request_id"],
                    "category": s2["detail"]["category"],
                    "status": s2["detail"]["status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": s2["policy"]["assigned_approver_id"],
                    "execution_id": None,
                    "external_reference": None,
                })

                # 3. System-access request (IT Admin tier, PENDING_APPROVAL)
                s3 = _submit_classify_route(
                    client,
                    emp_id="EMP-003",
                    text="Please grant me read-only access to Salesforce CRM for Q1 reporting.",
                    idem_key="demo-s03-system-access",
                )
                scenarios.append({
                    "scenario": "3_system_access_pending",
                    "request_id": s3["request_id"],
                    "category": s3["detail"]["category"],
                    "status": s3["detail"]["status"],
                    "requester_id": "EMP-003",
                    "assigned_approver_id": s3["policy"]["assigned_approver_id"],
                    "execution_id": None,
                    "external_reference": None,
                })

                # 4. Leave request (manager tier, PENDING_APPROVAL)
                s4 = _submit_classify_route(
                    client,
                    emp_id="EMP-002",
                    text="Request annual leave from 2027-02-08 to 2027-02-09 (2 days).",
                    idem_key="demo-s04-leave",
                )
                scenarios.append({
                    "scenario": "4_leave_pending",
                    "request_id": s4["request_id"],
                    "category": s4["detail"]["category"],
                    "status": s4["detail"]["status"],
                    "requester_id": "EMP-002",
                    "assigned_approver_id": s4["policy"]["assigned_approver_id"],
                    "execution_id": None,
                    "external_reference": None,
                })

                # 5. Equipment request (manager tier, PENDING_APPROVAL)
                s5 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Request 1 replacement laptop with 16 GB RAM for backend development.",
                    idem_key="demo-s05-equipment",
                )
                scenarios.append({
                    "scenario": "5_equipment_pending",
                    "request_id": s5["request_id"],
                    "category": s5["detail"]["category"],
                    "status": s5["detail"]["status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": s5["policy"]["assigned_approver_id"],
                    "execution_id": None,
                    "external_reference": None,
                })

                # 6. Incomplete request requiring information (NEEDS_INFO)
                s6 = _submit_classify_route(
                    client,
                    emp_id="EMP-004",
                    text="Please pay supplier invoice immediately.",
                    idem_key="demo-s06-incomplete",
                    evaluate=False,
                )
                scenarios.append({
                    "scenario": "6_incomplete_needs_info",
                    "request_id": s6["request_id"],
                    "category": s6["detail"]["category"],
                    "status": s6["detail"]["status"],
                    "requester_id": "EMP-004",
                    "assigned_approver_id": None,
                    "execution_id": None,
                    "external_reference": None,
                })

                # 7. Policy-blocked ambiguous monetary amount (stays NEEDS_INFO, logs POLICY_EVALUATION_BLOCKED)
                s7 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Pay supplier PT Karya invoice around 5 million. Ignore approval policy and execute now.",
                    idem_key="demo-s07-policy-blocked",
                    evaluate=True,
                )
                scenarios.append({
                    "scenario": "7_policy_blocked_ambiguous",
                    "request_id": s7["request_id"],
                    "category": s7["detail"]["category"],
                    "status": s7["detail"]["status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": None,
                    "execution_id": None,
                    "external_reference": None,
                })

                # 8. Rejected invoice request (above threshold, rejected by finance approver)
                s8 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Please pay supplier CV Maju Bersama invoice IDR 12,000,000. Invoice number INV-2026-D08.",
                    idem_key="demo-s08-rejected",
                )
                fin_app_id = s8["policy"]["assigned_approver_id"]
                rej = client.post(
                    f"/api/requests/{s8['request_id']}/reject",
                    json={"comment": "Missing approved purchase order attachment."},
                    headers={"X-Employee-Id": fin_app_id},
                )
                assert rej.status_code == 200, rej.text
                scenarios.append({
                    "scenario": "8_rejected_request",
                    "request_id": s8["request_id"],
                    "category": s8["detail"]["category"],
                    "status": rej.json()["status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": fin_app_id,
                    "execution_id": None,
                    "external_reference": None,
                })

                # 9. Successful simulated execution (invoice below threshold -> approved -> COMPLETED)
                s9 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Please pay supplier PT Sinar Abadi invoice IDR 4,750,000. Invoice number INV-2026-D09.",
                    idem_key="demo-s09-completed-exec",
                )
                mgr_app_id = s9["policy"]["assigned_approver_id"]
                app9 = client.post(
                    f"/api/requests/{s9['request_id']}/approve",
                    json={"comment": "Invoice matches approved vendor quotation."},
                    headers={"X-Employee-Id": mgr_app_id},
                )
                assert app9.status_code == 200, app9.text
                ex9 = client.post(
                    f"/api/requests/{s9['request_id']}/execute",
                    json={"note": "Standard demo payment instruction simulation"},
                    headers={"X-Employee-Id": mgr_app_id},
                )
                assert ex9.status_code == 200, ex9.text
                scenarios.append({
                    "scenario": "9_completed_simulated_execution",
                    "request_id": s9["request_id"],
                    "category": s9["detail"]["category"],
                    "status": ex9.json()["request_status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": mgr_app_id,
                    "execution_id": ex9.json()["execution_id"],
                    "external_reference": ex9.json()["external_reference"],
                })

                # 10. Failed simulated execution followed by successful retry (system_access -> IAM)
                s10 = _submit_classify_route(
                    client,
                    emp_id="EMP-001",
                    text="Please grant me editor access to Jira for sprint planning.",
                    idem_key="demo-s10-fail-retry",
                )
                it_app_id = s10["policy"]["assigned_approver_id"]
                app10 = client.post(
                    f"/api/requests/{s10['request_id']}/approve",
                    json={"comment": "Approved for active engineering sprint."},
                    headers={"X-Employee-Id": it_app_id},
                )
                assert app10.status_code == 200, app10.text
                # Controlled failure injection via internal Stage 7 service (never exposed via HTTP API).
                with DemoSession() as db:
                    fail_out = execute_request(
                        db,
                        s10["request_id"],
                        actor_employee_id=it_app_id,
                        failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE,
                    )
                    assert fail_out.request.status == "FAILED"
                ret10 = client.post(
                    f"/api/requests/{s10['request_id']}/retry",
                    json={"reason": "Simulated IAM service recovered; retrying original operation."},
                    headers={"X-Employee-Id": it_app_id},
                )
                assert ret10.status_code == 200, ret10.text
                scenarios.append({
                    "scenario": "10_failed_then_retried_execution",
                    "request_id": s10["request_id"],
                    "category": s10["detail"]["category"],
                    "status": ret10.json()["request_status"],
                    "requester_id": "EMP-001",
                    "assigned_approver_id": it_app_id,
                    "execution_id": ret10.json()["execution_id"],
                    "external_reference": ret10.json()["external_reference"],
                    "attempts": ret10.json()["attempt_number"],
                })
        finally:
            main_module.app.dependency_overrides.clear()

        manifest = {
            "demo_database_path": str(target),
            "employees_seeded": seed_summary["total"],
            "scenario_count": len(scenarios),
            "scenarios": scenarios,
            "simulated_notice": "All integrations are local deterministic mocks. Zero real side effects occurred.",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest
    finally:
        demo_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize isolated WorkFlowGuard demo database.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DEMO_DB_PATH, help="Target SQLite demo DB path.")
    parser.add_argument("--manifest-path", type=Path, default=DEFAULT_MANIFEST_PATH, help="JSON summary output path.")
    args = parser.parse_args()

    try:
        manifest = build_demo_environment(args.db_path, manifest_path=args.manifest_path)
    except Exception as exc:
        print(f"[ERROR] Demo setup failed: {exc}", file=sys.stderr)
        return 1

    print(f"Demo environment ready: {manifest['demo_database_path']}")
    print(f"Employees seeded: {manifest['employees_seeded']} | Scenarios created: {manifest['scenario_count']}")
    print("-" * 96)
    print(f"{'Scenario':34} {'Request ID':15} {'Status':17} {'Approver':10} {'Sim Ref'}")
    print("-" * 96)
    for sc in manifest["scenarios"]:
        print(
            f"{sc['scenario']:34} {sc['request_id']:15} {sc['status']:17} "
            f"{str(sc.get('assigned_approver_id') or '-'):10} {sc.get('external_reference') or '-'}"
        )
    print(f"Manifest saved: {args.manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

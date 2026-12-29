"""Repeatable seed script for synthetic WorkFlowGuard employees.

All names, identifiers, and ``@workflowguard.example`` email addresses are
strictly fictional and contain no real personal information.

Usage (from ``option-c-agentic-workforce``):
    python scripts/seed_employees.py
    python -m scripts.seed_employees
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

# Allow direct execution via `python scripts/seed_employees.py` on Windows CMD.
if __package__ in (None, ""):
    project_root = Path(__file__).resolve().parents[1]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import configure_logging
from app.core.states import EmployeeRole
from app.database.connection import SessionLocal, engine
from app.database.init_db import init_database
from app.models.employee import Employee

logger = logging.getLogger(__name__)

# Ten fictional employees spanning all four supported roles and a valid hierarchy.
SYNTHETIC_EMPLOYEES: tuple[dict[str, Any], ...] = (
    {
        "employee_id": "EMP-001",
        "full_name": "Alex Morgan",
        "email": "alex.morgan@workflowguard.example",
        "role": EmployeeRole.STAFF.value,
        "department": "Operations",
        "manager_code": "EMP-005",
        "is_active": True,
    },
    {
        "employee_id": "EMP-002",
        "full_name": "Priya Nair",
        "email": "priya.nair@workflowguard.example",
        "role": EmployeeRole.STAFF.value,
        "department": "Finance",
        "manager_code": "EMP-006",
        "is_active": True,
    },
    {
        "employee_id": "EMP-003",
        "full_name": "Daniel Okafor",
        "email": "daniel.okafor@workflowguard.example",
        "role": EmployeeRole.STAFF.value,
        "department": "Engineering",
        "manager_code": "EMP-005",
        "is_active": True,
    },
    {
        "employee_id": "EMP-004",
        "full_name": "Mei-Ling Tan",
        "email": "meiling.tan@workflowguard.example",
        "role": EmployeeRole.STAFF.value,
        "department": "Procurement",
        "manager_code": "EMP-006",
        "is_active": True,
    },
    {
        "employee_id": "EMP-005",
        "full_name": "Jordan Hayes",
        "email": "jordan.hayes@workflowguard.example",
        "role": EmployeeRole.MANAGER.value,
        "department": "Operations",
        "manager_code": "EMP-007",
        "is_active": True,
    },
    {
        "employee_id": "EMP-006",
        "full_name": "Sofia Alvarez",
        "email": "sofia.alvarez@workflowguard.example",
        "role": EmployeeRole.MANAGER.value,
        "department": "Corporate Services",
        "manager_code": "EMP-007",
        "is_active": True,
    },
    {
        "employee_id": "EMP-007",
        "full_name": "Kenji Watanabe",
        "email": "kenji.watanabe@workflowguard.example",
        "role": EmployeeRole.FINANCE_APPROVER.value,
        "department": "Finance",
        "manager_code": None,
        "is_active": True,
    },
    {
        "employee_id": "EMP-008",
        "full_name": "Elena Kowalski",
        "email": "elena.kowalski@workflowguard.example",
        "role": EmployeeRole.FINANCE_APPROVER.value,
        "department": "Treasury",
        "manager_code": "EMP-007",
        "is_active": True,
    },
    {
        "employee_id": "EMP-009",
        "full_name": "Marcus Bennett",
        "email": "marcus.bennett@workflowguard.example",
        "role": EmployeeRole.IT_ADMIN.value,
        "department": "IT Security",
        "manager_code": "EMP-006",
        "is_active": True,
    },
    {
        "employee_id": "EMP-010",
        "full_name": "Nadia Hassan",
        "email": "nadia.hassan@workflowguard.example",
        "role": EmployeeRole.IT_ADMIN.value,
        "department": "Infrastructure",
        "manager_code": "EMP-009",
        "is_active": True,
    },
)


def seed_employees(
    db: Session,
    employees_data: tuple[dict[str, Any], ...] = SYNTHETIC_EMPLOYEES,
) -> dict[str, int]:
    """Insert missing synthetic employees and link valid manager relationships.

    Idempotent: existing employees matched by ``employee_id`` are preserved
    without creating duplicates.
    """
    inserted = 0
    existing = 0
    manager_links_updated = 0

    existing_rows = db.scalars(select(Employee)).all()
    by_code: dict[str, Employee] = {emp.employee_id: emp for emp in existing_rows}

    # Pass 1: Insert any missing employee records without manager_id first.
    for record in employees_data:
        code = record["employee_id"]
        if code in by_code:
            existing += 1
            continue

        employee = Employee(
            employee_id=code,
            full_name=record["full_name"],
            email=record["email"],
            role=record["role"],
            department=record["department"],
            manager_id=None,
            is_active=record.get("is_active", True),
        )
        db.add(employee)
        by_code[code] = employee
        inserted += 1

    db.flush()

    # Pass 2: Validate and assign self-referencing manager_id foreign keys.
    for record in employees_data:
        code = record["employee_id"]
        manager_code = record.get("manager_code")
        employee = by_code[code]

        if manager_code is None:
            continue
        if manager_code == code:
            raise ValueError(f"Employee '{code}' cannot reference self as manager.")

        manager = by_code.get(manager_code)
        if manager is None:
            raise ValueError(
                f"Manager '{manager_code}' referenced by '{code}' does not exist."
            )

        if employee.manager_id != manager.id:
            employee.manager_id = manager.id
            manager_links_updated += 1

    db.commit()
    total = len(db.scalars(select(Employee)).all())
    summary = {
        "inserted": inserted,
        "existing": existing,
        "manager_links_updated": manager_links_updated,
        "total": total,
    }
    logger.info("Synthetic employee seed completed: %s", summary)
    return summary


def main() -> int:
    """CLI entry point for repeatable synthetic employee seeding."""
    configure_logging()
    try:
        init_database(engine)
        with SessionLocal() as db:
            summary = seed_employees(db)
    except (SQLAlchemyError, ValueError) as exc:
        print(f"[ERROR] Employee seeding failed: {exc}", file=sys.stderr)
        return 1

    print(
        "Seed complete: "
        f"inserted={summary['inserted']}, "
        f"existing={summary['existing']}, "
        f"manager_links_updated={summary['manager_links_updated']}, "
        f"total={summary['total']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Deterministic synthetic dataset generator for DataSentinel.

Generates four fictional CSV datasets (~100 rows each) under ``data/`` using a
fixed random seed. No real personal information is ever generated or used.

Usage (from ``option-d-data-governance``):
    python scripts/generate_data.py
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR: Path = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR: Path = BASE_DIR / "data"

DEFAULT_SEED = 202704
DEFAULT_ROW_COUNT = 100

FIRST_NAMES = (
    "Alex", "Jordan", "Samira", "Daniel", "Priya", "Marcus", "Elena", "Noah",
    "Mei", "Lucas", "Hannah", "Omar", "Sofia", "Ethan", "Nadia", "Liam",
    "Tariq", "Claire", "Ravi", "Maya",
)
LAST_NAMES = (
    "Morgan", "Lee", "Patel", "Chen", "Santos", "Kim", "Brooks", "Nair",
    "Rivera", "Park", "Foster", "Alvarez", "Haddad", "Nguyen", "Bennett", "Shah",
    "Turner", "Okafor", "Keller", "Das",
)
CITIES = (
    "Jakarta", "Singapore", "Bandung", "Surabaya", "Kuala Lumpur",
    "Manila", "Bangkok", "Yogyakarta", "Denpasar", "Medan",
)
DEPARTMENTS = (
    "Engineering", "Finance", "Human Resources", "Customer Operations",
    "Legal", "Security", "Product", "Logistics",
)
EMPLOYMENT_STATUSES = ("ACTIVE", "ACTIVE", "ACTIVE", "PROBATION", "ON_LEAVE")
PAYMENT_STATUSES = ("PAID", "PAID", "PAID", "PENDING", "REFUNDED", "FAILED")
MIXED_FIELD_01_VALUES = (
    "A1", "B2", "TIER_1", "TIER_2", "104", "209", "FLAG_X", "NONE", "N/A", "2026-Q4",
)
MIXED_FIELD_02_VALUES = (
    "v1", "v2", "retry=0", "retry=1", "ok", "skip", "42", "node-a", "node-b", "chk",
)
STREET_NAMES = (
    "Example Avenue", "Sample Boulevard", "Mock Park Road",
    "Fictional Plaza", "Test Harbor Street", "Demo Crescent",
)
EVENT_TYPES = (
    "LOGIN", "LOGOUT", "PASSWORD_RESET_REQUEST", "PROFILE_UPDATE",
    "API_ACCESS", "EXPORT_REQUEST", "NOTIFICATION_SENT", "SESSION_TIMEOUT",
)
ORDINARY_LOG_MESSAGES = (
    "Routine session refresh completed successfully.",
    "Background cache warm-up finished in 140ms.",
    "Configuration checksum verified across worker node.",
    "Batch report queued for scheduled delivery.",
    "Rate limiter bucket reset for standard tenant.",
    "Health probe returned status OK.",
    "Static catalog metadata reloaded from snapshot.",
    "Audit export job transitioned to completed state.",
)
AMBIGUOUS_LOG_MESSAGES = (
    "Support ticket note referenced an external contact handle.",
    "User submitted manual correction text; contents pending review.",
    "Callback requested after billing mismatch inquiry.",
    "Legacy webhook payload arrived with unparsed contact field.",
    "Manual escalation logged for customer verification follow-up.",
)


def _synthetic_email(first: str, last: str, idx: int, domain: str) -> str:
    return f"{first.lower()}.{last.lower()}.{idx}@{domain}"


def _synthetic_phone(rng: random.Random, idx: int) -> str:
    # Uses the reserved fictional 555-01xx numbering block.
    line = 100 + (idx % 100)
    prefix = rng.choice(("202", "303", "415", "646"))
    return f"+1-{prefix}-555-{line:04d}"


def _synthetic_national_id(idx: int) -> str:
    # 16-digit clearly fictional identifier starting with reserved invalid prefix 9900.
    return f"990020260101{idx:04d}"


def _synthetic_order_number(idx: int) -> str:
    # 16-digit numeric order reference starting with year/month prefix 202612.
    return f"202612000000{1000 + idx:04d}"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_customers(rng: random.Random, count: int = DEFAULT_ROW_COUNT) -> list[dict[str, str]]:
    """Build synthetic Customer CRM records with nulls, duplicates, and field_01."""
    base_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    rows: list[dict[str, str]] = []
    duplicate_emails: list[str] = []
    duplicate_phones: list[str] = []

    for i in range(1, count + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        name = f"{first} {last}"
        domain = rng.choice(("example.test", "customers.example.test"))
        email = _synthetic_email(first, last, i, domain)
        phone = _synthetic_phone(rng, i)

        # Save a few values to introduce realistic duplicates.
        if i <= 6:
            duplicate_emails.append(email)
            duplicate_phones.append(phone)
        elif i in {25, 48, 72, 91}:
            email = duplicate_emails[(i % len(duplicate_emails))]
        elif i in {30, 64, 85}:
            phone = duplicate_phones[(i % len(duplicate_phones))]

        # Introduce controlled missing values.
        if i in {12, 37, 63, 88}:
            email = ""
        if i in {9, 41, 69, 95, 99}:
            phone = ""
        city = "" if i in {19, 55, 81} else rng.choice(CITIES)
        reg_date = (base_date + timedelta(days=rng.randint(0, 680))).strftime("%Y-%m-%d")
        field_01 = "" if i % 13 == 0 else rng.choice(MIXED_FIELD_01_VALUES)

        rows.append(
            {
                "customer_id": f"CUST-{1000 + i:04d}",
                "customer_name": name,
                "email_address": email,
                "phone_number": phone,
                "city": city,
                "registration_date": reg_date,
                "field_01": field_01,
            }
        )
    return rows


def generate_employees(rng: random.Random, count: int = DEFAULT_ROW_COUNT) -> list[dict[str, str]]:
    """Build synthetic HR records containing fictional national IDs and salaries."""
    rows: list[dict[str, str]] = []
    for i in range(1, count + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        name = f"{first} {last}"
        work_email = _synthetic_email(first, last, i, "corp.example.test")
        national_id = "" if i in {14, 52, 87} else _synthetic_national_id(i)
        salary = "" if i in {22, 66} else str(rng.randint(7, 32) * 1_000_000)
        department = rng.choice(DEPARTMENTS)
        status = rng.choice(EMPLOYMENT_STATUSES)

        if i in {33, 77}:
            work_email = ""

        rows.append(
            {
                "employee_id": f"EMP-{i:04d}",
                "employee_name": name,
                "work_email": work_email,
                "national_id": national_id,
                "salary": salary,
                "department": department,
                "employment_status": status,
            }
        )
    return rows


def generate_orders(rng: random.Random, count: int = DEFAULT_ROW_COUNT) -> list[dict[str, str]]:
    """Build synthetic E-commerce orders with 16-digit numeric order_number values."""
    base_date = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows: list[dict[str, str]] = []
    for i in range(1, count + 1):
        customer_idx = rng.randint(1, count)
        street_no = rng.randint(10, 999)
        street = rng.choice(STREET_NAMES)
        city = rng.choice(CITIES)
        address = "" if i in {17, 59, 93} else f"{street_no} {street}, {city}"
        amount = str(rng.randint(50, 2500) * 1000)
        order_date = (base_date + timedelta(days=rng.randint(0, 340))).strftime("%Y-%m-%d")

        rows.append(
            {
                "order_number": _synthetic_order_number(i),
                "customer_id": f"CUST-{1000 + customer_idx:04d}",
                "total_amount": amount,
                "shipping_address": address,
                "payment_reference": f"PAY-2026-{i:04d}",
                "order_date": order_date,
                "payment_status": rng.choice(PAYMENT_STATUSES),
            }
        )
    return rows


def generate_application_logs(
    rng: random.Random,
    count: int = DEFAULT_ROW_COUNT,
) -> list[dict[str, str]]:
    """Build synthetic logs mixing benign events, partial emails, and ambiguity."""
    base_ts = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[dict[str, str]] = []
    for i in range(1, count + 1):
        event_type = rng.choice(EVENT_TYPES)
        created_at = (base_ts + timedelta(minutes=i * 17)).strftime("%Y-%m-%dT%H:%M:%SZ")
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)

        if i % 7 == 0:
            # Partial free-text PII using reserved fictional domain.
            synthetic_email = _synthetic_email(first, last, i, "logs.example.test")
            event_details = f"Notification dispatched to {synthetic_email} for {event_type.lower()}."
        elif i % 5 == 0:
            event_details = rng.choice(AMBIGUOUS_LOG_MESSAGES)
        else:
            event_details = rng.choice(ORDINARY_LOG_MESSAGES)

        if i % 9 == 0:
            metadata = ""
        elif i % 6 == 0:
            metadata = json.dumps(
                {
                    "region": rng.choice(("ap-south", "ap-southeast")),
                    "contact_hint": _synthetic_email(first, last, i, "meta.example.test"),
                    "http_status": rng.choice((200, 202, 400)),
                },
                sort_keys=True,
            )
        elif i % 4 == 0:
            metadata = f"raw_flag={rng.choice(('alpha', 'beta', 'gamma'))};latency_ms={rng.randint(20, 420)}"
        else:
            metadata = json.dumps(
                {
                    "service": rng.choice(("auth", "orders", "notify", "billing")),
                    "http_status": rng.choice((200, 201, 204, 404, 500)),
                    "latency_ms": rng.randint(12, 350),
                },
                sort_keys=True,
            )

        field_02 = "" if i % 11 == 0 else rng.choice(MIXED_FIELD_02_VALUES)

        rows.append(
            {
                "log_id": f"LOG-{i:04d}",
                "event_type": event_type,
                "event_details": event_details,
                "metadata": metadata,
                "field_02": field_02,
                "created_at": created_at,
            }
        )
    return rows


def generate_all_datasets(
    output_dir: Path | None = None,
    *,
    seed: int = DEFAULT_SEED,
    row_count: int = DEFAULT_ROW_COUNT,
) -> dict[str, int]:
    """Generate all four synthetic CSV datasets deterministically."""
    target_dir = (output_dir or DEFAULT_OUTPUT_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    datasets: list[tuple[str, list[str], list[dict[str, str]]]] = [
        (
            "customers.csv",
            [
                "customer_id",
                "customer_name",
                "email_address",
                "phone_number",
                "city",
                "registration_date",
                "field_01",
            ],
            generate_customers(rng, row_count),
        ),
        (
            "employees.csv",
            [
                "employee_id",
                "employee_name",
                "work_email",
                "national_id",
                "salary",
                "department",
                "employment_status",
            ],
            generate_employees(rng, row_count),
        ),
        (
            "orders.csv",
            [
                "order_number",
                "customer_id",
                "total_amount",
                "shipping_address",
                "payment_reference",
                "order_date",
                "payment_status",
            ],
            generate_orders(rng, row_count),
        ),
        (
            "application_logs.csv",
            [
                "log_id",
                "event_type",
                "event_details",
                "metadata",
                "field_02",
                "created_at",
            ],
            generate_application_logs(rng, row_count),
        ),
    ]

    counts: dict[str, int] = {}
    for filename, fieldnames, rows in datasets:
        _write_csv(target_dir / filename, fieldnames, rows)
        counts[filename] = len(rows)
    return counts


def main() -> int:
    """CLI entry point for ``python scripts/generate_data.py``."""
    counts = generate_all_datasets()
    print(f"Generated synthetic datasets in: {DEFAULT_OUTPUT_DIR}")
    for filename, count in counts.items():
        print(f"  - {filename}: {count} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

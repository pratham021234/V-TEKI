"""Business-rule validation for raw CSV rows before persistence."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from app.core.constants import (
    ALLOWED_ACCOUNT_STATUSES,
    ALLOWED_LOGIN_STATUSES,
    ALLOWED_REVIEWED_OUTCOMES,
    ALLOWED_TRANSACTION_STATUSES,
    ALLOWED_TRANSACTION_TYPES,
    EVENT_PERIOD_END_UTC,
    REQUIRED_CSV_COLUMNS,
)
from app.services.normalization_service import (
    normalize_bool,
    normalize_enum,
    normalize_id,
    normalize_login_status,
    normalize_text,
    normalize_timestamp_utc,
    normalize_transaction_type,
)


@dataclass
class ValidationResult:
    valid: bool
    normalized: Optional[dict[str, Any]] = None
    reason_code: Optional[str] = None
    reason_description: Optional[str] = None


def validate_csv_headers(dataset_name: str, fieldnames: list[str] | None) -> list[str]:
    """Return list of missing required column names for a CSV dataset."""
    required = REQUIRED_CSV_COLUMNS[dataset_name]
    present = {col.strip() for col in (fieldnames or [])}
    return [col for col in required if col not in present]


def validate_customer_row(raw: dict[str, Any]) -> ValidationResult:
    cid = normalize_id(raw.get("customer_id"))
    if not cid:
        return ValidationResult(False, reason_code="MISSING_CUSTOMER_ID", reason_description="customer_id is required.")
    try:
        account_created_at = normalize_timestamp_utc(raw.get("account_created_at"))
        created_at = normalize_timestamp_utc(raw.get("created_at") or raw.get("account_created_at"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_TIMESTAMP", reason_description=str(exc))

    status = normalize_enum(raw.get("account_status") or "active")
    if status not in ALLOWED_ACCOUNT_STATUSES:
        return ValidationResult(
            False,
            reason_code="INVALID_ACCOUNT_STATUS",
            reason_description=f"Unsupported account_status: {status!r}",
        )
    try:
        legacy_blocked = normalize_bool(raw.get("legacy_blocked"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_BOOLEAN", reason_description=str(exc))

    return ValidationResult(
        True,
        normalized={
            "customer_id": cid,
            "full_name": normalize_text(raw.get("full_name")) or cid,
            "email": normalize_text(raw.get("email")).lower(),
            "phone": normalize_text(raw.get("phone")),
            "account_created_at": account_created_at,
            "account_status": status,
            "legacy_blocked": legacy_blocked,
            "country": normalize_text(raw.get("country")).upper() or "ID",
            "created_at": created_at,
        },
    )


def validate_device_row(raw: dict[str, Any], known_customers: set[str]) -> ValidationResult:
    did = normalize_id(raw.get("device_id"))
    if not did:
        return ValidationResult(False, reason_code="MISSING_DEVICE_ID", reason_description="device_id is required.")
    cid = normalize_id(raw.get("customer_id"))
    if not cid:
        return ValidationResult(False, reason_code="MISSING_CUSTOMER_ID", reason_description="customer_id is required.")
    if cid not in known_customers:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_CUSTOMER_REFERENCE",
            reason_description=f"customer_id {cid} does not exist in customers.",
        )
    fp = normalize_id(raw.get("device_fingerprint"))
    if not fp:
        return ValidationResult(
            False,
            reason_code="MISSING_DEVICE_FINGERPRINT",
            reason_description="device_fingerprint is required.",
        )
    try:
        first_seen_at = normalize_timestamp_utc(raw.get("first_seen_at"))
        last_seen_at = normalize_timestamp_utc(raw.get("last_seen_at"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_TIMESTAMP", reason_description=str(exc))
    if last_seen_at < first_seen_at:
        return ValidationResult(
            False,
            reason_code="INVALID_TIME_RANGE",
            reason_description="last_seen_at precedes first_seen_at.",
        )
    try:
        is_emulator = normalize_bool(raw.get("is_emulator"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_BOOLEAN", reason_description=str(exc))

    return ValidationResult(
        True,
        normalized={
            "device_id": did,
            "customer_id": cid,
            "device_fingerprint": fp,
            "device_type": normalize_text(raw.get("device_type")) or "Unknown",
            "first_seen_at": first_seen_at,
            "last_seen_at": last_seen_at,
            "is_emulator": is_emulator,
        },
    )


def validate_login_event_row(
    raw: dict[str, Any], known_customers: set[str], known_devices: set[str]
) -> ValidationResult:
    eid = normalize_id(raw.get("event_id"))
    if not eid:
        return ValidationResult(False, reason_code="MISSING_EVENT_ID", reason_description="event_id is required.")
    cid = normalize_id(raw.get("customer_id"))
    if not cid:
        return ValidationResult(False, reason_code="MISSING_CUSTOMER_ID", reason_description="customer_id is required.")
    if cid not in known_customers:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_CUSTOMER_REFERENCE",
            reason_description=f"customer_id {cid} does not exist in customers.",
        )
    did = normalize_id(raw.get("device_id"))
    if not did:
        return ValidationResult(
            False,
            reason_code="MISSING_DEVICE_ID",
            reason_description="device_id is required for login events.",
        )
    if did not in known_devices:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_DEVICE_REFERENCE",
            reason_description=f"device_id {did} does not exist in devices.",
        )
    try:
        event_timestamp = normalize_timestamp_utc(raw.get("event_timestamp"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_TIMESTAMP", reason_description=str(exc))

    login_status = normalize_login_status(raw.get("login_status"))
    if login_status not in ALLOWED_LOGIN_STATUSES:
        return ValidationResult(
            False,
            reason_code="INVALID_LOGIN_STATUS",
            reason_description=f"Unsupported login_status: {raw.get('login_status')!r}",
        )

    return ValidationResult(
        True,
        normalized={
            "event_id": eid,
            "customer_id": cid,
            "device_id": did,
            "event_type": normalize_enum(raw.get("event_type") or "login") or "login",
            "event_timestamp": event_timestamp,
            "login_status": login_status,
            "ip_address": normalize_text(raw.get("ip_address")),
            "location": normalize_text(raw.get("location")),
        },
    )


def validate_transaction_row(
    raw: dict[str, Any], known_customers: set[str], known_devices: set[str]
) -> ValidationResult:
    tid = normalize_id(raw.get("transaction_id"))
    if not tid:
        return ValidationResult(
            False,
            reason_code="MISSING_TRANSACTION_ID",
            reason_description="transaction_id is required.",
        )
    cid = normalize_id(raw.get("customer_id"))
    if not cid:
        return ValidationResult(False, reason_code="MISSING_CUSTOMER_ID", reason_description="customer_id is required.")
    if cid not in known_customers:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_CUSTOMER_REFERENCE",
            reason_description=f"customer_id {cid} does not exist in customers.",
        )
    did = normalize_id(raw.get("device_id"))
    if not did:
        return ValidationResult(
            False,
            reason_code="MISSING_DEVICE_ID",
            reason_description="device_id is required for transactions.",
        )
    if did not in known_devices:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_DEVICE_REFERENCE",
            reason_description=f"device_id {did} does not exist in devices.",
        )
    try:
        tx_timestamp = normalize_timestamp_utc(raw.get("transaction_timestamp"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_TIMESTAMP", reason_description=str(exc))

    tx_type = normalize_transaction_type(raw.get("transaction_type"))
    if tx_type not in ALLOWED_TRANSACTION_TYPES:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_TRANSACTION_TYPE",
            reason_description=f"Unsupported transaction_type: {raw.get('transaction_type')!r}",
        )

    raw_amount = normalize_text(raw.get("amount"))
    try:
        amount = Decimal(raw_amount).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return ValidationResult(
            False,
            reason_code="INVALID_AMOUNT",
            reason_description=f"Non-numeric transaction amount: {raw_amount!r}",
        )
    if amount <= Decimal("0.00"):
        return ValidationResult(
            False,
            reason_code="NEGATIVE_OR_ZERO_AMOUNT",
            reason_description=f"Transaction amount must be positive; got {amount}.",
        )

    status = normalize_enum(raw.get("status") or "successful")
    if status not in ALLOWED_TRANSACTION_STATUSES:
        return ValidationResult(
            False,
            reason_code="INVALID_TRANSACTION_STATUS",
            reason_description=f"Unsupported transaction status: {status!r}",
        )

    raw_currency = normalize_text(raw.get("currency")).upper()
    if raw_currency and (len(raw_currency) != 3 or not raw_currency.isalpha()):
        return ValidationResult(
            False,
            reason_code="INVALID_CURRENCY",
            reason_description=f"Currency must be a 3-letter ISO code; got {raw_currency!r}.",
        )
    currency = raw_currency or "IDR"

    return ValidationResult(
        True,
        normalized={
            "transaction_id": tid,
            "customer_id": cid,
            "device_id": did,
            "transaction_timestamp": tx_timestamp,
            "transaction_type": tx_type,
            "amount": amount,
            "currency": currency,
            "status": status,
            "merchant_id": normalize_id(raw.get("merchant_id")),
        },
    )


def validate_reviewed_outcome_row(raw: dict[str, Any], known_customers: set[str]) -> ValidationResult:
    rid = normalize_id(raw.get("review_id"))
    if not rid:
        return ValidationResult(False, reason_code="MISSING_REVIEW_ID", reason_description="review_id is required.")
    cid = normalize_id(raw.get("customer_id"))
    if not cid:
        return ValidationResult(False, reason_code="MISSING_CUSTOMER_ID", reason_description="customer_id is required.")
    if cid not in known_customers:
        return ValidationResult(
            False,
            reason_code="UNKNOWN_CUSTOMER_REFERENCE",
            reason_description=f"customer_id {cid} does not exist in customers.",
        )
    outcome = normalize_enum(raw.get("outcome"))
    if outcome not in ALLOWED_REVIEWED_OUTCOMES:
        return ValidationResult(
            False,
            reason_code="INVALID_REVIEW_OUTCOME",
            reason_description=f"Unsupported reviewed outcome: {outcome!r}",
        )
    try:
        reviewed_at = normalize_timestamp_utc(raw.get("reviewed_at"))
    except ValueError as exc:
        return ValidationResult(False, reason_code="INVALID_TIMESTAMP", reason_description=str(exc))

    if reviewed_at <= EVENT_PERIOD_END_UTC:
        return ValidationResult(
            False,
            reason_code="PRE_PERIOD_REVIEW_DATE",
            reason_description=(
                f"reviewed_at ({reviewed_at}) must be strictly after event period end ({EVENT_PERIOD_END_UTC})."
            ),
        )

    return ValidationResult(
        True,
        normalized={
            "review_id": rid,
            "customer_id": cid,
            "outcome": outcome,
            "reviewed_at": reviewed_at,
            "reviewer_id": normalize_id(raw.get("reviewer_id")) or "UNKNOWN",
            "review_notes": normalize_text(raw.get("review_notes")),
        },
    )

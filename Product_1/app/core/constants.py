"""Domain constants for RiskRadar."""

from enum import Enum


class UserRole(str, Enum):
    ANALYST = "analyst"
    ADMIN = "admin"


class RiskCategory(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class InvestigationStatus(str, Enum):
    OPEN = "open"
    UNDER_REVIEW = "under_review"
    CLOSED = "closed"


class InvestigationOutcome(str, Enum):
    CONFIRMED_FRAUD = "confirmed_fraud"
    CONFIRMED_LEGITIMATE = "confirmed_legitimate"
    INCONCLUSIVE = "inconclusive"
    REQUIRES_FOLLOW_UP = "requires_follow_up"


class ReviewedOutcomeValue(str, Enum):
    CONFIRMED_FRAUD = "confirmed_fraud"
    CONFIRMED_LEGITIMATE = "confirmed_legitimate"
    INCONCLUSIVE = "inconclusive"


ALLOWED_ACCOUNT_STATUSES = {"active", "restricted", "dormant", "closed"}
ALLOWED_LOGIN_STATUSES = {"success", "failed"}
ALLOWED_TRANSACTION_TYPES = {"top_up", "transfer", "wallet_purchase", "withdrawal"}
ALLOWED_TRANSACTION_STATUSES = {"successful", "pending", "failed", "reversed"}
ALLOWED_REVIEWED_OUTCOMES = {o.value for o in ReviewedOutcomeValue}

# Event period boundary: reviewed_outcomes must occur strictly after this UTC timestamp
EVENT_PERIOD_START_UTC = "2026-09-01T00:00:00Z"
EVENT_PERIOD_END_UTC = "2026-10-31T23:59:59Z"
DEFAULT_AS_OF_UTC = "2026-10-31T23:59:59Z"

# Required CSV headers for ingestion validation
REQUIRED_CSV_COLUMNS = {
    "customers": [
        "customer_id",
        "full_name",
        "email",
        "phone",
        "account_created_at",
        "account_status",
        "legacy_blocked",
        "country",
        "created_at",
    ],
    "devices": [
        "device_id",
        "customer_id",
        "device_fingerprint",
        "device_type",
        "first_seen_at",
        "last_seen_at",
        "is_emulator",
    ],
    "login_events": [
        "event_id",
        "customer_id",
        "device_id",
        "event_type",
        "event_timestamp",
        "login_status",
        "ip_address",
        "location",
    ],
    "transactions": [
        "transaction_id",
        "customer_id",
        "device_id",
        "transaction_timestamp",
        "transaction_type",
        "amount",
        "currency",
        "status",
        "merchant_id",
    ],
    "reviewed_outcomes": [
        "review_id",
        "customer_id",
        "outcome",
        "reviewed_at",
        "reviewer_id",
        "review_notes",
    ],
}

# Risk score thresholds (prioritization bands, NOT fraud probabilities)
RISK_CATEGORY_BANDS = [
    (80, 100, RiskCategory.CRITICAL.value),
    (60, 79, RiskCategory.HIGH.value),
    (30, 59, RiskCategory.MEDIUM.value),
    (0, 29, RiskCategory.LOW.value),
]

RISK_METHOD_VERSION = "risk-rules-v1.0"
FEATURE_VERSION = "features-v1.0"
ANOMALY_MODEL_VERSION = "isolation-forest-v1.0"
SCHEMA_VERSION = "1.0.0"

# Default assessment snapshots for historical risk trend
DEFAULT_HISTORY_CUTOFFS = [
    "2026-09-15T23:59:59Z",
    "2026-09-30T23:59:59Z",
    "2026-10-15T23:59:59Z",
    "2026-10-22T23:59:59Z",
    "2026-10-31T23:59:59Z",
]

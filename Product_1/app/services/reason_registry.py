"""Central versioned reason-code registry, feature dictionary, and scoring methodology metadata.

Single source of truth consumed by the risk engine, API, and frontend methodology page.
"""

from __future__ import annotations

from typing import Any

from app.core.constants import (
    ANOMALY_MODEL_VERSION,
    FEATURE_VERSION,
    RISK_CATEGORY_BANDS,
    RISK_METHOD_VERSION,
)


REASON_CODES: dict[str, dict[str, Any]] = {
    "FAILED_LOGIN_SPIKE": {
        "code": "FAILED_LOGIN_SPIKE",
        "label": "Repeated failed logins (24h)",
        "description": "Five or more failed login attempts were observed strictly within the 24 hours before the assessment cutoff.",
        "severity": "high",
        "points": 20,
        "rule_condition": "failed_logins_24h >= 5",
        "method_version": RISK_METHOD_VERSION,
    },
    "RAPID_TOPUPS": {
        "code": "RAPID_TOPUPS",
        "label": "Rapid top-up activity (1h)",
        "description": "Three or more wallet top-ups occurred within the single hour preceding the assessment cutoff.",
        "severity": "medium",
        "points": 15,
        "rule_condition": "topups_1h >= 3",
        "method_version": RISK_METHOD_VERSION,
    },
    "SUSPICIOUS_DEVICE_SEQUENCE": {
        "code": "SUSPICIOUS_DEVICE_SEQUENCE",
        "label": "New device + failed logins + high-value activity",
        "description": "A newly observed device (within 7 days) was followed by failed login attempt(s) and a high-value purchase, transfer, or withdrawal before the cutoff.",
        "severity": "critical",
        "points": 25,
        "rule_condition": "new_device_failed_login_high_value_seq == True",
        "method_version": RISK_METHOD_VERSION,
    },
    "HIGH_TOPUP_AMOUNT": {
        "code": "HIGH_TOPUP_AMOUNT",
        "label": "Elevated 24h top-up volume",
        "description": "Cumulative top-up amount in the preceding 24 hours exceeded the synthetic baseline threshold.",
        "severity": "medium",
        "points": 15,
        "rule_condition": "topup_amount_24h >= HIGH_TOPUP_24H_THRESHOLD",
        "method_version": RISK_METHOD_VERSION,
    },
    "RAPID_TRANSACTIONS": {
        "code": "RAPID_TRANSACTIONS",
        "label": "Rapid or clustered high-value transactions",
        "description": "Three or more transactions occurred within a 10-minute window in the preceding 24 hours, or two or more high-value transactions occurred within 24 hours.",
        "severity": "high",
        "points": 15,
        "rule_condition": "rapid_transactions_10m >= 3 OR high_value_transactions_24h >= 2",
        "method_version": RISK_METHOD_VERSION,
    },
    "SHARED_DEVICE_WITH_SIGNALS": {
        "code": "SHARED_DEVICE_WITH_SIGNALS",
        "label": "Shared device co-occurring with other risk signals",
        "description": "The account shares a device fingerprint with at least one other account AND triggered at least one independent risk rule. Shared device usage alone contributes 0 points.",
        "severity": "medium",
        "points": 10,
        "rule_condition": "shared_device_accounts >= 1 AND >= 1 other rule triggered",
        "method_version": RISK_METHOD_VERSION,
    },
}


FEATURE_DICTIONARY: list[dict[str, str]] = [
    {
        "name": "failed_logins_24h",
        "type": "integer",
        "window": "[as_of - 24h, as_of)",
        "description": "Count of distinct failed login events strictly before as_of within the preceding 24 hours.",
        "rationale": "Captures repeated access attempts or potential credential stuffing.",
    },
    {
        "name": "failed_logins_7d",
        "type": "integer",
        "window": "[as_of - 7d, as_of)",
        "description": "Count of distinct failed login events strictly before as_of within the preceding 7 days.",
        "rationale": "Captures sustained or recurring authentication friction.",
    },
    {
        "name": "new_devices_7d",
        "type": "integer",
        "window": "[as_of - 7d, as_of)",
        "description": "Count of customer devices whose first_seen_at falls within the 7 days preceding as_of.",
        "rationale": "Device novelty can signal account takeover or fresh environment setup.",
    },
    {
        "name": "unique_devices_30d",
        "type": "integer",
        "window": "[as_of - 30d, as_of)",
        "description": "Count of distinct devices used in login or transaction events in the 30 days preceding as_of.",
        "rationale": "Measures device churn across a month-long behavioral horizon.",
    },
    {
        "name": "shared_device_accounts",
        "type": "integer",
        "window": "< as_of",
        "description": "Count of distinct OTHER customer accounts sharing a device fingerprint observed before as_of.",
        "rationale": "Context signal only — legitimate family members share devices, so it contributes 0 points alone.",
    },
    {
        "name": "topups_1h",
        "type": "integer",
        "window": "[as_of - 1h, as_of)",
        "description": "Count of distinct top-up transactions in the single hour preceding as_of.",
        "rationale": "Flags rapid wallet funding bursts.",
    },
    {
        "name": "topup_amount_24h",
        "type": "float",
        "window": "[as_of - 24h, as_of)",
        "description": "Total amount (IDR) of top-up transactions within the 24 hours preceding as_of.",
        "rationale": "Detects unusually large short-term funding volume relative to baseline.",
    },
    {
        "name": "high_value_transactions_24h",
        "type": "integer",
        "window": "[as_of - 24h, as_of)",
        "description": "Count of transactions with amount >= HIGH_VALUE_TX_THRESHOLD within the 24 hours preceding as_of.",
        "rationale": "Highlights elevated financial exposure in a short window.",
    },
    {
        "name": "rapid_transactions_10m",
        "type": "integer",
        "window": "Max 10m rolling window in [as_of - 24h, as_of)",
        "description": "Maximum number of distinct transactions inside any 10-minute rolling window during the preceding 24 hours.",
        "rationale": "Identifies automated or frantic burst transaction behavior.",
    },
    {
        "name": "failed_login_to_purchase",
        "type": "boolean",
        "window": "[as_of - 7d, as_of)",
        "description": "True if a failed login preceded a purchase, transfer, or withdrawal within 2 hours (both strictly < as_of).",
        "rationale": "Detects suspicious access-to-spend sequences.",
    },
    {
        "name": "new_device_failed_login_high_value_seq",
        "type": "boolean",
        "window": "[as_of - 7d, as_of)",
        "description": "True if a newly seen device (7d) preceded failed login(s) and a high-value transaction, all strictly < as_of.",
        "rationale": "Captures the classic account-takeover escalation pattern.",
    },
    {
        "name": "event_count_total_prior",
        "type": "integer",
        "window": "< as_of",
        "description": "Total count of login and transaction events strictly before as_of.",
        "rationale": "Distinguishes no-activity / limited-history customers from active low-risk customers.",
    },
]

ANOMALY_FEATURE_COLUMNS = [
    "failed_logins_24h",
    "failed_logins_7d",
    "new_devices_7d",
    "unique_devices_30d",
    "shared_device_accounts",
    "topups_1h",
    "topup_amount_24h",
    "high_value_transactions_24h",
    "rapid_transactions_10m",
    "failed_login_to_purchase",
]


def get_category_for_score(score: float) -> str:
    s = max(0.0, min(100.0, score))
    for low, high, category in RISK_CATEGORY_BANDS:
        if low <= s <= high:
            return category
    return "low"


def get_methodology_payload(high_value_threshold: float, high_topup_24h_threshold: float, min_samples: int) -> dict[str, Any]:
    """Return full live methodology documentation directly from the backend."""
    return {
        "risk_method_version": RISK_METHOD_VERSION,
        "feature_version": FEATURE_VERSION,
        "anomaly_model_version": ANOMALY_MODEL_VERSION,
        "formula": "score = min(100, sum(triggered_rule_points))",
        "thresholds": {
            "high_value_tx_threshold_idr": high_value_threshold,
            "high_topup_24h_threshold_idr": high_topup_24h_threshold,
            "anomaly_min_samples": min_samples,
        },
        "risk_bands": [
            {"range": f"{low}-{high}", "category": cat, "interpretation": interp}
            for (low, high, cat), interp in zip(
                RISK_CATEGORY_BANDS,
                [
                    "Highest investigation priority — immediate analyst review.",
                    "Prioritize investigation.",
                    "Requires monitoring or targeted review.",
                    "Low investigation priority (not a guarantee of safety).",
                ],
            )
        ],
        "reason_codes": list(REASON_CODES.values()),
        "features": FEATURE_DICTIONARY,
        "safeguards": [
            "Shared-device usage alone contributes 0 risk points (supports legitimate family sharing).",
            "legacy_blocked is an unverified historical operational flag and contributes 0 risk points.",
            "Missing observations or no prior activity are surfaced via observation_status rather than treated as verified zero-risk.",
            "Post-period reviewed_outcomes are strictly excluded from historical feature and score generation.",
            "All scores are operational investigation priorities, NOT calibrated fraud probabilities.",
            "Repeated ingestion or duplicated event IDs do not inflate feature counts or rule points.",
        ],
        "anomaly_detection": {
            "algorithm": "scikit-learn IsolationForest",
            "parameters": {"n_estimators": 100, "contamination": "auto", "random_state": 42},
            "scaling": "StandardScaler fit on point-in-time feature matrix at as_of",
            "features_used": ANOMALY_FEATURE_COLUMNS,
            "unavailable_condition": f"Fewer than {min_samples} customers with prior activity (< as_of).",
            "interpretation": "Relative 0-100 anomaly ranking score. Unusual behavior does not equate to fraud.",
        },
        "limitations": [
            "Dataset is synthetic and does not represent real customer populations or true fraud prevalence.",
            "Reviewed outcomes are sparse (40 cases) and occur post-period; conventional precision, recall, or accuracy claims would be misleading.",
            "Rule weights are deterministic operational heuristics tuned to the assessment scenario, not statistically calibrated probabilities.",
            "No real-time streaming, automatic account blocking, or external payment/identity integrations are included.",
        ],
    }

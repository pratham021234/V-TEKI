"""Central versioned reason-code & scoring rule registry (R01–R06).

Single source of truth consumed by the risk engine, API, UI, docs, and tests.
"""

from __future__ import annotations

from typing import Any

from app.core.constants import (
    ANOMALY_MODEL_VERSION,
    FEATURE_VERSION,
    RISK_CATEGORY_BANDS,
    RISK_METHOD_VERSION,
)


HIGH_TOPUP_THRESHOLD_VERSION = "topup-24h-baseline-v1.0"

# Ordered R01–R06 definitions
REASON_CODES: dict[str, dict[str, Any]] = {
    "FAILED_LOGIN_SPIKE": {
        "rule_id": "R01",
        "code": "FAILED_LOGIN_SPIKE",
        "label": "Repeated failed logins (24h)",
        "title": "Repeated failed logins (24h)",
        "description": "Repeated failed login activity detected within the 24-hour window preceding the cutoff.",
        "trigger_definition": "failed_logins_24h >= 5",
        "severity": "high",
        "points": 20,
        "required_features": ["failed_logins_24h"],
        "required_feature_availability": "event_timestamp < as_of",
        "evidence_method": "Collect distinct failed login event_ids in [as_of - 24h, as_of).",
        "observation_window": "[as_of - 24h, as_of)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 1,
        "active": True,
        "next_verification_step": "Verify IP addresses, device novelty, and whether the customer triggered a password reset or support ticket.",
    },
    "RAPID_TOPUPS": {
        "rule_id": "R02",
        "code": "RAPID_TOPUPS",
        "label": "Rapid top-up activity (1h)",
        "title": "Rapid top-up activity (1h)",
        "description": "Top-up frequency exceeded the configured threshold within the preceding 1-hour window.",
        "trigger_definition": "topups_1h >= 3",
        "severity": "medium",
        "points": 15,
        "required_features": ["topups_1h"],
        "required_feature_availability": "successful top_up transactions < as_of",
        "evidence_method": "Collect distinct successful top-up transaction_ids in [as_of - 1h, as_of).",
        "observation_window": "[as_of - 1h, as_of)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 2,
        "active": True,
        "next_verification_step": "Confirm funding instrument ownership and check for corresponding rapid cash-out or merchant spend.",
    },
    "SUSPICIOUS_DEVICE_SEQUENCE": {
        "rule_id": "R03",
        "code": "SUSPICIOUS_DEVICE_SEQUENCE",
        "label": "New device + failed logins + high-value activity",
        "title": "New device + failed logins + high-value activity",
        "description": "A newly observed device was followed by failed login activity and high-value spending before the cutoff.",
        "trigger_definition": "new_device_failed_login_high_value_seq == True",
        "severity": "critical",
        "points": 25,
        "required_features": ["new_device_failed_login_high_value_seq"],
        "required_feature_availability": "devices, login_events, and successful spend transactions < as_of",
        "evidence_method": "Trace new device_id (7d), subsequent failed login event_ids, and subsequent high-value successful spend transaction_ids.",
        "observation_window": "[as_of - 7d, as_of)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 3,
        "active": True,
        "next_verification_step": "Inspect device fingerprint and emulator flag; confirm whether the customer recently changed devices or authorized the high-value transaction.",
    },
    "HIGH_TOPUP_AMOUNT": {
        "rule_id": "R04",
        "code": "HIGH_TOPUP_AMOUNT",
        "label": "Elevated 24h top-up volume",
        "title": "Elevated 24h top-up volume",
        "description": "Cumulative successful top-up amount in the preceding 24 hours met or exceeded the static synthetic baseline threshold.",
        "trigger_definition": "topup_amount_24h >= 1,000,000 IDR",
        "severity": "medium",
        "points": 15,
        "required_features": ["topup_amount_24h"],
        "required_feature_availability": "successful top_up transactions < as_of (Decimal sum)",
        "evidence_method": "Sum Decimal amounts of successful top-ups in [as_of - 24h, as_of).",
        "observation_window": "[as_of - 24h, as_of)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 4,
        "active": True,
        "next_verification_step": "Compare cumulative 24h funding against the customer's historical monthly spending pattern.",
    },
    "RAPID_TRANSACTIONS": {
        "rule_id": "R05",
        "code": "RAPID_TRANSACTIONS",
        "label": "Rapid transaction burst (10m)",
        "title": "Rapid transaction burst (10m)",
        "description": "Multiple rapid transactions were observed within a 10-minute rolling window during the preceding 24 hours.",
        "trigger_definition": "rapid_transactions_10m >= 3",
        "severity": "high",
        "points": 15,
        "required_features": ["rapid_transactions_10m"],
        "required_feature_availability": "transactions in [as_of - 24h, as_of)",
        "evidence_method": "Identify the densest rolling 10-minute transaction cluster within [as_of - 24h, as_of).",
        "observation_window": "Rolling 10m in [as_of - 24h, as_of)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 5,
        "active": True,
        "next_verification_step": "Review merchant diversity, transaction spacing, and device consistency across the 10-minute burst.",
    },
    "SHARED_DEVICE_WITH_SIGNALS": {
        "rule_id": "R06",
        "code": "SHARED_DEVICE_WITH_SIGNALS",
        "label": "Shared device co-occurring with other risk signals",
        "title": "Shared device co-occurring with other risk signals",
        "description": "Shared-device evidence is present alongside at least one other qualifying risk signal. Shared device usage alone contributes zero points.",
        "trigger_definition": "shared_device_accounts >= 1 AND >= 1 other qualifying rule (R01–R05) triggered",
        "severity": "medium",
        "points": 10,
        "required_features": ["shared_device_accounts"],
        "required_feature_availability": "devices observed strictly < as_of",
        "evidence_method": "List distinct peer customer_ids sharing a device_fingerprint strictly < as_of alongside co-occurring rule IDs.",
        "observation_window": "< as_of (co-occurring with R01–R05)",
        "rule_version": RISK_METHOD_VERSION,
        "display_order": 6,
        "active": True,
        "next_verification_step": "Distinguish legitimate household sharing from multi-account rings by inspecting peer account histories and contact overlap.",
    },
}


FEATURE_DICTIONARY: list[dict[str, str]] = [
    {"name": "failed_logins_24h", "type": "integer", "window": "[as_of - 24h, as_of)", "description": "Count of distinct failed login events strictly before as_of within 24h.", "rationale": "Repeated access attempts."},
    {"name": "failed_logins_7d", "type": "integer", "window": "[as_of - 7d, as_of)", "description": "Count of distinct failed login events strictly before as_of within 7d.", "rationale": "Sustained authentication friction."},
    {"name": "new_devices_7d", "type": "integer", "window": "[as_of - 7d, as_of)", "description": "Count of customer devices first seen in the preceding 7d.", "rationale": "Device novelty."},
    {"name": "unique_devices_30d", "type": "integer", "window": "[as_of - 30d, as_of)", "description": "Distinct devices used in events during preceding 30d.", "rationale": "Device churn."},
    {"name": "shared_device_accounts", "type": "integer", "window": "< as_of", "description": "Distinct other customer accounts sharing a device fingerprint strictly < as_of.", "rationale": "Context only — 0 pts alone."},
    {"name": "topups_1h", "type": "integer", "window": "[as_of - 1h, as_of)", "description": "Count of successful top-up transactions in preceding 1h.", "rationale": "Rapid wallet funding."},
    {"name": "topup_amount_24h", "type": "float", "window": "[as_of - 24h, as_of)", "description": "Decimal-safe sum of successful top-up amounts (IDR) in preceding 24h.", "rationale": "Elevated funding volume."},
    {"name": "high_value_transactions_24h", "type": "integer", "window": "[as_of - 24h, as_of)", "description": "Transactions >= static 500,000 IDR threshold in preceding 24h.", "rationale": "High monetary exposure."},
    {"name": "rapid_transactions_10m", "type": "integer", "window": "Rolling 10m in [as_of - 24h, as_of)", "description": "Max transactions in any 10-minute rolling window over preceding 24h.", "rationale": "Burst transaction activity."},
    {"name": "failed_login_to_purchase", "type": "boolean", "window": "[as_of - 7d, as_of)", "description": "Failed login within 2h before a successful spend transaction.", "rationale": "Access-to-spend sequence."},
    {"name": "new_device_failed_login_high_value_seq", "type": "boolean", "window": "[as_of - 7d, as_of)", "description": "New device (7d) followed by failed login(s) and high-value successful spend.", "rationale": "Escalation pattern."},
    {"name": "event_count_total_prior", "type": "integer", "window": "< as_of", "description": "Total distinct events strictly < as_of.", "rationale": "History-sufficiency indicator."},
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

BAND_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def get_category_for_score(score: float | int) -> str:
    s = max(0.0, min(100.0, float(score)))
    for low, high, category in RISK_CATEGORY_BANDS:
        if low <= s <= high:
            return category
    return "low"


def derive_assessment_status(observation_status: str | None) -> str:
    """Map feature observation coverage to Prompt 05 assessment status (separate from risk band)."""
    if observation_status == "sufficient":
        return "assessed"
    if observation_status in {"limited_history", "missing_device_info"}:
        return "limited"
    return "unassessed"


def get_scoring_registry_payload(high_value_threshold: float, high_topup_24h_threshold: float) -> dict[str, Any]:
    """Return ordered central scoring rule registry R01–R06."""
    rules = sorted(REASON_CODES.values(), key=lambda r: r["display_order"])
    return {
        "scoring_version": RISK_METHOD_VERSION,
        "feature_version": FEATURE_VERSION,
        "high_topup_threshold_version": HIGH_TOPUP_THRESHOLD_VERSION,
        "high_topup_24h_threshold_idr": high_topup_24h_threshold,
        "high_value_tx_threshold_idr": high_value_threshold,
        "score_range": {"min": 0, "max": 100, "cap": 100, "type": "integer"},
        "risk_bands": [
            {"range": f"{low}-{high}", "band": cat}
            for low, high, cat in RISK_CATEGORY_BANDS
        ],
        "assessment_statuses": ["assessed", "limited", "unassessed"],
        "safeguards": {
            "shared_device_alone_points": 0,
            "legacy_blocked_points": 0,
            "missing_data_points": 0,
            "reviewed_outcomes_used": False,
        },
        "rule_count": len(rules),
        "rules": rules,
    }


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
            "high_topup_threshold_version": HIGH_TOPUP_THRESHOLD_VERSION,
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
        "reason_codes": sorted(REASON_CODES.values(), key=lambda r: r["display_order"]),
        "features": FEATURE_DICTIONARY,
        "safeguards": [
            "Shared-device usage alone contributes 0 risk points (supports legitimate family sharing).",
            "legacy_blocked is an unverified historical operational flag and contributes 0 risk points.",
            "Missing observations or no prior activity are surfaced via assessment_status rather than treated as verified zero-risk.",
            "Post-period reviewed_outcomes are strictly excluded from historical feature and score generation.",
            "All scores are operational investigation priorities, NOT calibrated fraud probabilities.",
            "Repeated ingestion or duplicated event IDs do not inflate feature counts or rule points.",
        ],
        "anomaly_detection": {
            "algorithm": "scikit-learn IsolationForest",
            "model_version": ANOMALY_MODEL_VERSION,
            "parameters": {"n_estimators": 200, "contamination": 0.05, "random_state": 42},
            "scaling": "StandardScaler fit strictly on training population at training_cutoff",
            "features_used": [
                "failed_logins_24h",
                "failed_logins_7d",
                "new_devices_7d",
                "unique_devices_30d",
                "shared_device_accounts",
                "topups_1h",
                "topup_amount_24h",
                "high_value_transactions_24h",
                "rapid_transactions_10m",
                "event_count_total_prior",
            ],
            "evaluation_mode": "in_sample_descriptive_ranking",
            "unavailable_condition": f"Fewer than {min_samples} customers with prior activity (< as_of).",
            "interpretation": "Anomaly score = relative statistical unusualness under the fitted model (0-100). It is NOT a probability of fraud.",
        },
        "limitations": [
            "Dataset is synthetic and does not represent real customer populations or true fraud prevalence.",
            "Reviewed outcomes are sparse (40 cases) and occur post-period; conventional precision, recall, or accuracy claims would be misleading.",
            "Rule weights are deterministic operational heuristics tuned to the assessment scenario, not statistically calibrated probabilities.",
            "No real-time streaming, automatic account blocking, or external payment/identity integrations are included.",
        ],
    }

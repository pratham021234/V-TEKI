"""Deterministic explainable risk scoring engine with versioned reason codes and safeguards."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import DEFAULT_HISTORY_CUTOFFS, FEATURE_VERSION, RISK_METHOD_VERSION
from app.core.exceptions import NotFoundError
from app.models.customer import Customer
from app.models.risk_snapshot import FeatureSnapshot, RiskReason, RiskSnapshot
from app.services.audit_service import record_audit
from app.services.feature_service import generate_and_persist_features, generate_features_batch
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import REASON_CODES, get_category_for_score


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def evaluate_rules(
    features: dict[str, Any],
    evidence: dict[str, Any] | None = None,
    *,
    high_topup_24h_threshold: float = 1_000_000.0,
    high_value_tx_threshold: float = 500_000.0,
) -> dict[str, Any]:
    """Pure deterministic additive scoring function.

    Safeguards enforced by construction:
      - Shared device alone adds 0 points and emits no reason code.
      - legacy_blocked is not accepted as an input and adds 0 points.
      - Score is strictly capped to [0, 100].
    """
    ev = evidence or {}
    triggered: list[dict[str, Any]] = []

    failed_24h = int(features.get("failed_logins_24h", 0))
    if failed_24h >= 5:
        meta = REASON_CODES["FAILED_LOGIN_SPIKE"]
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "failed_logins_24h": failed_24h,
                "threshold": 5,
                "event_ids": list(dict.fromkeys(ev.get("failed_logins_24h_ids", []))),
            },
        })

    topups_1h = int(features.get("topups_1h", 0))
    if topups_1h >= 3:
        meta = REASON_CODES["RAPID_TOPUPS"]
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "topups_1h": topups_1h,
                "threshold": 3,
                "transaction_ids": list(dict.fromkeys(ev.get("topups_1h_ids", []))),
            },
        })

    if bool(features.get("new_device_failed_login_high_value_seq", False)):
        meta = REASON_CODES["SUSPICIOUS_DEVICE_SEQUENCE"]
        seq_ev = ev.get("suspicious_device_sequence", {})
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "new_device_failed_login_high_value_seq": True,
                "device_ids": list(dict.fromkeys(seq_ev.get("device_ids", []))),
                "login_event_ids": list(dict.fromkeys(seq_ev.get("login_event_ids", []))),
                "transaction_ids": list(dict.fromkeys(seq_ev.get("transaction_ids", []))),
            },
        })

    topup_amt_24h = float(features.get("topup_amount_24h", 0.0))
    if topup_amt_24h >= high_topup_24h_threshold:
        meta = REASON_CODES["HIGH_TOPUP_AMOUNT"]
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "topup_amount_24h": topup_amt_24h,
                "threshold": high_topup_24h_threshold,
                "transaction_ids": list(dict.fromkeys(ev.get("topups_24h_ids", []))),
            },
        })

    rapid_10m = int(features.get("rapid_transactions_10m", 0))
    hv_24h = int(features.get("high_value_transactions_24h", 0))
    if rapid_10m >= 3 or hv_24h >= 2:
        meta = REASON_CODES["RAPID_TRANSACTIONS"]
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "rapid_transactions_10m": rapid_10m,
                "high_value_transactions_24h": hv_24h,
                "high_value_threshold": high_value_tx_threshold,
                "rapid_tx_ids": list(dict.fromkeys(ev.get("rapid_10m_tx_ids", []))),
                "high_value_tx_ids": list(dict.fromkeys(ev.get("high_value_24h_ids", []))),
            },
        })

    # Safeguard: shared device contributes points ONLY when at least one independent rule triggered
    shared_accounts = int(features.get("shared_device_accounts", 0))
    if shared_accounts >= 1 and len(triggered) > 0:
        meta = REASON_CODES["SHARED_DEVICE_WITH_SIGNALS"]
        triggered.append({
            "code": meta["code"],
            "label": meta["label"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": float(meta["points"]),
            "evidence": {
                "shared_device_accounts": shared_accounts,
                "shared_device_ids": list(dict.fromkeys(ev.get("shared_device_ids", []))),
                "shared_account_ids": list(dict.fromkeys(ev.get("shared_account_ids", []))),
                "co_occurring_reason_codes": [r["code"] for r in triggered],
            },
        })

    raw_total = sum(r["points"] for r in triggered)
    score = round(min(100.0, max(0.0, raw_total)), 2)
    category = get_category_for_score(score)

    return {
        "score": score,
        "raw_score_uncapped": round(raw_total, 2),
        "category": category,
        "reasons": triggered,
        "reason_codes": [r["code"] for r in triggered],
        "method_version": RISK_METHOD_VERSION,
        "feature_version": FEATURE_VERSION,
        "requires_human_review": True,
    }


def _persist_risk_snapshot(
    db: Session,
    *,
    feature_snap: FeatureSnapshot,
    feature_payload: dict[str, Any],
    score_result: dict[str, Any],
    method_version: str,
) -> RiskSnapshot:
    now = _utc_now()
    existing = db.execute(
        select(RiskSnapshot).where(
            RiskSnapshot.customer_id == feature_snap.customer_id,
            RiskSnapshot.as_of == feature_snap.as_of,
            RiskSnapshot.method_version == method_version,
        )
    ).scalar_one_or_none()

    if existing is None:
        snap = RiskSnapshot(
            customer_id=feature_snap.customer_id,
            feature_snapshot_id=feature_snap.id,
            as_of=feature_snap.as_of,
            method_version=method_version,
            feature_version=feature_snap.feature_version,
            score=score_result["score"],
            category=score_result["category"],
            observation_status=feature_payload["observation_status"],
            requires_human_review=True,
            computed_at=now,
        )
        db.add(snap)
        db.flush()
    else:
        snap = existing
        snap.feature_snapshot_id = feature_snap.id
        snap.feature_version = feature_snap.feature_version
        snap.score = score_result["score"]
        snap.category = score_result["category"]
        snap.observation_status = feature_payload["observation_status"]
        snap.requires_human_review = True
        snap.computed_at = now
        # Replace reasons cleanly for this snapshot key
        for old_r in list(snap.reasons):
            db.delete(old_r)
        db.flush()

    for r in score_result["reasons"]:
        db.add(
            RiskReason(
                risk_snapshot_id=snap.id,
                reason_code=r["code"],
                label=r["label"],
                description=r["description"],
                severity=r["severity"],
                points=r["points"],
                evidence_json=json.dumps(r["evidence"]),
            )
        )
    db.flush()
    return snap


def score_customer(
    db: Session,
    *,
    customer_id: str,
    as_of: str,
    method_version: str = RISK_METHOD_VERSION,
    actor: str = "system",
    actor_role: str = "analyst",
    commit: bool = True,
) -> dict[str, Any]:
    """Compute point-in-time features, score deterministically, and persist RiskSnapshot."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of)
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    feature_snap, feature_payload = generate_and_persist_features(
        db, customer_id=customer_id, as_of=as_of_utc, commit=False
    )
    score_result = evaluate_rules(
        feature_payload["features"],
        feature_payload["evidence"],
        high_topup_24h_threshold=settings.high_topup_24h_threshold,
        high_value_tx_threshold=settings.high_value_tx_threshold,
    )
    risk_snap = _persist_risk_snapshot(
        db,
        feature_snap=feature_snap,
        feature_payload=feature_payload,
        score_result=score_result,
        method_version=method_version,
    )
    if commit:
        db.commit()
        db.refresh(risk_snap)

    return serialize_risk_snapshot(risk_snap, feature_payload["features"], feature_payload["missing_data_flags"])


def score_batch(
    db: Session,
    *,
    as_of: str,
    method_version: str = RISK_METHOD_VERSION,
    customer_ids: list[str] | None = None,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    """Score all (or selected) customers strictly as of `as_of` and persist snapshots."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of)

    feature_pairs = generate_features_batch(db, as_of=as_of_utc, customer_ids=customer_ids, commit=False)
    counts: dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    observation_counts: dict[str, int] = {}

    for feature_snap, feature_payload in feature_pairs:
        score_result = evaluate_rules(
            feature_payload["features"],
            feature_payload["evidence"],
            high_topup_24h_threshold=settings.high_topup_24h_threshold,
            high_value_tx_threshold=settings.high_value_tx_threshold,
        )
        _persist_risk_snapshot(
            db,
            feature_snap=feature_snap,
            feature_payload=feature_payload,
            score_result=score_result,
            method_version=method_version,
        )
        counts[score_result["category"]] = counts.get(score_result["category"], 0) + 1
        obs = feature_payload["observation_status"]
        observation_counts[obs] = observation_counts.get(obs, 0) + 1

    summary = {
        "as_of": as_of_utc,
        "method_version": method_version,
        "feature_version": settings.feature_version,
        "customers_scored": len(feature_pairs),
        "category_distribution": counts,
        "observation_status_distribution": observation_counts,
    }
    record_audit(
        db,
        action="batch_risk_scoring",
        actor=actor,
        actor_role=actor_role,
        entity_type="risk_batch",
        entity_id=as_of_utc,
        details=summary,
    )
    db.commit()
    return summary


def seed_default_history(db: Session, *, actor: str = "system", actor_role: str = "admin") -> list[dict[str, Any]]:
    """Score the population across standard historical cutoffs for trend charts."""
    summaries = []
    for cutoff in DEFAULT_HISTORY_CUTOFFS:
        summaries.append(score_batch(db, as_of=cutoff, actor=actor, actor_role=actor_role))
    return summaries


def serialize_risk_snapshot(
    snap: RiskSnapshot,
    features: dict[str, Any] | None = None,
    missing_flags: list[str] | None = None,
) -> dict[str, Any]:
    reasons = [
        {
            "code": r.reason_code,
            "label": r.label,
            "description": r.description,
            "severity": r.severity,
            "points": r.points,
            "evidence": json.loads(r.evidence_json) if r.evidence_json else {},
        }
        for r in sorted(snap.reasons, key=lambda x: (-x.points, x.reason_code))
    ]
    return {
        "snapshot_id": snap.id,
        "customer_id": snap.customer_id,
        "score": snap.score,
        "category": snap.category,
        "reasons": reasons,
        "reason_codes": [r["code"] for r in reasons],
        "method_version": snap.method_version,
        "feature_version": snap.feature_version,
        "as_of": snap.as_of,
        "observation_status": snap.observation_status,
        "missing_data_flags": missing_flags if missing_flags is not None else [],
        "features": features if features is not None else {},
        "requires_human_review": snap.requires_human_review,
        "disclaimer": "Risk score represents operational investigation priority, NOT a fraud probability.",
        "computed_at": snap.computed_at,
    }


def get_customer_risk_detail(db: Session, customer_id: str, as_of: str | None = None) -> dict[str, Any]:
    """Return latest (or as_of) risk explanation plus full historical score trend."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    history_snaps = db.execute(
        select(RiskSnapshot)
        .where(RiskSnapshot.customer_id == customer_id)
        .order_by(RiskSnapshot.as_of.asc())
    ).scalars().all()

    if not history_snaps:
        raise NotFoundError(
            f"No risk snapshots exist yet for '{customer_id}'. Run scoring first.",
            error_code="risk_snapshot_not_found",
        )

    target: RiskSnapshot | None = None
    if as_of:
        target_as_of = normalize_timestamp_utc(as_of)
        target = next((s for s in history_snaps if s.as_of == target_as_of), None)
        if target is None:
            # Score deterministically on demand if requested cutoff wasn't precomputed
            return {
                "current": score_customer(db, customer_id=customer_id, as_of=target_as_of),
                "history": [
                    {
                        "snapshot_id": s.id,
                        "as_of": s.as_of,
                        "score": s.score,
                        "category": s.category,
                        "method_version": s.method_version,
                        "observation_status": s.observation_status,
                    }
                    for s in db.execute(
                        select(RiskSnapshot)
                        .where(RiskSnapshot.customer_id == customer_id)
                        .order_by(RiskSnapshot.as_of.asc())
                    ).scalars().all()
                ],
            }
    else:
        target = history_snaps[-1]

    f_snap = db.get(FeatureSnapshot, target.feature_snapshot_id)
    features = json.loads(f_snap.features_json) if f_snap else {}
    missing_flags = json.loads(f_snap.missing_data_flags_json) if f_snap else []

    current = serialize_risk_snapshot(target, features, missing_flags)
    history = [
        {
            "snapshot_id": s.id,
            "as_of": s.as_of,
            "score": s.score,
            "category": s.category,
            "method_version": s.method_version,
            "observation_status": s.observation_status,
        }
        for s in history_snaps
    ]
    return {"current": current, "history": history}

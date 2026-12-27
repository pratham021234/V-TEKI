"""Deterministic explainable risk scoring engine (R01–R06) with immutable snapshot versioning."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import DEFAULT_HISTORY_CUTOFFS, FEATURE_VERSION, RISK_METHOD_VERSION
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.models.customer import Customer
from app.models.risk_snapshot import FeatureSnapshot, RiskReason, RiskSnapshot
from app.services.audit_service import record_audit
from app.services.feature_service import generate_and_persist_features, generate_features_batch
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import (
    REASON_CODES,
    derive_assessment_status,
    get_category_for_score,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _base_version(method_version: str) -> str:
    return method_version.split("+rev", 1)[0]


def _next_revision_version(db: Session, customer_id: str, as_of_utc: str, method_version: str) -> str:
    """Create a non-overwriting revision version tag so prior snapshots remain intact."""
    base = _base_version(method_version)
    existing_versions = db.execute(
        select(RiskSnapshot.method_version).where(
            RiskSnapshot.customer_id == customer_id,
            RiskSnapshot.as_of == as_of_utc,
        )
    ).scalars().all()
    max_rev = 1
    for v in existing_versions:
        if v.startswith(f"{base}+rev"):
            try:
                max_rev = max(max_rev, int(v.split("+rev", 1)[1]))
            except ValueError:
                continue
    return f"{base}+rev{max_rev + 1}"


def evaluate_rules(
    features: dict[str, Any],
    evidence: dict[str, Any] | None = None,
    *,
    high_topup_24h_threshold: float = 1_000_000.0,
    high_value_tx_threshold: float = 500_000.0,
    method_version: str = RISK_METHOD_VERSION,
    feature_version: str = FEATURE_VERSION,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Pure deterministic additive scoring function implementing R01–R06.

    Safeguards enforced by construction:
      - Missing or None feature values never trigger risk points.
      - Shared device alone (R06 without any R01–R05) contributes 0 points.
      - legacy_blocked is never accepted as an input and contributes 0 points.
      - Each rule triggers at most once; final integer score is strictly capped at 100.
    """
    ev = evidence or {}
    windows = ev.get("windows", {})
    triggered: list[dict[str, Any]] = []
    not_triggered: list[dict[str, Any]] = []
    unavailable_features: list[str] = []

    def _get_num(name: str) -> float | None:
        val = features.get(name)
        if val is None or isinstance(val, bool):
            unavailable_features.append(name)
            return None
        return float(val)

    def _get_bool(name: str) -> bool | None:
        val = features.get(name)
        if val is None:
            unavailable_features.append(name)
            return None
        return bool(val)

    def _emit_triggered(
        meta: dict[str, Any],
        *,
        observed_value: Any,
        threshold: Any,
        feature_name: str,
        evidence_refs: dict[str, Any],
        window_label: str,
    ) -> None:
        triggered.append({
            "rule_id": meta["rule_id"],
            "code": meta["code"],
            "label": meta["label"],
            "title": meta["title"],
            "description": meta["description"],
            "severity": meta["severity"],
            "points": int(meta["points"]),
            "trigger_condition": meta["trigger_definition"],
            "feature_name": feature_name,
            "observed_value": observed_value,
            "threshold": threshold,
            "observation_window": window_label,
            "as_of": as_of,
            "rule_version": method_version,
            "next_verification_step": meta["next_verification_step"],
            "evidence": {
                "rule_id": meta["rule_id"],
                "feature_name": feature_name,
                "observed_value": observed_value,
                "threshold": threshold,
                "observation_window": window_label,
                "as_of": as_of,
                "rule_version": method_version,
                **evidence_refs,
            },
        })

    def _emit_inactive(meta: dict[str, Any], observed_value: Any, threshold: Any) -> None:
        not_triggered.append({
            "rule_id": meta["rule_id"],
            "code": meta["code"],
            "title": meta["title"],
            "observed_value": observed_value,
            "threshold": threshold,
            "points": 0,
            "status": "unavailable" if observed_value is None else "not_triggered",
        })

    # R01 — Repeated failed logins (24h >= 5) -> +20
    m1 = REASON_CODES["FAILED_LOGIN_SPIKE"]
    failed_24h = _get_num("failed_logins_24h")
    if failed_24h is not None and failed_24h >= 5:
        _emit_triggered(
            m1,
            observed_value=int(failed_24h),
            threshold=5,
            feature_name="failed_logins_24h",
            evidence_refs={"event_ids": list(dict.fromkeys(ev.get("failed_logins_24h_ids", [])))},
            window_label=f"[{windows.get('24h_start', 'as_of-24h')}, {windows.get('as_of_exclusive', as_of or 'as_of')})",
        )
    else:
        _emit_inactive(m1, None if failed_24h is None else int(failed_24h), 5)

    # R02 — Rapid top-ups (1h >= 3) -> +15
    m2 = REASON_CODES["RAPID_TOPUPS"]
    topups_1h = _get_num("topups_1h")
    if topups_1h is not None and topups_1h >= 3:
        _emit_triggered(
            m2,
            observed_value=int(topups_1h),
            threshold=3,
            feature_name="topups_1h",
            evidence_refs={"transaction_ids": list(dict.fromkeys(ev.get("topups_1h_ids", [])))},
            window_label=f"[{windows.get('1h_start', 'as_of-1h')}, {windows.get('as_of_exclusive', as_of or 'as_of')})",
        )
    else:
        _emit_inactive(m2, None if topups_1h is None else int(topups_1h), 3)

    # R03 — Suspicious new-device sequence -> +25
    m3 = REASON_CODES["SUSPICIOUS_DEVICE_SEQUENCE"]
    seq_val = _get_bool("new_device_failed_login_high_value_seq")
    if seq_val is True:
        seq_ev = ev.get("suspicious_device_sequence", {})
        _emit_triggered(
            m3,
            observed_value=True,
            threshold=True,
            feature_name="new_device_failed_login_high_value_seq",
            evidence_refs={
                "device_ids": list(dict.fromkeys(seq_ev.get("device_ids", []))),
                "login_event_ids": list(dict.fromkeys(seq_ev.get("login_event_ids", []))),
                "transaction_ids": list(dict.fromkeys(seq_ev.get("transaction_ids", []))),
                "high_value_tx_threshold_idr": high_value_tx_threshold,
            },
            window_label=f"[{windows.get('7d_start', 'as_of-7d')}, {windows.get('as_of_exclusive', as_of or 'as_of')})",
        )
    else:
        _emit_inactive(m3, seq_val, True)

    # R04 — Unusually high 24h top-up amount -> +15
    m4 = REASON_CODES["HIGH_TOPUP_AMOUNT"]
    topup_amt = _get_num("topup_amount_24h")
    if topup_amt is not None and topup_amt >= high_topup_24h_threshold:
        _emit_triggered(
            m4,
            observed_value=round(topup_amt, 2),
            threshold=round(high_topup_24h_threshold, 2),
            feature_name="topup_amount_24h",
            evidence_refs={
                "topup_amount_24h_decimal": ev.get("topup_amount_24h_decimal", f"{topup_amt:.2f}"),
                "transaction_ids": list(dict.fromkeys(ev.get("topups_24h_ids", []))),
            },
            window_label=f"[{windows.get('24h_start', 'as_of-24h')}, {windows.get('as_of_exclusive', as_of or 'as_of')})",
        )
    else:
        _emit_inactive(m4, None if topup_amt is None else round(topup_amt, 2), round(high_topup_24h_threshold, 2))

    # R05 — Rapid suspicious transactions (10m rolling >= 3) -> +15
    m5 = REASON_CODES["RAPID_TRANSACTIONS"]
    rapid_10m = _get_num("rapid_transactions_10m")
    if rapid_10m is not None and rapid_10m >= 3:
        _emit_triggered(
            m5,
            observed_value=int(rapid_10m),
            threshold=3,
            feature_name="rapid_transactions_10m",
            evidence_refs={"rapid_tx_ids": list(dict.fromkeys(ev.get("rapid_10m_tx_ids", [])))},
            window_label=f"Rolling 10m in [{windows.get('24h_start', 'as_of-24h')}, {windows.get('as_of_exclusive', as_of or 'as_of')})",
        )
    else:
        _emit_inactive(m5, None if rapid_10m is None else int(rapid_10m), 3)

    # R06 — Shared device ONLY when at least one qualifying rule (R01–R05) triggered -> +10
    m6 = REASON_CODES["SHARED_DEVICE_WITH_SIGNALS"]
    shared_accounts = _get_num("shared_device_accounts")
    if shared_accounts is not None and shared_accounts >= 1 and len(triggered) > 0:
        _emit_triggered(
            m6,
            observed_value=int(shared_accounts),
            threshold=">= 1 AND >= 1 other rule (R01–R05)",
            feature_name="shared_device_accounts",
            evidence_refs={
                "shared_device_ids": list(dict.fromkeys(ev.get("shared_device_ids", []))),
                "shared_account_ids": list(dict.fromkeys(ev.get("shared_account_ids", []))),
                "co_occurring_rule_ids": [r["rule_id"] for r in triggered],
                "co_occurring_reason_codes": [r["code"] for r in triggered],
            },
            window_label=f"< {windows.get('as_of_exclusive', as_of or 'as_of')}",
        )
    else:
        _emit_inactive(m6, None if shared_accounts is None else int(shared_accounts), ">= 1 AND >= 1 other rule")

    raw_total = sum(int(r["points"]) for r in triggered)
    score = int(min(100, max(0, raw_total)))
    category = get_category_for_score(score)

    return {
        "score": score,
        "raw_score_uncapped": raw_total,
        "category": category,
        "band": category,
        "reasons": triggered,
        "not_triggered_rules": not_triggered,
        "unavailable_features": sorted(set(unavailable_features)),
        "reason_codes": [r["code"] for r in triggered],
        "triggered_rule_ids": [r["rule_id"] for r in triggered],
        "method_version": method_version,
        "feature_version": feature_version,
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
    snap = RiskSnapshot(
        customer_id=feature_snap.customer_id,
        feature_snapshot_id=feature_snap.id,
        as_of=feature_snap.as_of,
        method_version=method_version,
        feature_version=feature_snap.feature_version,
        score=float(score_result["score"]),
        category=score_result["category"],
        observation_status=feature_payload["observation_status"],
        requires_human_review=True,
        computed_at=now,
    )
    db.add(snap)
    db.flush()

    for r in score_result["reasons"]:
        db.add(
            RiskReason(
                risk_snapshot_id=snap.id,
                reason_code=r["code"],
                label=r["label"],
                description=r["description"],
                severity=r["severity"],
                points=float(r["points"]),
                evidence_json=json.dumps(r["evidence"]),
            )
        )
    db.flush()
    return snap


def _parse_as_of_or_raise(as_of: str | None) -> str:
    if not as_of:
        return _utc_now()
    try:
        return normalize_timestamp_utc(as_of)
    except ValueError as exc:
        raise ValidationFailedError(
            f"Invalid as_of timestamp '{as_of}': {exc}",
            error_code="invalid_timestamp",
        ) from exc


def score_customer(
    db: Session,
    *,
    customer_id: str,
    as_of: str | None = None,
    feature_snapshot_id: int | None = None,
    method_version: str = RISK_METHOD_VERSION,
    force_recompute: bool = False,
    actor: str = "system",
    actor_role: str = "analyst",
    commit: bool = True,
) -> dict[str, Any]:
    """Score one customer strictly from a temporally compatible feature snapshot.

    Preserves historical snapshots: repeated calls reuse existing snapshots;
    force_recompute creates a new revision tag (e.g. risk-rules-v1.0+rev2) without overwriting history.
    """
    settings = get_settings()
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    as_of_utc = _parse_as_of_or_raise(as_of)

    if feature_snapshot_id is not None:
        feature_snap = db.get(FeatureSnapshot, feature_snapshot_id)
        if feature_snap is None:
            raise NotFoundError(
                f"Feature snapshot #{feature_snapshot_id} was not found.",
                error_code="feature_snapshot_not_found",
            )
        if feature_snap.customer_id != customer_id:
            raise ValidationFailedError(
                f"Feature snapshot #{feature_snapshot_id} belongs to '{feature_snap.customer_id}', not '{customer_id}'.",
                error_code="incompatible_feature_snapshot",
            )
        if as_of and feature_snap.as_of != as_of_utc:
            raise ValidationFailedError(
                f"Feature snapshot as_of ({feature_snap.as_of}) does not match requested scoring cutoff ({as_of_utc}).",
                error_code="incompatible_feature_snapshot",
            )
        as_of_utc = feature_snap.as_of
        feature_payload = {
            "customer_id": feature_snap.customer_id,
            "as_of": feature_snap.as_of,
            "feature_version": feature_snap.feature_version,
            "features": json.loads(feature_snap.features_json),
            "observation_status": feature_snap.observation_status,
            "missing_data_flags": json.loads(feature_snap.missing_data_flags_json),
            "evidence": json.loads(feature_snap.evidence_json),
        }
    else:
        feature_snap, feature_payload = generate_and_persist_features(
            db, customer_id=customer_id, as_of=as_of_utc, commit=False
        )

    existing = db.execute(
        select(RiskSnapshot).where(
            RiskSnapshot.customer_id == customer_id,
            RiskSnapshot.as_of == as_of_utc,
            RiskSnapshot.method_version == method_version,
        )
    ).scalar_one_or_none()

    if existing is not None and not force_recompute:
        res = serialize_risk_snapshot(
            existing,
            feature_payload["features"],
            feature_payload["missing_data_flags"],
            feature_evidence=feature_payload["evidence"],
        )
        res["idempotent_reused"] = True
        return res

    target_version = (
        _next_revision_version(db, customer_id, as_of_utc, method_version)
        if (existing is not None and force_recompute)
        else method_version
    )

    score_result = evaluate_rules(
        feature_payload["features"],
        feature_payload["evidence"],
        high_topup_24h_threshold=settings.high_topup_24h_threshold,
        high_value_tx_threshold=settings.high_value_tx_threshold,
        method_version=target_version,
        feature_version=feature_snap.feature_version,
        as_of=as_of_utc,
    )
    risk_snap = _persist_risk_snapshot(
        db,
        feature_snap=feature_snap,
        feature_payload=feature_payload,
        score_result=score_result,
        method_version=target_version,
    )
    record_audit(
        db,
        action="risk_score_computed",
        actor=actor,
        actor_role=actor_role,
        entity_type="risk_snapshot",
        entity_id=str(risk_snap.id),
        details={
            "customer_id": customer_id,
            "as_of": as_of_utc,
            "score": score_result["score"],
            "band": score_result["category"],
            "assessment_status": derive_assessment_status(feature_payload["observation_status"]),
            "method_version": target_version,
            "feature_snapshot_id": feature_snap.id,
            "force_recompute": force_recompute,
        },
    )
    if commit:
        db.commit()
        db.refresh(risk_snap)

    res = serialize_risk_snapshot(
        risk_snap,
        feature_payload["features"],
        feature_payload["missing_data_flags"],
        feature_evidence=feature_payload["evidence"],
    )
    res["idempotent_reused"] = False
    return res


def score_batch(
    db: Session,
    *,
    as_of: str | None = None,
    method_version: str = RISK_METHOD_VERSION,
    customer_ids: list[str] | None = None,
    force_recompute: bool = False,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    """Batch-score customers efficiently (no N+1) with snapshot idempotency and metrics."""
    settings = get_settings()
    as_of_utc = _parse_as_of_or_raise(as_of)
    t0 = time.perf_counter()

    feature_pairs = generate_features_batch(db, as_of=as_of_utc, customer_ids=customer_ids, commit=False)
    existing_map = {
        s.customer_id: s
        for s in db.execute(
            select(RiskSnapshot).where(
                RiskSnapshot.as_of == as_of_utc,
                RiskSnapshot.method_version == method_version,
            )
        ).scalars().all()
    }

    counts: dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    assessment_counts: dict[str, int] = {"assessed": 0, "limited": 0, "unassessed": 0}
    observation_counts: dict[str, int] = {}
    newly_scored = 0
    reused = 0

    for feature_snap, feature_payload in feature_pairs:
        cid = feature_snap.customer_id
        obs = feature_payload["observation_status"]
        assess_status = derive_assessment_status(obs)
        assessment_counts[assess_status] = assessment_counts.get(assess_status, 0) + 1
        observation_counts[obs] = observation_counts.get(obs, 0) + 1

        existing = existing_map.get(cid)
        if existing is not None and not force_recompute:
            counts[existing.category] = counts.get(existing.category, 0) + 1
            reused += 1
            continue

        target_ver = (
            _next_revision_version(db, cid, as_of_utc, method_version)
            if (existing is not None and force_recompute)
            else method_version
        )
        score_result = evaluate_rules(
            feature_payload["features"],
            feature_payload["evidence"],
            high_topup_24h_threshold=settings.high_topup_24h_threshold,
            high_value_tx_threshold=settings.high_value_tx_threshold,
            method_version=target_ver,
            feature_version=feature_snap.feature_version,
            as_of=as_of_utc,
        )
        _persist_risk_snapshot(
            db,
            feature_snap=feature_snap,
            feature_payload=feature_payload,
            score_result=score_result,
            method_version=target_ver,
        )
        counts[score_result["category"]] = counts.get(score_result["category"], 0) + 1
        newly_scored += 1

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = {
        "as_of": as_of_utc,
        "method_version": method_version,
        "feature_version": settings.feature_version,
        "customers_scored": len(feature_pairs),
        "newly_scored": newly_scored,
        "idempotent_reused": reused,
        "failed_customers": [],
        "elapsed_ms": elapsed_ms,
        "category_distribution": counts,
        "assessment_status_distribution": assessment_counts,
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
    feature_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reasons = []
    for r in sorted(snap.reasons, key=lambda x: (-x.points, x.reason_code)):
        ev_dict = json.loads(r.evidence_json) if r.evidence_json else {}
        meta = REASON_CODES.get(r.reason_code, {})
        reasons.append({
            "rule_id": ev_dict.get("rule_id") or meta.get("rule_id", r.reason_code),
            "code": r.reason_code,
            "label": r.label,
            "title": meta.get("title", r.label),
            "description": r.description,
            "severity": r.severity,
            "points": int(r.points),
            "trigger_condition": meta.get("trigger_definition", ""),
            "feature_name": ev_dict.get("feature_name", ""),
            "observed_value": ev_dict.get("observed_value"),
            "threshold": ev_dict.get("threshold"),
            "observation_window": ev_dict.get("observation_window", meta.get("observation_window", "")),
            "as_of": snap.as_of,
            "rule_version": snap.method_version,
            "next_verification_step": meta.get("next_verification_step", ""),
            "evidence": ev_dict,
        })
    assess_status = derive_assessment_status(snap.observation_status)
    return {
        "snapshot_id": snap.id,
        "feature_snapshot_id": snap.feature_snapshot_id,
        "customer_id": snap.customer_id,
        "score": int(snap.score),
        "category": snap.category,
        "band": snap.category,
        "assessment_status": assess_status,
        "reasons": reasons,
        "reason_codes": [r["code"] for r in reasons],
        "triggered_rule_ids": [r["rule_id"] for r in reasons],
        "contributions": [
            {"rule_id": r["rule_id"], "title": r["title"], "points": r["points"]}
            for r in reasons
        ],
        "method_version": snap.method_version,
        "feature_version": snap.feature_version,
        "as_of": snap.as_of,
        "observation_status": snap.observation_status,
        "missing_data_flags": missing_flags if missing_flags is not None else [],
        "features": features if features is not None else {},
        "windows": (feature_evidence or {}).get("windows", {}),
        "requires_human_review": snap.requires_human_review,
        "disclaimer": (
            "Risk score represents an operational investigation-prioritization signal (0–100), "
            "NOT a fraud probability or confirmed fraud decision."
        ),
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
        .order_by(RiskSnapshot.as_of.asc(), RiskSnapshot.id.asc())
    ).scalars().all()

    if not history_snaps:
        raise NotFoundError(
            f"No risk snapshots exist yet for '{customer_id}'. Run scoring first.",
            error_code="risk_snapshot_not_found",
        )

    target: RiskSnapshot | None = None
    if as_of:
        target_as_of = _parse_as_of_or_raise(as_of)
        matching = [s for s in history_snaps if s.as_of == target_as_of]
        if not matching:
            return {
                "current": score_customer(db, customer_id=customer_id, as_of=target_as_of),
                "history": [
                    {
                        "snapshot_id": s.id,
                        "feature_snapshot_id": s.feature_snapshot_id,
                        "as_of": s.as_of,
                        "score": int(s.score),
                        "category": s.category,
                        "band": s.category,
                        "assessment_status": derive_assessment_status(s.observation_status),
                        "method_version": s.method_version,
                        "observation_status": s.observation_status,
                        "computed_at": s.computed_at,
                    }
                    for s in db.execute(
                        select(RiskSnapshot)
                        .where(RiskSnapshot.customer_id == customer_id)
                        .order_by(RiskSnapshot.as_of.asc(), RiskSnapshot.id.asc())
                    ).scalars().all()
                ],
            }
        target = matching[-1]
    else:
        target = history_snaps[-1]

    f_snap = db.get(FeatureSnapshot, target.feature_snapshot_id)
    features = json.loads(f_snap.features_json) if f_snap else {}
    missing_flags = json.loads(f_snap.missing_data_flags_json) if f_snap else []
    f_evidence = json.loads(f_snap.evidence_json) if f_snap else {}

    current = serialize_risk_snapshot(target, features, missing_flags, feature_evidence=f_evidence)
    history = [
        {
            "snapshot_id": s.id,
            "feature_snapshot_id": s.feature_snapshot_id,
            "as_of": s.as_of,
            "score": int(s.score),
            "category": s.category,
            "band": s.category,
            "assessment_status": derive_assessment_status(s.observation_status),
            "method_version": s.method_version,
            "observation_status": s.observation_status,
            "computed_at": s.computed_at,
        }
        for s in history_snaps
    ]
    return {"current": current, "history": history}


def get_risk_history_paginated(
    db: Session,
    customer_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[int, list[dict[str, Any]]]:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    rows = db.execute(
        select(RiskSnapshot)
        .where(RiskSnapshot.customer_id == customer_id)
        .order_by(RiskSnapshot.as_of.desc(), RiskSnapshot.id.desc())
    ).scalars().all()
    page = rows[offset : offset + limit]
    items = [
        {
            "snapshot_id": s.id,
            "feature_snapshot_id": s.feature_snapshot_id,
            "customer_id": s.customer_id,
            "as_of": s.as_of,
            "score": int(s.score),
            "category": s.category,
            "band": s.category,
            "assessment_status": derive_assessment_status(s.observation_status),
            "method_version": s.method_version,
            "feature_version": s.feature_version,
            "observation_status": s.observation_status,
            "reason_codes": [r.reason_code for r in s.reasons],
            "computed_at": s.computed_at,
        }
        for s in page
    ]
    return len(rows), items

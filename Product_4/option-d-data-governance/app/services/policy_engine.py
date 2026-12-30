"""YAML-driven deterministic governance policy evaluation engine."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConfigurationError, DataSentinelError
from app.models import (
    AuditLog,
    Classification,
    DataSource,
    PolicyFinding,
    PolicyRule,
    SourceColumn,
)
from app.schemas.governance import (
    FindingStatus,
    PolicyEvaluationSummaryResponse,
    PolicyRuleResponse,
)
from app.schemas.policy import PolicyFileConfig, PolicyRuleConfig
from app.services.config_loader import load_policies
from app.services.finding_service import to_finding_response
from app.services.source_registry import get_source

logger = logging.getLogger(__name__)
_SYSTEM_ACTOR = "system"
SOURCE_SCOPE = "__SOURCE__"

POLICY_DISCLAIMER = (
    "Policy findings are deterministic governance indicators based on configured "
    "YAML rules, source registry metadata, and active classifications. They do not "
    "certify legal or regulatory compliance and do not inspect runtime IAM/ACL systems."
)

_SUPPORTED_SCOPES = frozenset({"source", "column"})
_SUPPORTED_MISSING_FIELDS = frozenset(
    {"owner", "description", "business_purpose", "access_level"}
)
_SUPPORTED_CONDITION_KEYS = frozenset(
    {
        "scope",
        "missing_field",
        "sensitivity_level",
        "sensitivity_level_in",
        "access_level_in",
        "access_level_not_in",
        "detected_type_in",
    }
)


@dataclass(frozen=True)
class CandidateFinding:
    """Internal candidate generated before persistence/deduplication."""

    policy_id: str
    source_id: str
    column_id: str | None
    classification_id: str | None
    scan_id: str | None
    column_scope: str
    severity: str
    title: str
    description: str
    recommendation: str
    evidence_summary: dict[str, Any]
    evidence_fingerprint: str


def validate_policy_config(config: PolicyFileConfig) -> PolicyFileConfig:
    """Validate that every policy condition uses supported scopes and operators."""
    for policy in config.policies:
        cond = policy.condition
        unknown_keys = sorted(set(cond.keys()) - _SUPPORTED_CONDITION_KEYS)
        if unknown_keys:
            raise ConfigurationError(
                f"Policy '{policy.id}' contains unsupported condition key(s): "
                f"{', '.join(unknown_keys)}."
            )

        scope = str(cond.get("scope", "")).strip().lower()
        if scope not in _SUPPORTED_SCOPES:
            raise ConfigurationError(
                f"Policy '{policy.id}' must specify condition.scope as 'source' or 'column'."
            )

        if scope == "source":
            missing_field = cond.get("missing_field")
            if not isinstance(missing_field, str) or missing_field not in _SUPPORTED_MISSING_FIELDS:
                raise ConfigurationError(
                    f"Source policy '{policy.id}' must define a supported missing_field."
                )

        if scope == "column":
            has_sens_filter = (
                "sensitivity_level" in cond or "sensitivity_level_in" in cond
            )
            has_type_filter = "detected_type_in" in cond
            if not has_sens_filter and not has_type_filter:
                raise ConfigurationError(
                    f"Column policy '{policy.id}' must define sensitivity_level, "
                    "sensitivity_level_in, or detected_type_in."
                )

    return config


def load_and_validate_policies(policies_path: Path | None = None) -> PolicyFileConfig:
    """Load YAML policies and validate condition semantics strictly."""
    return validate_policy_config(load_policies(policies_path))


def sync_policy_rules(db: Session, config: PolicyFileConfig) -> list[PolicyRule]:
    """Synchronize validated YAML policies into the ``policy_rules`` table."""
    synced: list[PolicyRule] = []
    for policy in config.policies:
        existing = db.get(PolicyRule, policy.id)
        if existing is None:
            rule = PolicyRule(
                policy_id=policy.id,
                name=policy.name,
                description=policy.description,
                condition=dict(policy.condition),
                severity=policy.severity,
                recommendation=policy.recommendation,
                enabled=policy.enabled,
            )
            db.add(rule)
            synced.append(rule)
        else:
            existing.name = policy.name
            existing.description = policy.description
            existing.condition = dict(policy.condition)
            existing.severity = policy.severity
            existing.recommendation = policy.recommendation
            existing.enabled = policy.enabled
            synced.append(existing)
    db.flush()
    return synced


def list_policy_rules(
    db: Session,
    *,
    policies_path: Path | None = None,
) -> list[PolicyRuleResponse]:
    """Load, validate, sync, and return configured YAML policies."""
    config = load_and_validate_policies(policies_path)
    sync_policy_rules(db, config)
    db.commit()
    return [
        PolicyRuleResponse(
            policy_id=p.id,
            name=p.name,
            description=p.description,
            scope=str(p.condition.get("scope", "unknown")).lower(),
            severity=p.severity,
            enabled=p.enabled,
            recommendation=p.recommendation,
            condition=dict(p.condition),
        )
        for p in config.policies
    ]


def _fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_missing_metadata(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False


def _is_active_classification(cls_row: Classification) -> bool:
    ev = cls_row.evidence if isinstance(cls_row.evidence, dict) else {}
    return bool(ev.get("is_active", True))


def _evaluate_source_policy(
    policy: PolicyRuleConfig,
    source: DataSource,
) -> CandidateFinding | None:
    missing_field = str(policy.condition["missing_field"])
    value = getattr(source, missing_field, None)
    if not _is_missing_metadata(value):
        return None

    field_label = missing_field.replace("_", " ")
    description = (
        f"Data source '{source.source_name}' ({source.source_id}) is missing a documented "
        f"{field_label}. Governance accountability and policy checks require complete "
        f"registry metadata."
    )
    fp = _fingerprint(
        {
            "policy_id": policy.id,
            "source_id": source.source_id,
            "column_scope": SOURCE_SCOPE,
            "missing_field": missing_field,
        }
    )
    return CandidateFinding(
        policy_id=policy.id,
        source_id=source.source_id,
        column_id=None,
        classification_id=None,
        scan_id=None,
        column_scope=SOURCE_SCOPE,
        severity=policy.severity,
        title=f"{policy.name}: {source.source_name}",
        description=description,
        recommendation=policy.recommendation,
        evidence_summary={
            "policy_name": policy.name,
            "scope": "source",
            "missing_field": missing_field,
            "source_name": source.source_name,
            "access_level_declared": source.access_level,
            "review_status": "PENDING_REVIEW",
            "evidence_fingerprint": fp,
        },
        evidence_fingerprint=fp,
    )


def _describe_access_evidence(
    *,
    access_level: str | None,
    sensitivity_level: str,
    column_name: str,
    source_name: str,
) -> tuple[str, bool]:
    """Produce honest wording about access-control evidence without inventing IAM facts."""
    if _is_missing_metadata(access_level):
        return (
            f"{sensitivity_level.title()} data was detected in column '{column_name}' "
            f"of '{source_name}', but adequate access restrictions could not be verified "
            "because access_level metadata is missing. Runtime IAM/ACL enforcement was not inspected.",
            False,
        )
    normalized = str(access_level).strip().lower()
    if normalized in {"all_staff", "public"}:
        return (
            f"{sensitivity_level.title()} data was detected in column '{column_name}' "
            f"of '{source_name}'. The source registry declares access_level='{normalized}' "
            "(broad access), though actual runtime IAM/ACL enforcement was not inspected.",
            False,
        )
    return (
        f"{sensitivity_level.title()} data was detected in column '{column_name}' "
        f"of '{source_name}'. The source registry declares access_level='{normalized}', "
        "which does not confirm restricted/confidential role-based access controls. "
        "Verify actual access restrictions.",
        False,
    )


def _matches_column_policy(
    policy: PolicyRuleConfig,
    source: DataSource,
    cls_row: Classification,
) -> bool:
    cond = policy.condition
    sens = cls_row.sensitivity_level.strip().lower()
    det = cls_row.detected_type.strip().lower()
    access = (source.access_level or "").strip().lower()

    if "sensitivity_level" in cond:
        if sens != str(cond["sensitivity_level"]).strip().lower():
            return False

    if "sensitivity_level_in" in cond:
        allowed_sens = {str(v).strip().lower() for v in cond["sensitivity_level_in"]}
        if sens not in allowed_sens:
            return False

    if "detected_type_in" in cond:
        allowed_types = {str(v).strip().lower() for v in cond["detected_type_in"]}
        if det not in allowed_types:
            return False

    if "access_level_in" in cond:
        target_access = {str(v).strip().lower() for v in cond["access_level_in"]}
        if access not in target_access:
            return False

    if "access_level_not_in" in cond:
        restricted_access = {str(v).strip().lower() for v in cond["access_level_not_in"]}
        if access and access in restricted_access:
            return False

    return True


def _build_column_candidate(
    policy: PolicyRuleConfig,
    source: DataSource,
    column: SourceColumn,
    cls_row: Classification,
) -> CandidateFinding:
    description, access_verified = _describe_access_evidence(
        access_level=source.access_level,
        sensitivity_level=cls_row.sensitivity_level,
        column_name=column.column_name,
        source_name=source.source_name,
    )
    fp = _fingerprint(
        {
            "policy_id": policy.id,
            "source_id": source.source_id,
            "column_scope": column.column_name,
            "access_level": source.access_level,
            "detected_type": cls_row.detected_type,
            "sensitivity_level": cls_row.sensitivity_level,
            "file_hash": source.file_hash,
        }
    )
    return CandidateFinding(
        policy_id=policy.id,
        source_id=source.source_id,
        column_id=column.column_id,
        classification_id=cls_row.classification_id,
        scan_id=cls_row.scan_id,
        column_scope=column.column_name,
        severity=policy.severity,
        title=f"{policy.name}: {column.column_name}",
        description=description,
        recommendation=policy.recommendation,
        evidence_summary={
            "policy_name": policy.name,
            "scope": "column",
            "source_name": source.source_name,
            "column_name": column.column_name,
            "detected_type": cls_row.detected_type,
            "sensitivity_level": cls_row.sensitivity_level,
            "classification_confidence": round(float(cls_row.confidence), 2),
            "access_level_declared": source.access_level,
            "access_controls_verified": access_verified,
            "review_status": "PENDING_REVIEW",
            "evidence_fingerprint": fp,
        },
        evidence_fingerprint=fp,
    )


def evaluate_policies(
    db: Session,
    *,
    source_id: str | None = None,
    policies_path: Path | None = None,
) -> PolicyEvaluationSummaryResponse:
    """Evaluate enabled YAML policies across one or all registered data sources."""
    config = load_and_validate_policies(policies_path)
    sync_policy_rules(db, config)
    enabled_policies = [p for p in config.policies if p.enabled]
    source_policies = [
        p for p in enabled_policies if str(p.condition.get("scope")).lower() == "source"
    ]
    column_policies = [
        p for p in enabled_policies if str(p.condition.get("scope")).lower() == "column"
    ]

    if source_id is not None:
        sources = [get_source(db, source_id)]
    else:
        sources = list(
            db.scalars(select(DataSource).order_by(DataSource.source_id.asc())).all()
        )

    findings_created = 0
    findings_updated = 0
    findings_resolved = 0
    suppressed_fp = 0
    overlapping_suppressed = 0

    try:
        for source in sources:
            cls_rows = db.execute(
                select(Classification, SourceColumn)
                .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
                .where(SourceColumn.source_id == source.source_id)
                .order_by(SourceColumn.ordinal_position.asc())
            ).all()
            active_classifications = [
                (cls_row, col)
                for cls_row, col in cls_rows
                if _is_active_classification(cls_row)
            ]

            candidates: list[CandidateFinding] = []
            # 1. Source-level policies (POL-002, POL-003, POL-004, etc.)
            for policy in source_policies:
                cand = _evaluate_source_policy(policy, source)
                if cand is not None:
                    candidates.append(cand)

            # 2. Column-level policies (with explicit POL-001 vs POL-005 overlap suppression).
            pol001_columns: set[str] = set()
            matched_col_candidates: list[CandidateFinding] = []

            # Evaluate POL-001 first so POL-005 can defer cleanly on the exact same column.
            ordered_col_policies = sorted(
                column_policies,
                key=lambda p: (0 if p.id == "POL-001" else 1, p.id),
            )
            for cls_row, column in active_classifications:
                for policy in ordered_col_policies:
                    if not _matches_column_policy(policy, source, cls_row):
                        continue
                    if policy.id == "POL-005" and column.column_name in pol001_columns:
                        overlapping_suppressed += 1
                        continue
                    if policy.id == "POL-001":
                        pol001_columns.add(column.column_name)
                    matched_col_candidates.append(
                        _build_column_candidate(policy, source, column, cls_row)
                    )

            candidates.extend(matched_col_candidates)
            matched_keys = {
                (c.source_id, c.column_scope, c.policy_id): c for c in candidates
            }

            existing_findings = db.scalars(
                select(PolicyFinding).where(PolicyFinding.source_id == source.source_id)
            ).all()
            active_by_key: dict[tuple[str, str, str], PolicyFinding] = {}
            latest_fp_by_key: dict[tuple[str, str, str], PolicyFinding] = {}

            for existing in existing_findings:
                key = (existing.source_id, existing.column_scope, existing.policy_id)
                if existing.is_active:
                    active_by_key[key] = existing
                elif existing.status == FindingStatus.FALSE_POSITIVE.value:
                    prev = latest_fp_by_key.get(key)
                    if prev is None or existing.updated_at >= prev.updated_at:
                        latest_fp_by_key[key] = existing

            # Reconcile matched candidates.
            for key, cand in matched_keys.items():
                active = active_by_key.get(key)
                if active is not None:
                    old_ev = (
                        dict(active.evidence_summary)
                        if isinstance(active.evidence_summary, dict)
                        else {}
                    )
                    # Preserve human review_status on already-reviewed active findings.
                    preserved_review_status = old_ev.get("review_status", "PENDING_REVIEW")
                    new_ev = dict(cand.evidence_summary)
                    new_ev["review_status"] = preserved_review_status
                    if "latest_review_reason" in old_ev:
                        new_ev["latest_review_reason"] = old_ev["latest_review_reason"]

                    changed = (
                        old_ev.get("evidence_fingerprint") != cand.evidence_fingerprint
                        or active.description != cand.description
                        or active.severity != cand.severity
                        or active.classification_id != cand.classification_id
                    )
                    active.column_id = cand.column_id
                    active.classification_id = cand.classification_id
                    active.scan_id = cand.scan_id
                    active.severity = cand.severity
                    active.title = cand.title
                    active.description = cand.description
                    active.recommendation = cand.recommendation
                    active.evidence_summary = new_ev
                    if changed:
                        findings_updated += 1
                        db.add(
                            AuditLog(
                                event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
                                source_id=source.source_id,
                                finding_id=active.finding_id,
                                actor=_SYSTEM_ACTOR,
                                action="FINDING_UPDATED",
                                entity_type="policy_finding",
                                entity_id=active.finding_id,
                                previous_status=active.status,
                                new_status=active.status,
                                details={
                                    "policy_id": cand.policy_id,
                                    "column_scope": cand.column_scope,
                                },
                            )
                        )
                    continue

                # Check prior FALSE_POSITIVE with identical evidence fingerprint.
                dismissed = latest_fp_by_key.get(key)
                if dismissed is not None:
                    dis_ev = (
                        dismissed.evidence_summary
                        if isinstance(dismissed.evidence_summary, dict)
                        else {}
                    )
                    if dis_ev.get("evidence_fingerprint") == cand.evidence_fingerprint:
                        suppressed_fp += 1
                        continue

                new_ev = dict(cand.evidence_summary)
                if dismissed is not None:
                    new_ev["prior_false_positive_finding_id"] = dismissed.finding_id

                new_finding = PolicyFinding(
                    finding_id=f"FND-{uuid.uuid4().hex[:12].upper()}",
                    source_id=cand.source_id,
                    column_id=cand.column_id,
                    classification_id=cand.classification_id,
                    scan_id=cand.scan_id,
                    policy_id=cand.policy_id,
                    column_scope=cand.column_scope,
                    severity=cand.severity,
                    title=cand.title,
                    description=cand.description,
                    recommendation=cand.recommendation,
                    evidence_summary=new_ev,
                    status=FindingStatus.OPEN.value,
                    is_active=True,
                )
                db.add(new_finding)
                db.flush()
                findings_created += 1
                db.add(
                    AuditLog(
                        event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
                        source_id=source.source_id,
                        finding_id=new_finding.finding_id,
                        actor=_SYSTEM_ACTOR,
                        action="FINDING_CREATED",
                        entity_type="policy_finding",
                        entity_id=new_finding.finding_id,
                        previous_status=None,
                        new_status=FindingStatus.OPEN.value,
                        details={
                            "policy_id": cand.policy_id,
                            "severity": cand.severity,
                            "column_scope": cand.column_scope,
                        },
                    )
                )

            # Resolve active findings whose enabled policy condition no longer triggers.
            enabled_ids = {p.id for p in enabled_policies}
            for key, active in active_by_key.items():
                if active.policy_id not in enabled_ids:
                    continue
                if key not in matched_keys:
                    prev_status = active.status
                    active.status = FindingStatus.RESOLVED.value
                    active.is_active = False
                    ev = (
                        dict(active.evidence_summary)
                        if isinstance(active.evidence_summary, dict)
                        else {}
                    )
                    ev["resolved_reason"] = "POLICY_CONDITION_NO_LONGER_MATCHED"
                    active.evidence_summary = ev
                    findings_resolved += 1
                    db.add(
                        AuditLog(
                            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
                            source_id=source.source_id,
                            finding_id=active.finding_id,
                            actor=_SYSTEM_ACTOR,
                            action="FINDING_RESOLVED",
                            entity_type="policy_finding",
                            entity_id=active.finding_id,
                            previous_status=prev_status,
                            new_status=FindingStatus.RESOLVED.value,
                            details={
                                "policy_id": active.policy_id,
                                "column_scope": active.column_scope,
                            },
                        )
                    )

        # Record evaluation summary audit event.
        eval_target_id = source_id or "ALL_SOURCES"
        db.add(
            AuditLog(
                event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
                source_id=source_id,
                finding_id=None,
                actor=_SYSTEM_ACTOR,
                action="POLICY_EVALUATION_COMPLETED",
                entity_type="policy_evaluation",
                entity_id=eval_target_id,
                previous_status=None,
                new_status="COMPLETED",
                details={
                    "sources_evaluated": len(sources),
                    "policies_evaluated": len(enabled_policies),
                    "findings_created": findings_created,
                    "findings_updated": findings_updated,
                    "findings_resolved": findings_resolved,
                    "suppressed_false_positives": suppressed_fp,
                    "overlapping_policies_suppressed": overlapping_suppressed,
                },
            )
        )
        db.commit()

        stmt = select(PolicyFinding).where(PolicyFinding.is_active.is_(True))
        if source_id is not None:
            stmt = stmt.where(PolicyFinding.source_id == source_id)
        stmt = stmt.order_by(
            PolicyFinding.source_id.asc(),
            PolicyFinding.policy_id.asc(),
            PolicyFinding.column_scope.asc(),
        )
        active_findings = [to_finding_response(f) for f in db.scalars(stmt).all()]

        logger.info(
            "Policy evaluation completed (%d sources, %d policies: +%d created, %d updated, %d resolved).",
            len(sources),
            len(enabled_policies),
            findings_created,
            findings_updated,
            findings_resolved,
        )
        return PolicyEvaluationSummaryResponse(
            sources_evaluated=len(sources),
            policies_evaluated=len(enabled_policies),
            findings_created=findings_created,
            findings_updated=findings_updated,
            findings_resolved=findings_resolved,
            suppressed_false_positives=suppressed_fp,
            overlapping_policies_suppressed=overlapping_suppressed,
            active_findings_count=len(active_findings),
            findings=active_findings,
            disclaimer=POLICY_DISCLAIMER,
        )

    except (ConfigurationError, DataSentinelError):
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Unexpected error during policy evaluation.")
        raise DataSentinelError(
            "Policy evaluation failed due to an unexpected internal error.",
            status_code=500,
            error_code="policy_evaluation_error",
        ) from exc

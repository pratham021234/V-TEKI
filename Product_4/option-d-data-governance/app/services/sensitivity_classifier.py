"""Explainable sensitivity level assignment decoupled from PII type detection."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.classification import ClassificationCategory, SensitivityLevel
from app.services.pii_detector import DetectionResult


@dataclass(frozen=True)
class SensitivityAssessment:
    """Assigned sensitivity level with human-readable justification."""

    level: SensitivityLevel
    rationale: str


def assign_sensitivity(detection: DetectionResult) -> SensitivityAssessment:
    """Map a deterministic ``DetectionResult`` to a governance sensitivity level."""
    cat = detection.detected_type

    if cat == ClassificationCategory.NATIONAL_ID:
        if detection.confidence >= 50.0:
            return SensitivityAssessment(
                level=SensitivityLevel.RESTRICTED,
                rationale=(
                    "Assigned RESTRICTED because national/government identifiers pose "
                    "high identity-theft and privacy exposure risk."
                ),
            )
        return SensitivityAssessment(
            level=SensitivityLevel.REVIEW_REQUIRED,
            rationale="Evidence for NATIONAL_ID is weak; human assessment required before assigning sensitivity.",
        )

    if cat in {
        ClassificationCategory.EMAIL,
        ClassificationCategory.PHONE,
        ClassificationCategory.PERSON_NAME,
        ClassificationCategory.ADDRESS,
    }:
        if detection.confidence >= 50.0:
            return SensitivityAssessment(
                level=SensitivityLevel.CONFIDENTIAL,
                rationale=(
                    f"Assigned CONFIDENTIAL because {cat.value} constitutes direct or "
                    "contact personal data requiring access controls."
                ),
            )
        return SensitivityAssessment(
            level=SensitivityLevel.REVIEW_REQUIRED,
            rationale=f"Evidence for {cat.value} is below moderate threshold; review required.",
        )

    if cat == ClassificationCategory.FINANCIAL_DATA:
        if detection.financial_subtype == "account_or_card":
            return SensitivityAssessment(
                level=SensitivityLevel.RESTRICTED,
                rationale=(
                    "Assigned RESTRICTED because payment-card or bank-account identifiers "
                    "present direct financial fraud risk."
                ),
            )
        if detection.financial_subtype == "compensation":
            return SensitivityAssessment(
                level=SensitivityLevel.CONFIDENTIAL,
                rationale=(
                    "Assigned CONFIDENTIAL because salary and compensation records are "
                    "sensitive employee financial data."
                ),
            )
        return SensitivityAssessment(
            level=SensitivityLevel.INTERNAL,
            rationale=(
                "Assigned INTERNAL because commercial/transaction amounts are business "
                "operational figures rather than personal account credentials."
            ),
        )

    if cat == ClassificationCategory.DATE_INFORMATION:
        if detection.is_birth_date:
            return SensitivityAssessment(
                level=SensitivityLevel.CONFIDENTIAL,
                rationale="Assigned CONFIDENTIAL because date of birth is personal demographic data.",
            )
        return SensitivityAssessment(
            level=SensitivityLevel.INTERNAL,
            rationale="Assigned INTERNAL because operational dates and timestamps support routine business processing.",
        )

    if cat in {
        ClassificationCategory.INTERNAL_IDENTIFIER,
        ClassificationCategory.ORGANIZATIONAL_DATA,
    }:
        return SensitivityAssessment(
            level=SensitivityLevel.INTERNAL,
            rationale=(
                f"Assigned INTERNAL because {cat.value} represents internal operational "
                "or organizational metadata rather than sensitive personal data."
            ),
        )

    if cat == ClassificationCategory.FREE_TEXT_PII:
        return SensitivityAssessment(
            level=SensitivityLevel.REVIEW_REQUIRED,
            rationale=(
                "Assigned REVIEW_REQUIRED because free-text or semi-structured fields contain "
                "partial or ambiguous signals that require human inspection."
            ),
        )

    return SensitivityAssessment(
        level=SensitivityLevel.REVIEW_REQUIRED,
        rationale=(
            "Assigned REVIEW_REQUIRED because evidence is insufficient to classify the "
            "column confidently as either sensitive or non-sensitive."
        ),
    )

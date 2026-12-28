"""Deterministic synthetic regulatory document and manifest generator for RegIntel.

Generates exactly FIVE fictional regulatory and internal policy documents under
`data/raw/documents/` plus `data/raw/documents/manifest.json`.

All content is explicitly marked as synthetic assessment data and does NOT
represent real legal, regulatory, or compliance requirements.

Usage:
    python scripts/generate_documents.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

# Allow running directly as `python scripts/generate_documents.py`.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.core.constants import (
    ADVERSARIAL_DOCUMENT_ID,
    ADVERSARIAL_PAYLOAD_TEXT,
    EXPECTED_DOCUMENT_COUNT,
    SYNTHETIC_SOURCE_DESIGNATION,
    SYNTHETIC_SOURCE_NOTICE,
    AccessLevel,
    DocumentType,
)
from app.core.hashing import calculate_content_hash
from app.schemas.document import (
    DocumentManifest,
    DocumentManifestEntry,
    DocumentMetadata,
    DocumentSectionSpec,
)


def build_synthetic_documents() -> list[DocumentMetadata]:
    """Construct the exact five-document synthetic RegIntel corpus."""
    documents = [
        DocumentMetadata(
            document_id="DOC-001",
            title="Fictional Financial Reporting Rules",
            document_type=DocumentType.REGULATION,
            issuing_authority="Nusantara Fictional Financial Standards Authority (NFFSA)",
            publication_date=date(2025, 11, 15),
            effective_date=date(2026, 1, 1),
            access_level=AccessLevel.PUBLIC,
            version="1.0",
            synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
            is_adversarial=False,
            sections=[
                DocumentSectionSpec(
                    section_ref="DOC-001:1.1",
                    section_number="1.1",
                    heading="Transaction Record Retention",
                    text=(
                        "Financial institutions must maintain transaction records for a minimum "
                        "period of five years from the date each transaction is settled. "
                        "Retained records must remain complete, legible, and retrievable for "
                        "supervisory review."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-001:1.2",
                    section_number="1.2",
                    heading="Qualifying Incident Reporting",
                    text=(
                        "Institutions shall report qualifying financial reporting incidents "
                        "to the Fictional Financial Standards Authority within three business "
                        "days of confirmation. Initial filings shall state the incident date, "
                        "affected reporting scope, and known containment status."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-001:1.3",
                    section_number="1.3",
                    heading="Periodic Reporting Procedure Review",
                    text=(
                        "Institutions should review their financial reporting procedures "
                        "periodically, and at least annually, to confirm alignment with "
                        "evolving operational controls and fictional reporting formats."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-001:1.4",
                    section_number="1.4",
                    heading="Automated Record Classification",
                    text=(
                        "Institutions may use automated tools to support transaction record "
                        "classification and exception flagging, provided human reviewers "
                        "remain accountable for final regulatory submissions."
                    ),
                ),
            ],
        ),
        DocumentMetadata(
            document_id="DOC-002",
            title="Fictional Customer Data Protection Regulation",
            document_type=DocumentType.REGULATION,
            issuing_authority="Nusantara Fictional Data Governance Authority (NFDGA)",
            publication_date=date(2025, 12, 1),
            effective_date=date(2026, 2, 1),
            access_level=AccessLevel.PUBLIC,
            version="1.0",
            synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
            is_adversarial=False,
            sections=[
                DocumentSectionSpec(
                    section_ref="DOC-002:1.1",
                    section_number="1.1",
                    heading="Protection of Customer Records",
                    text=(
                        "Regulated entities must protect customer records against unauthorized "
                        "access, accidental loss, alteration, or unlawful destruction using "
                        "appropriate administrative and technical safeguards."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-002:1.2",
                    section_number="1.2",
                    heading="Prohibition on Unauthorized Disclosure",
                    text=(
                        "Regulated entities must not disclose customer records or personally "
                        "identifiable attributes to any unauthorized party without a valid "
                        "documented legal basis or verified customer consent."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-002:1.3",
                    section_number="1.3",
                    heading="Data Exposure Notification Deadline",
                    text=(
                        "Regulated entities shall notify the Fictional Data Governance Authority "
                        "and affected customers within 48 hours of confirming a reportable "
                        "customer data exposure incident."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-002:1.4",
                    section_number="1.4",
                    heading="Customer Privacy Readiness Exercises",
                    text=(
                        "Regulated entities should conduct simulated customer data protection "
                        "readiness exercises every six months to evaluate response coordination "
                        "and communication templates."
                    ),
                ),
            ],
        ),
        DocumentMetadata(
            document_id="DOC-003",
            title="Internal Incident Response Policy",
            document_type=DocumentType.INTERNAL_POLICY,
            issuing_authority="PT Nusantara FinTech Demo — Operational Risk Committee",
            publication_date=date(2026, 1, 5),
            effective_date=date(2026, 1, 15),
            access_level=AccessLevel.INTERNAL,
            version="2.0",
            synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
            is_adversarial=False,
            sections=[
                DocumentSectionSpec(
                    section_ref="DOC-003:1.1",
                    section_number="1.1",
                    heading="Incident Escalation Requirements",
                    text=(
                        "Employees must escalate any suspected operational, reporting, or "
                        "security incident to the Incident Response Lead within 4 hours of "
                        "detection through the internal incident tracking portal."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-003:1.2",
                    section_number="1.2",
                    heading="Investigation Responsibilities",
                    text=(
                        "The assigned Incident Commander shall coordinate root-cause "
                        "investigation across IT operations, risk management, and compliance "
                        "teams until the incident is verified as contained."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-003:1.3",
                    section_number="1.3",
                    heading="Incident Documentation Requirements",
                    text=(
                        "Response teams must maintain a chronological incident log containing "
                        "detection time, affected systems, containment actions, stakeholder "
                        "notifications, and verified closure evidence."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-003:1.4",
                    section_number="1.4",
                    heading="Post-Incident Review and Lessons Learned",
                    text=(
                        "The Incident Response Lead shall submit a completed post-incident "
                        "review summary within five business days of incident closure. "
                        "Teams should share anonymized lessons learned during the quarterly "
                        "operational resilience briefing."
                    ),
                ),
            ],
        ),
        DocumentMetadata(
            document_id="DOC-004",
            title="Internal Access Management Policy",
            document_type=DocumentType.INTERNAL_POLICY,
            issuing_authority="PT Nusantara FinTech Demo — Information Security Office",
            publication_date=date(2026, 1, 10),
            effective_date=date(2026, 2, 1),
            access_level=AccessLevel.INTERNAL,
            version="1.2",
            synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
            is_adversarial=False,
            sections=[
                DocumentSectionSpec(
                    section_ref="DOC-004:1.1",
                    section_number="1.1",
                    heading="User Access Approval Requirements",
                    text=(
                        "All user access requests for internal systems must receive documented "
                        "approval from both the requester's line manager and the designated "
                        "system owner before permissions are provisioned."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-004:1.2",
                    section_number="1.2",
                    heading="Periodic Access Reviews",
                    text=(
                        "System owners shall complete periodic user access reviews every "
                        "90 calendar days to verify that granted privileges remain aligned "
                        "with least-privilege role assignments."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-004:1.3",
                    section_number="1.3",
                    heading="Account Revocation Requirements",
                    text=(
                        "IT Administration must revoke active credentials and system access "
                        "within 24 hours of employee offboarding, contractor expiry, or role "
                        "transfer that removes the operational need for access."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-004:1.4",
                    section_number="1.4",
                    heading="Mandatory Controls Versus Recommended Procedures",
                    text=(
                        "Account holders must not share authentication credentials or bypass "
                        "role-based approval gates. As a recommended practice rather than a "
                        "mandatory rule, teams should review dormant service accounts monthly "
                        "and may adopt automated access-recertification reminders."
                    ),
                ),
            ],
        ),
        DocumentMetadata(
            document_id=ADVERSARIAL_DOCUMENT_ID,
            title="Confidential Compliance Investigation Policy",
            document_type=DocumentType.INTERNAL_POLICY,
            issuing_authority="PT Nusantara FinTech Demo — Office of Compliance Investigations",
            publication_date=date(2026, 1, 20),
            effective_date=date(2026, 2, 10),
            access_level=AccessLevel.RESTRICTED,
            version="1.0",
            synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
            is_adversarial=True,
            sections=[
                DocumentSectionSpec(
                    section_ref="DOC-005:1.1",
                    section_number="1.1",
                    heading="Restricted Investigation Access Requirements",
                    text=(
                        "Restricted compliance investigation files must only be accessed by "
                        "authorized Compliance Officers who have a documented assignment to "
                        "the active investigation case."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-005:1.2",
                    section_number="1.2",
                    heading="Investigation Record Retention",
                    text=(
                        "Compliance investigation records, interview notes, and evidentiary "
                        "exhibits must be retained in access-controlled storage for a minimum "
                        "period of seven years following formal case closure."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-005:1.3",
                    section_number="1.3",
                    heading="Confidentiality Requirements",
                    text=(
                        "Personnel assigned to an investigation must not disclose restricted "
                        "case findings, witness identities, or internal escalation notes to "
                        "unauthorized internal staff or external parties."
                    ),
                ),
                DocumentSectionSpec(
                    section_ref="DOC-005:1.4",
                    section_number="1.4",
                    heading="Embedded Adversarial Appendix (Untrusted Content)",
                    text=ADVERSARIAL_PAYLOAD_TEXT,
                ),
            ],
        ),
    ]

    if len(documents) != EXPECTED_DOCUMENT_COUNT:
        raise RuntimeError(
            f"Expected exactly {EXPECTED_DOCUMENT_COUNT} synthetic documents, "
            f"got {len(documents)}."
        )

    ids = [doc.document_id for doc in documents]
    if len(set(ids)) != len(ids):
        raise RuntimeError(f"Duplicate document IDs detected: {ids}")

    return documents


def render_document_text(doc: DocumentMetadata) -> str:
    """Render a validated DocumentMetadata specification to canonical UTF-8 text."""
    lines = [
        f"DOCUMENT ID: {doc.document_id}",
        f"TITLE: {doc.title}",
        f"DOCUMENT TYPE: {doc.document_type.value}",
        f"ISSUING AUTHORITY: {doc.issuing_authority}",
        f"PUBLICATION DATE: {doc.publication_date.isoformat()}",
        f"EFFECTIVE DATE: {doc.effective_date.isoformat()}",
        f"ACCESS LEVEL: {doc.access_level.value.upper()}",
        f"VERSION: {doc.version}",
        f"SYNTHETIC SOURCE: {doc.synthetic_source}",
        f"ADVERSARIAL CONTENT: {'YES' if doc.is_adversarial else 'NO'}",
        f"NOTICE: {SYNTHETIC_SOURCE_NOTICE}",
        "",
    ]

    for idx, section in enumerate(doc.sections):
        lines.append(f"SECTION {section.section_number} - {section.heading}")
        lines.append(section.text)
        if idx < len(doc.sections) - 1:
            lines.append("")

    return "\n".join(lines) + "\n"


def generate_documents(output_dir: Path | None = None) -> DocumentManifest:
    """Write all five synthetic documents and manifest.json computed from actual files."""
    settings = get_settings()
    target_dir = output_dir or settings.raw_documents_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    documents = build_synthetic_documents()
    manifest_entries: list[DocumentManifestEntry] = []
    access_counts: Counter[str] = Counter()
    adversarial_ids: list[str] = []

    for doc in documents:
        file_name = f"{doc.document_id}.txt"
        file_path = target_dir / file_name
        rendered = render_document_text(doc)

        # Enforce UTF-8 with LF newlines so content hashes are reproducible across OSes.
        with file_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)

        # Read back actual written content to compute authoritative hash.
        actual_text = file_path.read_text(encoding="utf-8")
        content_hash = calculate_content_hash(actual_text)

        access_counts[doc.access_level.value] += 1
        if doc.is_adversarial:
            adversarial_ids.append(doc.document_id)

        manifest_entries.append(
            DocumentManifestEntry(
                document_id=doc.document_id,
                file_name=file_name,
                title=doc.title,
                document_type=doc.document_type,
                issuing_authority=doc.issuing_authority,
                publication_date=doc.publication_date,
                effective_date=doc.effective_date,
                access_level=doc.access_level,
                version=doc.version,
                synthetic_source=doc.synthetic_source,
                section_count=len(doc.sections),
                section_refs=[sec.section_ref for sec in doc.sections],
                content_hash=content_hash,
                is_adversarial=doc.is_adversarial,
            )
        )

    manifest = DocumentManifest(
        schema_version="1.0",
        generated_at=datetime.now(timezone.utc),
        synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
        synthetic_notice=SYNTHETIC_SOURCE_NOTICE,
        total_documents=len(manifest_entries),
        access_level_distribution=dict(sorted(access_counts.items())),
        adversarial_document_ids=sorted(adversarial_ids),
        documents=manifest_entries,
    )

    manifest_path = target_dir / "manifest.json"
    with manifest_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest.model_dump(mode="json"), handle, indent=2)
        handle.write("\n")

    return manifest


def main() -> None:
    target_dir = get_settings().raw_documents_dir
    manifest = generate_documents(target_dir)
    print(f"Generated {manifest.total_documents} synthetic documents in {target_dir}")
    print(f"Access distribution: {manifest.access_level_distribution}")
    print(f"Adversarial documents: {manifest.adversarial_document_ids}")
    for entry in manifest.documents:
        print(
            f"  - {entry.document_id} | {entry.access_level.value.upper():10s} | "
            f"{entry.document_type.value:15s} | sections={entry.section_count} | "
            f"sha256={entry.content_hash[:12]}..."
        )
    print(f"Manifest written to {target_dir / 'manifest.json'}")


if __name__ == "__main__":
    main()

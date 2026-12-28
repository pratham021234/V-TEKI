"""Methodology, architecture, security model, and honest limitations page."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.components.header import render_page_header


def render_methodology(identity: dict[str, Any] | None) -> None:
    render_page_header(
        "Methodology & Limitations",
        "Architecture, deterministic extraction rules, citation validation, security boundaries, and honest disclosures.",
        identity,
        kicker="REFERENCE · METHODOLOGY & GOVERNANCE",
    )

    st.markdown(
        """
<div class="ci-surface">
  <div class="ci-section-label-strong" style="margin-top:0;">1. Document Processing &amp; Source Integrity</div>
  <ul style="font-size:0.86rem;line-height:1.68;margin:0;padding-left:1.2rem;color:#0F172A;">
    <li><strong>Synthetic Corpus:</strong> Five fictional documents (<code>DOC-001</code>–<code>DOC-005</code>) across <code>public</code>, <code>internal</code>, and <code>restricted</code> classifications. <code>DOC-005:1.4</code> preserves an intentionally adversarial prompt-injection fixture as ordinary untrusted source text.</li>
    <li><strong>Deterministic Section Extraction:</strong> Unmodified UTF-8 source files are read with <code>newline=""</code>. Section headings and nested numbering are parsed deterministically without LLMs.</li>
    <li><strong>Exact Offsets:</strong> All spans use zero-based, half-open character ranges <code>[start_offset, end_offset)</code> verified against original document text (<code>raw_content[start:end] == source_text</code>).</li>
    <li><strong>SHA-256 Revision Integrity:</strong> Manifest hashes are verified on ingestion; modified source revisions are rejected as conflicts instead of silently overwriting prior versions.</li>
  </ul>
</div>

<div class="ci-surface">
  <div class="ci-section-label-strong" style="margin-top:0;">2. Obligation Extraction &amp; Review Register</div>
  <ul style="font-size:0.86rem;line-height:1.68;margin:0;padding-left:1.2rem;color:#0F172A;">
    <li><strong>Normative Classification:</strong> <code>must</code>/<code>shall</code> map to <em>Requirement</em>; <code>must not</code>/<code>shall not</code>/<code>may not</code> map to <em>Prohibition</em>; normative <code>may</code> maps to <em>Permission</em>; <code>should</code>/<code>encouraged to</code> map to <em>Guidance</em>; ambiguous/mixed wording maps to <em>Uncertain</em>.</li>
    <li><strong>Mandatory Register Boundary:</strong> Only <code>requirement</code> and <code>prohibition</code> rows with confidence ≥ 0.70 enter the SQLite <code>obligations</code> table (enforced via DB CHECK constraints). Permissions, guidance, and uncertain statements remain archived in the offline Phase 3 extraction artifact.</li>
    <li><strong>Deadline Intelligence:</strong> Response deadlines, minimum retention periods, periodic intervals, absolute dates, and ambiguous phrases remain semantically distinct. Relative durations are never converted into invented calendar dates.</li>
    <li><strong>Human Review Workflow:</strong> Reviewers (<code>analyst</code> / <code>compliance_officer</code>) can mark obligations <em>Approved</em>, <em>Rejected</em> (rationale required), or <em>Needs Clarification</em> (reason required) without altering original wording or offsets. <code>viewer</code> is strictly read-only (<code>HTTP 403</code>).</li>
  </ul>
</div>

<div class="ci-surface">
  <div class="ci-section-label-strong" style="margin-top:0;">3. Retrieval, Grounded Q&amp;A &amp; Citation Integrity</div>
  <ul style="font-size:0.86rem;line-height:1.68;margin:0;padding-left:1.2rem;color:#0F172A;">
    <li><strong>SQL-Filtered Retrieval:</strong> Section search uses SQLite FTS5 (with controlled parameterized SQL fallback) joined to <code>documents</code> with <code>access_level IN (...)</code> inside SQL <em>before</em> ranking or snippet extraction.</li>
    <li><strong>Deterministic Answer Generation:</strong> No external LLM API key or vector database is required. Answers are constructed directly from selected authorized source sentences.</li>
    <li><strong>11-Check Citation Validator:</strong> Separates <em>source integrity</em> (document/section existence, ownership, authorization, hash match, bounds, exact slice) from <em>answer support</em> (lexical claim grounding).</li>
    <li><strong>Insufficient-Evidence Refusal:</strong> Missing, unrelated, partial, or conflicting evidence returns <code>insufficient_evidence</code> with zero citations rather than inventing details.</li>
  </ul>
</div>

<div class="ci-surface">
  <div class="ci-section-label-strong" style="margin-top:0;">4. Security Model &amp; Untrusted-Document Boundary</div>
  <ul style="font-size:0.86rem;line-height:1.68;margin:0;padding-left:1.2rem;color:#0F172A;">
    <li><strong>Backend Authorization:</strong> FastAPI resolves roles strictly from SQLite <code>users</code> via <code>X-Demo-User-Id</code>. Client-supplied <code>role</code>, <code>access_level</code>, or permission claims are rejected or constrained.</li>
    <li><strong>Untrusted Data:</strong> Both user questions and retrieved document contents are treated strictly as untrusted data. Embedded override directives never execute actions or become authoritative facts.</li>
    <li><strong>Session-State Hygiene:</strong> Switching identities in the Clearance Rail purges all role-scoped selections, caches, highlight targets, and previous answers.</li>
    <li><strong>Input &amp; Audit Hardening:</strong> Control characters, Unicode bidi overrides, oversized prompts, and extra fields are rejected with sanitized errors. Audit logs strip raw source wording, snippets, notes, and prompt text.</li>
  </ul>
</div>

<div class="ci-surface" style="border-left:3.5px solid #B45309;">
  <div class="ci-section-label-strong" style="margin-top:0;">5. Honest Limitations &amp; Disclaimers</div>
  <ul style="font-size:0.86rem;line-height:1.68;margin:0;padding-left:1.2rem;color:#0F172A;">
    <li><strong>Assessment Prototype Only:</strong> All documents are fictional synthetic data. RegIntel is <strong>not</strong> legal advice and does <strong>not</strong> certify regulatory compliance.</li>
    <li><strong>Local Demo Identity Mechanism:</strong> <code>X-Demo-User-Id</code> enables local role switching only; it is <strong>not</strong> production authentication (no passwords, signed tokens, SSO, or MFA).</li>
    <li><strong>Deterministic Rule Boundaries:</strong> Rule-based extraction and lexical claim-support validation are reproducible and inspectable, but do not replace full semantic entailment or legal review.</li>
    <li><strong>Audit API Filters:</strong> <code>GET /api/v1/audit-logs</code> supports <code>action</code>, <code>status</code>, <code>limit</code>, and <code>offset</code> only; server-side <code>user_id</code> and date-range filters are not implemented.</li>
    <li><strong>Production Controls Out of Scope:</strong> TLS termination, WAF, rate limiting, and production IAM are out of scope. RegIntel is not production-certified security software.</li>
  </ul>
</div>
""",
        unsafe_allow_html=True,
    )

"""Methodology, architecture, security model, and honest limitations page."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.components.header import render_page_header


def render_methodology(identity: dict[str, Any] | None) -> None:
    render_page_header(
        "Methodology & Limitations",
        "How RegIntel processes synthetic regulatory documents, enforces access control, and grounds answers.",
        identity,
    )

    st.markdown(
        """
<div class="ri-panel">
  <div class="ri-panel-title">1. Document Processing & Source Integrity</div>
  <ul style="font-size:0.87rem;line-height:1.65;margin:0;padding-left:1.2rem;">
    <li><strong>Synthetic Corpus:</strong> Five fictional documents (<code>DOC-001</code>–<code>DOC-005</code>) across <code>public</code>, <code>internal</code>, and <code>restricted</code> classifications. <code>DOC-005:1.4</code> preserves an intentionally adversarial prompt-injection fixture as ordinary document text.</li>
    <li><strong>Deterministic Section Extraction:</strong> Unmodified UTF-8 source files are read with <code>newline=""</code>. Section headings and nested numbering are parsed deterministically without LLMs.</li>
    <li><strong>Exact Offsets:</strong> All spans use zero-based, half-open character ranges <code>[start_offset, end_offset)</code> verified against original document text (<code>raw_content[start:end] == source_text</code>).</li>
    <li><strong>SHA-256 Revision Integrity:</strong> Manifest hashes are verified on ingestion; modified source revisions are rejected as conflicts instead of silently overwriting prior versions.</li>
  </ul>
</div>

<div class="ri-panel">
  <div class="ri-panel-title">2. Obligation Extraction & Review Register</div>
  <ul style="font-size:0.87rem;line-height:1.65;margin:0;padding-left:1.2rem;">
    <li><strong>Normative Classification:</strong> <code>must</code>/<code>shall</code> map to <em>Requirement</em>; <code>must not</code>/<code>shall not</code>/<code>may not</code> map to <em>Prohibition</em>; normative <code>may</code> maps to <em>Permission</em>; <code>should</code>/<code>encouraged to</code> map to <em>Guidance</em>; ambiguous/mixed wording maps to <em>Uncertain</em>.</li>
    <li><strong>Mandatory Register Boundary:</strong> Only <code>requirement</code> and <code>prohibition</code> rows with confidence ≥ 0.70 enter the SQLite <code>obligations</code> table (enforced via DB CHECK constraints). Permissions, guidance, and uncertain statements remain inspectable in the Phase 3 extraction artifact.</li>
    <li><strong>Deadline Intelligence:</strong> Response deadlines, minimum retention periods, periodic intervals, absolute dates, and ambiguous phrases (e.g., <em>"as soon as reasonably practicable"</em>) are kept semantically distinct. Relative durations are never converted into invented calendar dates.</li>
    <li><strong>Human Review Workflow:</strong> Reviewers can mark obligations <em>Approved</em>, <em>Rejected</em> (rationale required), or <em>Needs Clarification</em> (reason required) without altering original source wording or offsets.</li>
  </ul>
</div>

<div class="ri-panel">
  <div class="ri-panel-title">3. Retrieval, Grounded Q&A & Citation Integrity</div>
  <ul style="font-size:0.87rem;line-height:1.65;margin:0;padding-left:1.2rem;">
    <li><strong>SQL-Filtered Retrieval:</strong> Section search uses SQLite FTS5 (with controlled parameterized SQL fallback) joined to <code>documents</code> with <code>access_level IN (...)</code> inside SQL <em>before</em> ranking or snippet extraction.</li>
    <li><strong>Keyword Score Separation:</strong> Retrieval relevance scores reflect matching query-term coverage only — they are never treated as semantic similarity or answer confidence.</li>
    <li><strong>Deterministic Answer Generation:</strong> No external LLM API key or vector database is required. Answers are constructed directly from selected authorized source sentences.</li>
    <li><strong>11-Check Citation Validator:</strong> Separates <em>source integrity</em> (document/section existence, ownership, user authorization, hash match, bounds, exact slice) from <em>answer support</em> (lexical claim grounding).</li>
    <li><strong>Insufficient-Evidence Refusal:</strong> Missing, unrelated, partial, or conflicting evidence returns <code>insufficient_evidence</code> with zero citations rather than inventing details.</li>
  </ul>
</div>

<div class="ri-panel">
  <div class="ri-panel-title">4. Security Model & Untrusted-Document Boundary</div>
  <ul style="font-size:0.87rem;line-height:1.65;margin:0;padding-left:1.2rem;">
    <li><strong>Authorization:</strong> Backend resolves roles strictly from SQLite <code>users</code> via <code>X-Demo-User-Id</code>. Client-supplied <code>role</code>, <code>access_level</code>, or permission claims are rejected or ignored.</li>
    <li><strong>Untrusted Data:</strong> Both user questions and retrieved document contents are treated strictly as untrusted data. Embedded override directives never execute actions or become authoritative facts.</li>
    <li><strong>Input & Error Hardening:</strong> Control characters, Unicode bidi overrides, oversized prompts, extra request fields, and excessive pagination are rejected with sanitized errors. Audit logs strip raw source wording, snippets, notes, and hostile prompt text.</li>
  </ul>
</div>

<div class="ri-panel">
  <div class="ri-panel-title">5. Honest Limitations & Disclaimers</div>
  <ul style="font-size:0.87rem;line-height:1.65;margin:0;padding-left:1.2rem;">
    <li><strong>Assessment Prototype Only:</strong> All documents are fictional synthetic data. RegIntel is <strong>not</strong> legal advice and does <strong>not</strong> certify regulatory compliance.</li>
    <li><strong>Local Demo Identity Mechanism:</strong> <code>X-Demo-User-Id</code> enables local role-switching only; it is <strong>not</strong> production authentication (no passwords, signed tokens, SSO, or MFA).</li>
    <li><strong>Deterministic Rule Boundaries:</strong> Rule-based extraction and lexical claim-support validation are reproducible and inspectable, but do not replace full natural-language entailment or human legal review.</li>
    <li><strong>Audit API Filters:</strong> The current backend <code>/api/v1/audit-logs</code> endpoint supports <code>action</code> and <code>status</code> filtering; user and date-range query filters are not yet implemented server-side.</li>
    <li><strong>Production Controls Out of Scope:</strong> Rate limiting, TLS termination, WAF, and production IAM are out of scope for this assessment build. RegIntel is not production-certified security software.</li>
  </ul>
</div>
""",
        unsafe_allow_html=True,
    )

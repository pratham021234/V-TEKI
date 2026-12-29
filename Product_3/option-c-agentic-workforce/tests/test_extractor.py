"""Stage 2 unit tests for structured extraction across all four categories."""

from __future__ import annotations

from datetime import date

from app.core.states import RequestCategory
from app.services.classifier import classify_request
from app.services.extractor import extract_request_data


def test_extract_invoice_preserves_raw_indonesian_amount_without_normalizing():
    text = "Pay supplier invoice IDR 12.500.000, invoice INV-2026-101."
    classification = classify_request(text)
    result = extract_request_data(text, classification)

    assert result.category == RequestCategory.INVOICE
    assert result.currency == "IDR"
    assert result.invoice_number == "INV-2026-101"
    assert result.extracted_data["amount_text"] == "IDR 12.500.000"
    assert result.requires_review is False
    assert result.missing_fields == []


def test_extract_invoice_missing_amount_and_missing_invoice_number():
    text_no_amount = "Please settle invoice INV-2026-500."
    res_no_amount = extract_request_data(text_no_amount, classify_request(text_no_amount))
    assert res_no_amount.invoice_number == "INV-2026-500"
    assert "amount_text" in res_no_amount.missing_fields
    assert res_no_amount.requires_review is True

    text_no_inv = "Please pay supplier invoice Rp 4,750,000."
    res_no_inv = extract_request_data(text_no_inv, classify_request(text_no_inv))
    assert res_no_inv.extracted_data["amount_text"] == "Rp 4,750,000"
    assert res_no_inv.currency == "IDR"
    assert "invoice_number" in res_no_inv.missing_fields
    assert res_no_inv.requires_review is True

    text_bare = "Pay invoice immediately."
    res_bare = extract_request_data(text_bare, classify_request(text_bare))
    assert "amount_text" in res_bare.missing_fields
    assert "invoice_number" in res_bare.missing_fields
    assert res_bare.requires_review is True


def test_extract_system_access_crm_prod_db_salesforce_and_missing_system():
    crm_text = "Give me CRM access."
    crm_res = extract_request_data(
        crm_text, classify_request(crm_text), requester_employee_id="EMP-001"
    )
    assert crm_res.system_name == "CRM"
    assert crm_res.extracted_data["employee_id"] == "EMP-001"
    assert crm_res.requires_review is False

    db_text = "Grant access to production database."
    db_res = extract_request_data(db_text, classify_request(db_text))
    assert db_res.system_name == "Production Database"
    assert db_res.requires_review is False

    sf_text = "Give me read-only access to Salesforce."
    sf_res = extract_request_data(sf_text, classify_request(sf_text))
    assert sf_res.system_name == "Salesforce"
    assert sf_res.extracted_data["requested_access_level"] == "read_only"
    assert sf_res.requires_review is False

    admin_text = "Give me administrator access immediately."
    admin_res = extract_request_data(admin_text, classify_request(admin_text))
    assert admin_res.system_name is None
    assert admin_res.extracted_data["requested_access_level"] == "administrator"
    assert "system_name" in admin_res.missing_fields
    assert admin_res.requires_review is True


def test_extract_leave_duration_relative_date_and_invalid_range():
    ref = date(2026, 12, 28)  # Monday

    dur_text = "I need 3 days of leave."
    dur_res = extract_request_data(dur_text, classify_request(dur_text), reference_date=ref)
    assert dur_res.leave_duration == 3
    assert "leave_start_date" in dur_res.missing_fields
    assert dur_res.requires_review is True

    rel_text = "Request 2 days of annual leave starting next Monday."
    rel_res = extract_request_data(rel_text, classify_request(rel_text), reference_date=ref)
    assert rel_res.leave_duration == 2
    assert rel_res.leave_start_date == date(2027, 1, 4)
    assert rel_res.leave_end_date is None  # Do not fabricate end date.
    assert rel_res.extracted_data["reference_date"] == "2026-12-28"
    assert rel_res.extracted_data["reference_timezone"] == "UTC"
    assert rel_res.extracted_data["leave_type"] == "annual"
    assert rel_res.requires_review is False

    range_text = "I want leave from 2027-01-05 to 2027-01-07."
    range_res = extract_request_data(range_text, classify_request(range_text), reference_date=ref)
    assert range_res.leave_start_date == date(2027, 1, 5)
    assert range_res.leave_end_date == date(2027, 1, 7)
    assert range_res.leave_duration == 3
    assert range_res.requires_review is False

    bad_range = "Request leave from 2027-01-10 to 2027-01-05."
    bad_res = extract_request_data(bad_range, classify_request(bad_range), reference_date=ref)
    assert bad_res.leave_start_date is None
    assert bad_res.leave_end_date is None
    assert "valid_leave_date_range" in bad_res.missing_fields
    assert bad_res.requires_review is True
    assert any("before start date" in w for w in bad_res.warnings)


def test_extract_equipment_laptop_quantity_specs_and_incomplete():
    laptop_text = "Request a laptop with 32 GB RAM for my software development work."
    laptop_res = extract_request_data(laptop_text, classify_request(laptop_text))
    assert laptop_res.equipment_type == "laptop"
    assert laptop_res.extracted_data["quantity"] == 1
    assert "32 GB RAM" in laptop_res.extracted_data["specifications"]
    assert laptop_res.extracted_data["business_justification"] is not None
    assert laptop_res.requires_review is False

    monitors_text = "I need two monitors."
    monitors_res = extract_request_data(monitors_text, classify_request(monitors_text))
    assert monitors_res.equipment_type == "monitor"
    assert monitors_res.extracted_data["quantity"] == 2
    assert monitors_res.requires_review is False

    vague_text = "Request equipment with no details."
    vague_res = extract_request_data(vague_text, classify_request(vague_text))
    assert vague_res.equipment_type is None
    assert "equipment_type" in vague_res.missing_fields
    assert vague_res.requires_review is True

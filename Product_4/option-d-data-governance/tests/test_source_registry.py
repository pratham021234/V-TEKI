"""API and service tests for data source registration and metadata management."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR
from app.database.connection import get_db
from app.main import app


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Return a FastAPI TestClient wired to an isolated in-memory DB session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_register_valid_csv_source_and_preserve_missing_metadata(
    api_client: TestClient,
) -> None:
    """POST /api/sources creates source (201), stores hash, keeps nulls, hides abs path."""
    response = api_client.post(
        "/api/sources",
        json={
            "source_name": "HR Records",
            "source_type": "CSV",
            "file_path": "data/employees.csv",
            "owner": None,
            "description": "Synthetic HR records",
            "access_level": "all_staff",
            "business_purpose": "   ",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["source_id"] == "SRC-001"
    assert body["source_name"] == "HR Records"
    assert body["source_type"] == "CSV"
    assert body["file_path"] == "data/employees.csv"
    assert not Path(body["file_path"]).is_absolute()
    assert str(BASE_DIR).lower() not in body["file_path"].lower()
    assert body["owner"] is None
    assert body["business_purpose"] is None
    assert body["scan_status"] == "PENDING"
    assert body["file_hash"] and len(body["file_hash"]) == 64
    assert body["created_at"] and body["updated_at"]


def test_reject_client_supplied_source_id_and_unsupported_source_type(
    api_client: TestClient,
) -> None:
    """Client-supplied source_id and unsupported source_type return 422."""
    with_id = api_client.post(
        "/api/sources",
        json={
            "source_id": "SRC-999",
            "source_name": "Customer CRM",
            "source_type": "CSV",
            "file_path": "data/customers.csv",
        },
    )
    assert with_id.status_code == 422

    bad_type = api_client.post(
        "/api/sources",
        json={
            "source_name": "Parquet Data",
            "source_type": "PARQUET",
            "file_path": "data/customers.csv",
        },
    )
    assert bad_type.status_code == 422


def test_reject_nonexistent_bad_extension_traversal_and_external_paths(
    api_client: TestClient,
) -> None:
    """File access restrictions block missing, non-CSV, traversal, and external paths."""
    missing = api_client.post(
        "/api/sources",
        json={
            "source_name": "Missing",
            "source_type": "CSV",
            "file_path": "data/does_not_exist.csv",
        },
    )
    assert missing.status_code == 404

    bad_ext = api_client.post(
        "/api/sources",
        json={
            "source_name": "Bad Extension",
            "source_type": "CSV",
            "file_path": "data/sources.json",
        },
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["error"] == "unsupported_file_type"

    traversal = api_client.post(
        "/api/sources",
        json={
            "source_name": "Traversal",
            "source_type": "CSV",
            "file_path": "../secret.csv",
        },
    )
    assert traversal.status_code == 400
    assert traversal.json()["error"] == "path_outside_data_dir"

    external = api_client.post(
        "/api/sources",
        json={
            "source_name": "External Abs",
            "source_type": "CSV",
            "file_path": "C:\\Windows\\System32\\drivers\\etc\\hosts",
        },
    )
    assert external.status_code == 400
    assert external.json()["error"] == "path_outside_data_dir"


def test_list_get_update_and_reject_duplicate_registration(
    api_client: TestClient,
) -> None:
    """List, get, update metadata, 404 handling, and 409 duplicate rejection work."""
    created = api_client.post(
        "/api/sources",
        json={
            "source_name": "Customer CRM",
            "source_type": "CSV",
            "file_path": "data/customers.csv",
            "owner": "Customer Operations",
            "description": "CRM dataset",
            "access_level": "all_staff",
            "business_purpose": "Customer support",
        },
    )
    assert created.status_code == 201
    source_id = created.json()["source_id"]

    # Duplicate by same path via bare filename rejected with 409.
    dup_path = api_client.post(
        "/api/sources",
        json={
            "source_name": "Customer CRM Duplicate",
            "source_type": "CSV",
            "file_path": "customers.csv",
        },
    )
    assert dup_path.status_code == 409

    # Duplicate by same name rejected with 409.
    dup_name = api_client.post(
        "/api/sources",
        json={
            "source_name": "customer crm",
            "source_type": "CSV",
            "file_path": "data/orders.csv",
        },
    )
    assert dup_name.status_code == 409

    # List returns registered source.
    listed = api_client.get("/api/sources")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["source_id"] == source_id

    # Retrieve individual source.
    fetched = api_client.get(f"/api/sources/{source_id}")
    assert fetched.status_code == 200
    assert fetched.json()["source_name"] == "Customer CRM"

    # Update mutable metadata; omitted fields remain unchanged.
    updated = api_client.patch(
        f"/api/sources/{source_id}",
        json={"access_level": "internal", "description": "Updated CRM description"},
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["access_level"] == "internal"
    assert updated_body["description"] == "Updated CRM description"
    assert updated_body["owner"] == "Customer Operations"

    # Explicitly clear optional field to null.
    cleared = api_client.patch(
        f"/api/sources/{source_id}",
        json={"business_purpose": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["business_purpose"] is None

    # Unknown source returns 404.
    assert api_client.get("/api/sources/SRC-999").status_code == 404
    assert api_client.patch("/api/sources/SRC-999", json={"owner": "Team"}).status_code == 404

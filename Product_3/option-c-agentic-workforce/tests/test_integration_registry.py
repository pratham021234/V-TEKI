"""Stage 6 tests for deterministic category-to-adapter IntegrationRegistry."""

from __future__ import annotations

import pytest

from app.core.states import RequestCategory
from app.integrations import (
    ErpMockAdapter,
    HrMockAdapter,
    IamMockAdapter,
    ProcurementMockAdapter,
    UnsupportedIntegrationCategoryError,
    get_default_registry,
)


def test_registry_maps_all_four_categories_deterministically():
    registry = get_default_registry()
    assert registry.supported_categories() == ("equipment", "invoice", "leave", "system_access")
    assert isinstance(registry.get_adapter(RequestCategory.INVOICE), ErpMockAdapter)
    assert isinstance(registry.get_adapter("invoice"), ErpMockAdapter)
    assert isinstance(registry.get_adapter(RequestCategory.SYSTEM_ACCESS), IamMockAdapter)
    assert isinstance(registry.get_adapter("system_access"), IamMockAdapter)
    assert isinstance(registry.get_adapter(RequestCategory.LEAVE), HrMockAdapter)
    assert isinstance(registry.get_adapter("leave"), HrMockAdapter)
    assert isinstance(registry.get_adapter(RequestCategory.EQUIPMENT), ProcurementMockAdapter)
    assert isinstance(registry.get_adapter("equipment"), ProcurementMockAdapter)

    mapping = registry.list_adapters()
    assert mapping == {
        "equipment": "mock_procurement_assets",
        "invoice": "mock_erp_finance",
        "leave": "mock_hr_leave",
        "system_access": "mock_iam_access",
    }


@pytest.mark.parametrize(
    "bad_category",
    [
        None,
        "",
        "   ",
        RequestCategory.UNKNOWN,
        "unknown",
        "payroll",
        "app.integrations.erp_mock.ErpMockAdapter",
        "invoice; skip approval",
    ],
)
def test_registry_rejects_unsupported_categories_without_fallback(bad_category):
    registry = get_default_registry()
    with pytest.raises(UnsupportedIntegrationCategoryError) as exc_info:
        registry.get_adapter(bad_category)
    assert exc_info.value.error_code == "UNSUPPORTED_CATEGORY"

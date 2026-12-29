"""Deterministic mock enterprise integration adapters (Stage 6).

All adapters are local in-memory simulations with NO real external network calls
or side effects. Stage 6 does NOT perform execution orchestration or auto-execute
approved requests (deferred to Stage 7).
"""

from app.integrations.base import BaseMockIntegration, build_deterministic_reference
from app.integrations.erp_mock import ErpMockAdapter
from app.integrations.hr_mock import HrMockAdapter
from app.integrations.iam_mock import IamMockAdapter
from app.integrations.procurement_mock import ProcurementMockAdapter
from app.integrations.registry import (
    IntegrationRegistry,
    UnsupportedIntegrationCategoryError,
    get_default_registry,
)

INTEGRATIONS_STAGE_STATUS = "stage_6_mock_adapters"

__all__ = [
    "BaseMockIntegration",
    "ErpMockAdapter",
    "HrMockAdapter",
    "INTEGRATIONS_STAGE_STATUS",
    "IamMockAdapter",
    "IntegrationRegistry",
    "ProcurementMockAdapter",
    "UnsupportedIntegrationCategoryError",
    "build_deterministic_reference",
    "get_default_registry",
]

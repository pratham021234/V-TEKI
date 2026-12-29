"""Deterministic category-to-adapter registry for WorkFlowGuard mock integrations.

No dynamic class loading, no request-text routing, and no silent fallbacks.
Unsupported or unknown categories fail explicitly with ``UNSUPPORTED_CATEGORY``.
"""

from __future__ import annotations

from app.core.states import RequestCategory
from app.integrations.base import BaseMockIntegration
from app.integrations.erp_mock import ErpMockAdapter
from app.integrations.hr_mock import HrMockAdapter
from app.integrations.iam_mock import IamMockAdapter
from app.integrations.procurement_mock import ProcurementMockAdapter
from app.schemas.integration import IntegrationErrorCode


class UnsupportedIntegrationCategoryError(ValueError):
    """Raised when no mock adapter is registered for the requested category."""

    error_code: str = IntegrationErrorCode.UNSUPPORTED_CATEGORY.value

    def __init__(self, category: str | None) -> None:
        super().__init__(
            f"Unsupported integration category: {category!r}. "
            "Supported categories: equipment, invoice, leave, system_access."
        )
        self.category = category


class IntegrationRegistry:
    """Explicit static mapping from WorkFlowGuard request categories to mock adapters."""

    def __init__(
        self,
        adapters: dict[RequestCategory, BaseMockIntegration] | None = None,
    ) -> None:
        if adapters is None:
            self._adapters: dict[RequestCategory, BaseMockIntegration] = {
                RequestCategory.INVOICE: ErpMockAdapter(),
                RequestCategory.SYSTEM_ACCESS: IamMockAdapter(),
                RequestCategory.LEAVE: HrMockAdapter(),
                RequestCategory.EQUIPMENT: ProcurementMockAdapter(),
            }
        else:
            self._adapters = dict(adapters)

    def supported_categories(self) -> tuple[str, ...]:
        """Return sorted supported category names."""
        return tuple(sorted(cat.value for cat in self._adapters))

    def get_adapter(self, category: RequestCategory | str | None) -> BaseMockIntegration:
        """Return the registered adapter for ``category`` or raise explicitly."""
        if category is None:
            raise UnsupportedIntegrationCategoryError(None)
        if isinstance(category, RequestCategory):
            resolved = category
        else:
            cleaned = str(category).strip().lower()
            if not cleaned:
                raise UnsupportedIntegrationCategoryError(category)
            try:
                resolved = RequestCategory(cleaned)
            except ValueError as exc:
                raise UnsupportedIntegrationCategoryError(category) from exc

        adapter = self._adapters.get(resolved)
        if adapter is None:
            raise UnsupportedIntegrationCategoryError(resolved.value)
        return adapter

    def list_adapters(self) -> dict[str, str]:
        """Return a mapping of category name to registered adapter integration name."""
        return {cat.value: adapter.integration_name for cat, adapter in sorted(self._adapters.items(), key=lambda x: x[0].value)}


def get_default_registry() -> IntegrationRegistry:
    """Return a fresh default registry wired to the four deterministic mock adapters."""
    return IntegrationRegistry()

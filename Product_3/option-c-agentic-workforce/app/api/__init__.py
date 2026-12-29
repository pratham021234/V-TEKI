"""API routing package for WorkFlowGuard.

Stages 2–8 register request intake, classification, extraction, monetary
normalization, policy routing, human approval/rejection, approval queues,
controlled execution orchestration, retries, retrieval routes, operational
analytics, and audit search/timeline routes under ``settings.api_prefix``
(``/api``).
"""

from fastapi import APIRouter

from app.api.analytics import router as analytics_router
from app.api.approvals import router as approvals_router
from app.api.audit import router as audit_router
from app.api.executions import router as executions_router
from app.api.requests import router as requests_router

api_router = APIRouter()
api_router.include_router(requests_router)
api_router.include_router(approvals_router)
api_router.include_router(executions_router)
api_router.include_router(analytics_router)
api_router.include_router(audit_router)

__all__ = ["api_router"]

"""API endpoint for real-time governance analytics derived from SQLite state."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.governance import GovernanceAnalyticsResponse
from app.services.governance_analytics import get_governance_analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get(
    "/governance",
    response_model=GovernanceAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get aggregate governance analytics",
    description=(
        "Computes live inventory, sensitivity, finding, remediation, and transparent "
        "governance-health indicators from persisted records. Does not report legal compliance."
    ),
)
def governance_analytics_endpoint(
    db: Session = Depends(get_db),
) -> GovernanceAnalyticsResponse:
    """Return live aggregate governance metrics derived from persisted records."""
    return get_governance_analytics(db)

"""Health check endpoint verifying database connectivity and key table counts."""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.config import get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.database.connection import get_db
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.investigation import Investigation
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.schemas.domain import ApiHealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=ApiHealthResponse)
def health_check(db: Session = Depends(get_db)) -> ApiHealthResponse:
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        counts = {
            "customers": db.scalar(select(func.count()).select_from(Customer)) or 0,
            "devices": db.scalar(select(func.count()).select_from(Device)) or 0,
            "login_events": db.scalar(select(func.count()).select_from(LoginEvent)) or 0,
            "transactions": db.scalar(select(func.count()).select_from(Transaction)) or 0,
            "ingestion_runs": db.scalar(select(func.count()).select_from(IngestionRun)) or 0,
            "quarantine_records": db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0,
            "risk_snapshots": db.scalar(select(func.count()).select_from(RiskSnapshot)) or 0,
            "investigations": db.scalar(select(func.count()).select_from(Investigation)) or 0,
        }
    except SQLAlchemyError as exc:
        raise DatabaseUnavailableError("Database connectivity check failed.") from exc

    return ApiHealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=__version__,
        database_connected=True,
        counts=counts,
    )

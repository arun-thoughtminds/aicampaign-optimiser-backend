"""ThoughtMinds — Billing Routes"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from datetime import datetime

from database.connection import get_db

router = APIRouter()


@router.get("/{client_id}/invoice")
async def get_invoice(
    client_id: str,
    month: int = Query(default=None, description="Month (1-12)"),
    year: int = Query(default=None, description="Year"),
    db: Session = Depends(get_db),
):
    """Generate monthly invoice for a client."""
    if not month:
        month = datetime.utcnow().month
    if not year:
        year = datetime.utcnow().year

    from billing.engine import BillingEngine
    engine = BillingEngine(db)
    invoice = engine.calculate_monthly_invoice(client_id, month, year)

    return invoice


@router.get("/{client_id}/baseline-report")
async def get_baseline_report(client_id: str, db: Session = Depends(get_db)):
    """Generate or retrieve baseline report for client sign-off."""
    from billing.engine import BaselineReportGenerator
    generator = BaselineReportGenerator(db)
    result = generator.generate(client_id)

    return result


@router.post("/{client_id}/sign-baseline")
async def sign_baseline(
    client_id: str,
    signed_by: str = "authorized_contact",
    db: Session = Depends(get_db),
):
    """Record baseline sign-off by client's authorised contact."""
    from database.models import BaselineReport, Client

    baselines = (
        db.query(BaselineReport)
        .filter(BaselineReport.client_id == client_id, BaselineReport.is_active == True)
        .all()
    )

    if not baselines:
        return {"status": "error", "message": "No active baseline to sign"}

    for b in baselines:
        b.signed_at = datetime.utcnow()
        b.signed_by = signed_by

    client = db.query(Client).filter(Client.id == client_id).first()
    if client:
        client.baseline_signed = True
        client.onboarding_complete = True

    db.commit()

    return {
        "status": "signed",
        "client_id": client_id,
        "signed_by": signed_by,
        "campaigns_signed": len(baselines),
    }

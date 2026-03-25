"""ThoughtMinds — Client Management Routes"""

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Client

router = APIRouter()


class ClientCreate(BaseModel):
    name: str
    industry: Optional[str] = None
    campaign_objectives: Optional[str] = "Lead generation"
    monthly_budget_usd: float = 10000.0
    preferred_tone: str = "professional"
    slack_channel: Optional[str] = None
    escalation_email: Optional[str] = None
    escalation_contact_name: Optional[str] = None
    auto_execute_threshold_usd: float = 500.0
    max_single_action_usd: float = 2000.0
    base_fee_usd: float = 750.0


class ClientResponse(BaseModel):
    id: str
    name: str
    industry: Optional[str]
    is_active: bool
    onboarding_complete: bool
    baseline_signed: bool
    created_at: Optional[datetime]

    model_config = {"from_attributes": True}


@router.post("/", response_model=ClientResponse)
async def create_client(client_data: ClientCreate, db: Session = Depends(get_db)):
    """Onboard a new client."""
    client = Client(
        name=client_data.name,
        industry=client_data.industry,
        campaign_objectives=client_data.campaign_objectives,
        monthly_budget_usd=client_data.monthly_budget_usd,
        preferred_tone=client_data.preferred_tone,
        slack_channel=client_data.slack_channel,
        escalation_email=client_data.escalation_email,
        escalation_contact_name=client_data.escalation_contact_name,
        auto_execute_threshold_usd=client_data.auto_execute_threshold_usd,
        max_single_action_usd=client_data.max_single_action_usd,
        base_fee_usd=client_data.base_fee_usd,
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client


@router.get("/", response_model=list[ClientResponse])
async def list_clients(db: Session = Depends(get_db)):
    """List all clients."""
    return db.query(Client).all()


@router.get("/{client_id}", response_model=ClientResponse)
async def get_client(client_id: str, db: Session = Depends(get_db)):
    """Get a single client."""
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


@router.post("/{client_id}/backfill")
async def trigger_backfill(client_id: str, days: int = 90, db: Session = Depends(get_db)):
    """Trigger historical data backfill for a client."""
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    from ingestion.scheduler import IngestionScheduler
    scheduler = IngestionScheduler()
    scheduler.backfill_client(client_id, days=days)

    return {"status": "backfill_started", "client_id": client_id, "days": days}


@router.post("/{client_id}/run-pipeline")
async def run_pipeline(client_id: str, db: Session = Depends(get_db)):
    """Manually trigger the ML pipeline for a client."""
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    from ml.pipeline import MLPipeline
    pipeline = MLPipeline(db)
    output = pipeline.run(client_id)

    return output.model_dump()


@router.post("/{client_id}/poll")
async def trigger_poll(client_id: str, db: Session = Depends(get_db)):
    """Manually trigger an ingestion poll for a client."""
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    from ingestion.scheduler import IngestionScheduler
    scheduler = IngestionScheduler()
    scheduler.run_once(client_id)

    return {"status": "poll_complete", "client_id": client_id}

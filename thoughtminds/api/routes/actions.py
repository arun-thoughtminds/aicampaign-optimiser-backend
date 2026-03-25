"""ThoughtMinds — Action Log Routes"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import Optional

from database.connection import get_db
from database.models import ActionLog

router = APIRouter()


@router.get("/{client_id}")
async def get_actions(
    client_id: str,
    action_type: Optional[str] = Query(None),
    outcome: Optional[str] = Query(None),
    limit: int = Query(50, le=500),
    db: Session = Depends(get_db),
):
    """Get action log for a client."""
    query = db.query(ActionLog).filter(ActionLog.client_id == client_id)

    if action_type:
        query = query.filter(ActionLog.action_type == action_type)
    if outcome:
        query = query.filter(ActionLog.outcome == outcome)

    actions = query.order_by(ActionLog.created_at.desc()).limit(limit).all()

    return [
        {
            "id": a.id,
            "action_type": a.action_type,
            "platform": a.platform,
            "campaign_id": a.campaign_id,
            "amount_usd": a.amount_usd,
            "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
            "approved_at": a.approved_at.isoformat() if a.approved_at else None,
            "approved_by": a.approved_by,
            "pre_action_cpl": a.pre_action_cpl,
            "post_action_cpl": a.post_action_cpl,
            "confidence": a.model_confidence_at_trigger,
            "outcome": a.outcome,
            "reject_reason": a.reject_reason,
        }
        for a in actions
    ]


@router.post("/{client_id}/approve/{action_id}")
async def approve_action(
    client_id: str,
    action_id: int,
    approved_by: str = "api_user",
    db: Session = Depends(get_db),
):
    """Manually approve a pending action via API."""
    from database.models import AlertHistory
    from actions.executor import ActionExecutor

    alert = (
        db.query(AlertHistory)
        .filter(AlertHistory.id == action_id, AlertHistory.client_id == client_id)
        .first()
    )

    if not alert:
        return {"status": "error", "message": "Alert not found"}

    executor = ActionExecutor(db)
    result = executor.execute_from_alert(alert, approved_by=approved_by)

    return {"status": "executed", "result": result}

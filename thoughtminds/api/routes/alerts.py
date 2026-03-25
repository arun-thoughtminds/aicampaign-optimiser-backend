"""ThoughtMinds — Alert History Routes"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import Optional

from database.connection import get_db
from database.models import AlertHistory

router = APIRouter()


@router.get("/{client_id}")
async def get_alerts(
    client_id: str,
    severity: Optional[str] = Query(None, description="Filter by severity: low|medium|high"),
    response_filter: Optional[str] = Query(None, alias="response", description="Filter by response: approved|rejected|snoozed|pending"),
    limit: int = Query(50, le=500),
    db: Session = Depends(get_db),
):
    """Get alert history for a client."""
    query = db.query(AlertHistory).filter(AlertHistory.client_id == client_id)

    if severity:
        query = query.filter(AlertHistory.alert_severity == severity)
    if response_filter:
        query = query.filter(AlertHistory.response == response_filter)

    alerts = query.order_by(AlertHistory.created_at.desc()).limit(limit).all()

    return [
        {
            "id": a.id,
            "severity": a.alert_severity,
            "message": a.claude_message,
            "response": a.response,
            "response_at": a.response_at.isoformat() if a.response_at else None,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "anomalies": a.anomaly_data,
            "recommended_action": a.recommended_action,
        }
        for a in alerts
    ]

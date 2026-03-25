"""
ThoughtMinds — ML Output Schema
Pydantic models matching the exact JSON schema from PRD §5.6.
Used for the ML model → Claude agent handoff.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class Anomaly(BaseModel):
    """A single detected anomaly."""

    metric: str = Field(
        ...,
        description="Metric that is anomalous",
        examples=["cpl_usd", "roas", "frequency", "ctr_pct"],
    )
    platform: str = Field(
        ...,
        description="Platform where the anomaly was detected",
        examples=["google_ads", "meta_ads"],
    )
    campaign_id: str = Field(..., description="Affected campaign ID")
    campaign_name: str = Field(default="", description="Human-readable campaign name")
    current_value: float = Field(..., description="Current metric value")
    baseline_value: float = Field(..., description="Baseline metric value")
    deviation_pct: float = Field(..., description="Percentage deviation from baseline")
    consecutive_intervals: int = Field(
        ...,
        description="Number of consecutive intervals the anomaly has persisted",
    )


class RecommendedAction(BaseModel):
    """The top-ranked action recommended by the budget scenario scorer."""

    type: str = Field(
        ...,
        description="Action type",
        examples=["shift_budget", "pause_campaign", "adjust_bid", "escalate"],
    )
    from_platform: Optional[str] = Field(default=None)
    to_platform: Optional[str] = Field(default=None)
    from_campaign_id: Optional[str] = Field(default=None)
    to_campaign_id: Optional[str] = Field(default=None)
    amount_usd: float = Field(default=0.0, description="Dollar amount of the change")
    expected_cpl_delta_pct: float = Field(
        default=0.0,
        description="Expected CPL change as percentage (negative = improvement)",
    )
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Model confidence in this recommendation (0.0–1.0)",
    )


class BusinessRulesContext(BaseModel):
    """Client business rules injected into the alert payload."""

    budget_caps: dict = Field(default_factory=dict)
    frozen_campaigns: list[str] = Field(default_factory=list)
    max_single_action_usd: float = Field(default=2000.0)
    auto_execute_threshold_usd: float = Field(default=500.0)


class ModelOutput(BaseModel):
    """
    Complete ML model output — the exact payload Claude receives.
    Matches PRD §5.6 JSON schema.
    """

    client_id: str
    evaluated_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
        description="ISO timestamp of evaluation",
    )
    alert_required: bool = Field(
        default=False,
        description="Whether any anomaly crossed an actionable threshold",
    )
    alert_severity: Optional[str] = Field(
        default=None,
        description="Overall alert severity: low | medium | high",
    )
    anomalies: list[Anomaly] = Field(default_factory=list)
    recommended_action: Optional[RecommendedAction] = Field(default=None)
    business_rules_context: BusinessRulesContext = Field(
        default_factory=BusinessRulesContext,
    )

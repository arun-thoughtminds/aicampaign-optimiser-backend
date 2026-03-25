"""
ThoughtMinds — SQLAlchemy ORM Models
All core tables: clients, campaign_metrics, actions_log, baseline_reports, alert_history.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, String, Integer, Float, Boolean, Text, DateTime,
    Enum as SAEnum, JSON, ForeignKey, Index
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────

PLATFORMS = ("google_ads", "meta_ads", "hubspot", "salesforce")
ACTION_TYPES = ("shift_budget", "pause_campaign", "adjust_bid", "escalate")
OUTCOMES = ("pending", "improved", "no_change", "worsened")
ALERT_SEVERITIES = ("low", "medium", "high")


def _uuid() -> str:
    return str(uuid.uuid4())


# ──────────────────────────────────────────────
# Client
# ──────────────────────────────────────────────

class Client(Base):
    __tablename__ = "clients"

    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String(255), nullable=False)
    industry = Column(String(100))
    campaign_objectives = Column(Text)
    monthly_budget_usd = Column(Float, default=0.0)
    preferred_tone = Column(String(50), default="professional")

    # Business rules (JSON blob)
    budget_caps = Column(JSON, default=dict)
    brand_safety_rules = Column(JSON, default=list)
    frozen_campaigns = Column(JSON, default=list)
    max_single_action_usd = Column(Float, default=2000.0)

    # Approval thresholds
    auto_execute_threshold_usd = Column(Float, default=500.0)
    approval_required_threshold_usd = Column(Float, default=2000.0)

    # Communication
    slack_channel = Column(String(100))
    escalation_email = Column(String(255))
    escalation_contact_name = Column(String(255))

    # Billing
    base_fee_usd = Column(Float, default=750.0)
    performance_fee_pct = Column(Float, default=0.25)
    fee_cap_multiplier = Column(Float, default=5.0)
    contract_start_date = Column(DateTime)
    contract_months = Column(Integer, default=3)

    # Status
    is_active = Column(Boolean, default=True)
    onboarding_complete = Column(Boolean, default=False)
    baseline_signed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    metrics = relationship("CampaignMetric", back_populates="client")
    actions = relationship("ActionLog", back_populates="client")
    alerts = relationship("AlertHistory", back_populates="client")
    baselines = relationship("BaselineReport", back_populates="client")


# ──────────────────────────────────────────────
# Campaign Metrics (normalised)
# ──────────────────────────────────────────────

class CampaignMetric(Base):
    __tablename__ = "campaign_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String, ForeignKey("clients.id"), nullable=False, index=True)
    snapshot_at = Column(DateTime, nullable=False, index=True)
    platform = Column(String(20), nullable=False)  # google_ads | meta_ads
    campaign_id = Column(String(100), nullable=False)
    campaign_name = Column(String(255))
    geo = Column(String(100))
    spend_usd = Column(Float, default=0.0)
    impressions = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    conversions = Column(Integer, default=0)
    cpl_usd = Column(Float)     # spend / conversions
    cpc_usd = Column(Float)     # spend / clicks
    ctr_pct = Column(Float)     # clicks / impressions
    roas = Column(Float)        # revenue / spend
    frequency = Column(Float)   # Meta only
    budget_remaining_usd = Column(Float)
    daily_budget_usd = Column(Float)

    # Relationship
    client = relationship("Client", back_populates="metrics")

    __table_args__ = (
        Index("ix_metrics_client_snapshot", "client_id", "snapshot_at"),
        Index("ix_metrics_campaign", "client_id", "platform", "campaign_id"),
    )


# ──────────────────────────────────────────────
# Actions Log
# ──────────────────────────────────────────────

class ActionLog(Base):
    __tablename__ = "actions_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String, ForeignKey("clients.id"), nullable=False, index=True)
    action_type = Column(String(30), nullable=False)  # shift_budget | pause_campaign | adjust_bid | escalate
    platform = Column(String(20), nullable=False)
    campaign_id = Column(String(100), nullable=False)
    amount_usd = Column(Float, default=0.0)
    triggered_at = Column(DateTime, nullable=False)
    approved_at = Column(DateTime)
    approved_by = Column(String(100))  # user email or "auto"
    pre_action_cpl = Column(Float)
    post_action_cpl = Column(Float)
    model_confidence_at_trigger = Column(Float)
    claude_recommendation_text = Column(Text)
    outcome = Column(String(20), default="pending")  # pending | improved | no_change | worsened
    reject_reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    client = relationship("Client", back_populates="actions")


# ──────────────────────────────────────────────
# Baseline Reports
# ──────────────────────────────────────────────

class BaselineReport(Base):
    __tablename__ = "baseline_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String, ForeignKey("clients.id"), nullable=False, index=True)
    platform = Column(String(20), nullable=False)
    campaign_id = Column(String(100), nullable=False)
    campaign_name = Column(String(255))
    geo = Column(String(100))

    # Baseline metrics
    avg_cpl = Column(Float)
    std_cpl = Column(Float)
    avg_cpc = Column(Float)
    std_cpc = Column(Float)
    avg_ctr = Column(Float)
    std_ctr = Column(Float)
    avg_roas = Column(Float)
    std_roas = Column(Float)
    avg_frequency = Column(Float)  # Meta only

    # Pacing
    spend_pacing_curve = Column(JSON)  # hourly expected spend
    seasonal_index = Column(JSON)      # monthly seasonal multipliers

    # Status
    period_start = Column(DateTime, nullable=False)
    period_end = Column(DateTime, nullable=False)
    signed_at = Column(DateTime)
    signed_by = Column(String(255))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    client = relationship("Client", back_populates="baselines")


# ──────────────────────────────────────────────
# Alert History
# ──────────────────────────────────────────────

class AlertHistory(Base):
    __tablename__ = "alert_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String, ForeignKey("clients.id"), nullable=False, index=True)
    alert_severity = Column(String(10))  # low | medium | high
    anomaly_data = Column(JSON)          # full anomaly payload
    recommended_action = Column(JSON)    # recommended action payload
    claude_message = Column(Text)        # formatted alert text
    delivery_channel = Column(String(20), default="slack")  # slack | email
    delivery_status = Column(String(20), default="sent")    # sent | delivered | failed
    response = Column(String(20))        # approved | rejected | snoozed | pending
    response_at = Column(DateTime)
    snooze_until = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    client = relationship("Client", back_populates="alerts")

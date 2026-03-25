"""
ThoughtMinds — Test Fixtures (conftest.py)
Shared fixtures for all tests: mock client, DB session, sample metrics.
"""

import pytest
import uuid
from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, Client, CampaignMetric, BaselineReport


@pytest.fixture(scope="session")
def engine():
    """Create a test SQLite database."""
    engine = create_engine("sqlite:///./test_thoughtminds.db", echo=False)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    import os
    try:
        os.remove("./test_thoughtminds.db")
    except FileNotFoundError:
        pass


@pytest.fixture
def db(engine):
    """Create a test DB session with rollback after each test."""
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def sample_client(db):
    """Create a sample client for testing."""
    client = Client(
        id=str(uuid.uuid4()),
        name="Test Corp",
        industry="SaaS",
        campaign_objectives="Lead generation",
        monthly_budget_usd=50000,
        preferred_tone="professional",
        auto_execute_threshold_usd=500,
        max_single_action_usd=2000,
        budget_caps={"ggl-camp-001": 1000},
        frozen_campaigns=["frozen-camp-999"],
        slack_channel="#test-alerts",
        escalation_email="manager@testcorp.com",
        escalation_contact_name="Jane Manager",
        base_fee_usd=750,
        performance_fee_pct=0.25,
        fee_cap_multiplier=5.0,
        is_active=True,
    )
    db.add(client)
    db.commit()
    return client


@pytest.fixture
def sample_metrics(db, sample_client):
    """Insert 30 days of sample campaign metrics."""
    now = datetime.utcnow()
    metrics = []

    for day in range(30, 0, -1):
        ts = now - timedelta(days=day)
        for interval in range(0, 48, 8):  # every 4 hours
            snapshot = ts.replace(hour=(interval // 2) % 24, minute=0)

            # Google Ads campaign — normal performance
            m1 = CampaignMetric(
                client_id=sample_client.id,
                snapshot_at=snapshot,
                platform="google_ads",
                campaign_id="ggl-camp-001",
                campaign_name="Google Search — UAE — Brand",
                geo="UAE",
                spend_usd=12.50,
                impressions=1500,
                clicks=45,
                conversions=3,
                cpl_usd=70.00,
                cpc_usd=0.28,
                ctr_pct=3.0,
                roas=3.5,
                daily_budget_usd=500,
            )
            metrics.append(m1)

            # Meta Ads campaign — with degradation in recent days
            cpl = 75.0 if day > 5 else 94.0  # CPL spike in last 5 days
            conversions = 3 if day > 5 else 1
            m2 = CampaignMetric(
                client_id=sample_client.id,
                snapshot_at=snapshot,
                platform="meta_ads",
                campaign_id="meta-camp-001",
                campaign_name="Meta — UAE — Lead Gen — Lookalike",
                geo="UAE",
                spend_usd=15.00 if day > 5 else 20.00,
                impressions=2000,
                clicks=30,
                conversions=conversions,
                cpl_usd=cpl,
                cpc_usd=0.50,
                ctr_pct=1.5,
                roas=2.5 if day > 5 else 1.2,
                frequency=1.8 if day > 5 else 4.5,
                daily_budget_usd=600,
            )
            metrics.append(m2)

    db.add_all(metrics)
    db.commit()
    return metrics


@pytest.fixture
def sample_baselines(db, sample_client):
    """Create sample baseline reports."""
    baselines = [
        BaselineReport(
            client_id=sample_client.id,
            platform="google_ads",
            campaign_id="ggl-camp-001",
            campaign_name="Google Search — UAE — Brand",
            geo="UAE",
            avg_cpl=70.0,
            std_cpl=8.0,
            avg_cpc=0.28,
            std_cpc=0.05,
            avg_ctr=3.0,
            std_ctr=0.5,
            avg_roas=3.5,
            std_roas=0.8,
            spend_pacing_curve={"0": 5, "6": 8, "12": 15, "18": 12},
            period_start=datetime.utcnow() - timedelta(days=30),
            period_end=datetime.utcnow(),
            is_active=True,
        ),
        BaselineReport(
            client_id=sample_client.id,
            platform="meta_ads",
            campaign_id="meta-camp-001",
            campaign_name="Meta — UAE — Lead Gen — Lookalike",
            geo="UAE",
            avg_cpl=75.0,
            std_cpl=10.0,
            avg_cpc=0.50,
            std_cpc=0.08,
            avg_ctr=1.5,
            std_ctr=0.3,
            avg_roas=2.5,
            std_roas=0.6,
            avg_frequency=1.8,
            spend_pacing_curve={"0": 4, "6": 6, "12": 12, "18": 15, "20": 18},
            period_start=datetime.utcnow() - timedelta(days=30),
            period_end=datetime.utcnow(),
            is_active=True,
        ),
    ]
    db.add_all(baselines)
    db.commit()
    return baselines

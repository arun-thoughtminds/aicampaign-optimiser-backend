"""
ThoughtMinds — Baseline Computation Engine
Computes 30-day baselines per campaign/platform/geo/day-of-week/hour-of-day.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from database.connection import SessionLocal
from database.models import CampaignMetric, BaselineReport, Client

logger = logging.getLogger("thoughtminds.ml.baseline")


class BaselineEngine:
    """
    Computes and stores the 30-day performance baseline for a client.
    The baseline becomes the contractual benchmark after sign-off.
    """

    REQUIRED_DAYS = 30
    METRICS_COLS = ["cpl_usd", "cpc_usd", "ctr_pct", "roas", "frequency"]

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def compute_baseline(self, client_id: str) -> dict:
        """
        Compute baseline statistics for all campaigns of a client
        using the most recent 30 days of data.

        Returns a dict with per-campaign baseline stats.
        """
        cutoff = datetime.utcnow() - timedelta(days=self.REQUIRED_DAYS)

        records = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= cutoff,
            )
            .all()
        )

        if not records:
            logger.warning(f"[{client_id}] No data found for baseline computation")
            return {"client_id": client_id, "status": "insufficient_data", "campaigns": {}}

        # Convert to DataFrame
        df = pd.DataFrame([
            {
                "snapshot_at": r.snapshot_at,
                "platform": r.platform,
                "campaign_id": r.campaign_id,
                "campaign_name": r.campaign_name,
                "geo": r.geo,
                "cpl_usd": r.cpl_usd,
                "cpc_usd": r.cpc_usd,
                "ctr_pct": r.ctr_pct,
                "roas": r.roas,
                "frequency": r.frequency,
                "spend_usd": r.spend_usd,
                "daily_budget_usd": r.daily_budget_usd,
            }
            for r in records
        ])

        df["hour"] = pd.to_datetime(df["snapshot_at"]).dt.hour
        df["dow"] = pd.to_datetime(df["snapshot_at"]).dt.dayofweek

        baselines = {}
        grouped = df.groupby(["platform", "campaign_id"])

        for (platform, campaign_id), group in grouped:
            campaign_name = group["campaign_name"].iloc[0]
            geo = group["geo"].iloc[0]

            stats = {}
            for metric in self.METRICS_COLS:
                values = group[metric].dropna()
                if len(values) > 0:
                    stats[f"avg_{metric}"] = float(np.mean(values))
                    stats[f"std_{metric}"] = float(np.std(values))

            # Spend pacing curve (hourly expected spend)
            hourly = group.groupby("hour")["spend_usd"].mean()
            spend_pacing = {str(h): round(v, 2) for h, v in hourly.items()}

            # Day-of-week patterns
            dow_patterns = {}
            for metric in ["cpl_usd", "roas"]:
                dow_vals = group.groupby("dow")[metric].mean()
                dow_patterns[metric] = {str(d): round(v, 2) for d, v in dow_vals.items()}

            key = f"{platform}:{campaign_id}"
            baselines[key] = {
                "platform": platform,
                "campaign_id": campaign_id,
                "campaign_name": campaign_name,
                "geo": geo,
                **stats,
                "spend_pacing_curve": spend_pacing,
                "dow_patterns": dow_patterns,
                "data_points": len(group),
            }

        return {
            "client_id": client_id,
            "status": "computed",
            "period_start": cutoff.isoformat(),
            "period_end": datetime.utcnow().isoformat(),
            "campaigns": baselines,
        }

    def save_baseline(self, client_id: str, baseline_data: dict) -> list[BaselineReport]:
        """Persist computed baselines to the baseline_reports table."""
        reports = []
        for key, campaign_baseline in baseline_data.get("campaigns", {}).items():
            report = BaselineReport(
                client_id=client_id,
                platform=campaign_baseline["platform"],
                campaign_id=campaign_baseline["campaign_id"],
                campaign_name=campaign_baseline.get("campaign_name"),
                geo=campaign_baseline.get("geo"),
                avg_cpl=campaign_baseline.get("avg_cpl_usd"),
                std_cpl=campaign_baseline.get("std_cpl_usd"),
                avg_cpc=campaign_baseline.get("avg_cpc_usd"),
                std_cpc=campaign_baseline.get("std_cpc_usd"),
                avg_ctr=campaign_baseline.get("avg_ctr_pct"),
                std_ctr=campaign_baseline.get("std_ctr_pct"),
                avg_roas=campaign_baseline.get("avg_roas"),
                std_roas=campaign_baseline.get("std_roas"),
                avg_frequency=campaign_baseline.get("avg_frequency"),
                spend_pacing_curve=campaign_baseline.get("spend_pacing_curve"),
                period_start=datetime.fromisoformat(baseline_data["period_start"]),
                period_end=datetime.fromisoformat(baseline_data["period_end"]),
                is_active=True,
            )
            self.db.add(report)
            reports.append(report)

        self.db.commit()
        logger.info(f"[{client_id}] Saved {len(reports)} baseline reports")
        return reports

    def get_active_baseline(self, client_id: str) -> dict[str, dict]:
        """
        Load the currently active baseline for a client.
        Returns dict keyed by 'platform:campaign_id'.
        """
        reports = (
            self.db.query(BaselineReport)
            .filter(
                BaselineReport.client_id == client_id,
                BaselineReport.is_active == True,
            )
            .all()
        )

        baselines = {}
        for r in reports:
            key = f"{r.platform}:{r.campaign_id}"
            baselines[key] = {
                "platform": r.platform,
                "campaign_id": r.campaign_id,
                "campaign_name": r.campaign_name,
                "geo": r.geo,
                "avg_cpl": r.avg_cpl,
                "std_cpl": r.std_cpl,
                "avg_cpc": r.avg_cpc,
                "std_cpc": r.std_cpc,
                "avg_ctr": r.avg_ctr,
                "std_ctr": r.std_ctr,
                "avg_roas": r.avg_roas,
                "std_roas": r.std_roas,
                "avg_frequency": r.avg_frequency,
                "spend_pacing_curve": r.spend_pacing_curve,
            }

        return baselines

    def has_sufficient_data(self, client_id: str) -> tuple[bool, int]:
        """Check if client has enough data for full model (>= 90 days)."""
        earliest = (
            self.db.query(CampaignMetric.snapshot_at)
            .filter(CampaignMetric.client_id == client_id)
            .order_by(CampaignMetric.snapshot_at.asc())
            .first()
        )

        if not earliest:
            return False, 0

        days_of_data = (datetime.utcnow() - earliest[0]).days
        return days_of_data >= 90, days_of_data

"""
ThoughtMinds — Time-Series Spend Pacing (Prophet)
Detects if spend is ahead/behind expected daily curve.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import pandas as pd

from database.connection import SessionLocal
from database.models import CampaignMetric

logger = logging.getLogger("thoughtminds.ml.timeseries")


class SpendPacingAnalyzer:
    """
    Uses Facebook Prophet for spend pacing and seasonal forecasting.
    Detects if campaign spending is ahead/behind the expected daily curve.
    """

    def __init__(self, db: Optional[object] = None):
        self.db = db or SessionLocal()
        self._models: dict = {}  # keyed by "platform:campaign_id"

    def train(self, client_id: str, lookback_days: int = 90):
        """Train Prophet models per campaign for spend forecasting."""
        cutoff = datetime.utcnow() - timedelta(days=lookback_days)

        records = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= cutoff,
            )
            .order_by(CampaignMetric.snapshot_at.asc())
            .all()
        )

        if len(records) < 100:
            logger.warning(f"[{client_id}] Insufficient data for Prophet training")
            return False

        df = pd.DataFrame([
            {
                "ds": r.snapshot_at,
                "y": r.spend_usd or 0,
                "platform": r.platform,
                "campaign_id": r.campaign_id,
            }
            for r in records
        ])

        for (platform, campaign_id), group in df.groupby(["platform", "campaign_id"]):
            if len(group) < 50:
                continue

            try:
                from prophet import Prophet

                prophet_df = group[["ds", "y"]].copy()
                prophet_df["ds"] = pd.to_datetime(prophet_df["ds"])

                model = Prophet(
                    daily_seasonality=True,
                    weekly_seasonality=True,
                    yearly_seasonality=False,
                    changepoint_prior_scale=0.05,
                )
                model.fit(prophet_df)

                key = f"{platform}:{campaign_id}"
                self._models[key] = model
                logger.info(f"[{client_id}] Prophet model trained for {key}")

            except Exception as e:
                logger.warning(f"Prophet training failed for {platform}:{campaign_id}: {e}")

        return True

    def check_pacing(self, client_id: str) -> list[dict]:
        """
        Check current spend against Prophet forecast.
        Returns list of pacing alerts.
        """
        alerts = []
        now = datetime.utcnow()

        # Get the latest metrics
        latest = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= now - timedelta(hours=1),
            )
            .all()
        )

        for record in latest:
            key = f"{record.platform}:{record.campaign_id}"
            model = self._models.get(key)

            if not model:
                continue

            try:
                future = pd.DataFrame({"ds": [now]})
                forecast = model.predict(future)
                expected_spend = forecast["yhat"].iloc[0]
                actual_spend = record.spend_usd or 0

                if expected_spend > 0:
                    deviation_pct = (actual_spend - expected_spend) / expected_spend * 100

                    if abs(deviation_pct) > 20:
                        alerts.append({
                            "platform": record.platform,
                            "campaign_id": record.campaign_id,
                            "actual_spend": round(actual_spend, 2),
                            "expected_spend": round(expected_spend, 2),
                            "deviation_pct": round(deviation_pct, 1),
                            "direction": "ahead" if deviation_pct > 0 else "behind",
                        })

            except Exception as e:
                logger.warning(f"Pacing check failed for {key}: {e}")

        return alerts

    def forecast_daily_spend(self, client_id: str, days_ahead: int = 7) -> dict:
        """Forecast total daily spend for the next N days."""
        forecasts = {}
        now = datetime.utcnow()

        for key, model in self._models.items():
            try:
                future_dates = pd.DataFrame({
                    "ds": pd.date_range(start=now, periods=days_ahead * 48, freq="30min"),
                })
                forecast = model.predict(future_dates)

                daily = forecast.set_index("ds")["yhat"].resample("D").sum()
                forecasts[key] = {
                    str(date.date()): round(val, 2)
                    for date, val in daily.items()
                }

            except Exception as e:
                logger.warning(f"Forecast failed for {key}: {e}")

        return forecasts

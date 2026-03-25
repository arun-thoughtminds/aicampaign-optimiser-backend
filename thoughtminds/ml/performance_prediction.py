"""
ThoughtMinds — Performance Prediction (XGBoost)
Predicts CPL/ROAS trajectory for the next 24–48 hours.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from database.connection import SessionLocal
from database.models import CampaignMetric

logger = logging.getLogger("thoughtminds.ml.prediction")


class PerformancePredictor:
    """
    XGBoost regressor that predicts future CPL and ROAS
    based on historical features: metrics, day-of-week, hour, platform, geo, spend velocity.
    """

    def __init__(self, db: Optional[object] = None):
        self.db = db or SessionLocal()
        self._cpl_model: Optional[XGBRegressor] = None
        self._roas_model: Optional[XGBRegressor] = None

    def train(self, client_id: str, lookback_days: int = 90):
        """
        Train CPL and ROAS prediction models on historical data.
        Should be called during baseline establishment and monthly retraining.
        """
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

        if len(records) < 50:
            logger.warning(f"[{client_id}] Insufficient data for training ({len(records)} records)")
            return False

        df = self._prepare_features(records)

        # Train CPL model
        cpl_mask = df["cpl_usd"].notna() & (df["cpl_usd"] > 0)
        if cpl_mask.sum() > 30:
            X_cpl = df.loc[cpl_mask, self._feature_cols()]
            y_cpl = df.loc[cpl_mask, "cpl_usd"]
            self._cpl_model = XGBRegressor(
                n_estimators=100,
                max_depth=5,
                learning_rate=0.1,
                random_state=42,
            )
            self._cpl_model.fit(X_cpl, y_cpl)
            logger.info(f"[{client_id}] CPL model trained on {len(X_cpl)} samples")

        # Train ROAS model
        roas_mask = df["roas"].notna() & (df["roas"] > 0)
        if roas_mask.sum() > 30:
            X_roas = df.loc[roas_mask, self._feature_cols()]
            y_roas = df.loc[roas_mask, "roas"]
            self._roas_model = XGBRegressor(
                n_estimators=100,
                max_depth=5,
                learning_rate=0.1,
                random_state=42,
            )
            self._roas_model.fit(X_roas, y_roas)
            logger.info(f"[{client_id}] ROAS model trained on {len(X_roas)} samples")

        return True

    def predict(self, client_id: str, hours_ahead: int = 24) -> dict:
        """
        Predict CPL and ROAS for the next `hours_ahead` hours.
        Returns per-campaign predictions.
        """
        if not self._cpl_model:
            return {"status": "model_not_trained", "predictions": {}}

        # Get latest metrics as base
        latest = (
            self.db.query(CampaignMetric)
            .filter(CampaignMetric.client_id == client_id)
            .order_by(CampaignMetric.snapshot_at.desc())
            .limit(100)
            .all()
        )

        if not latest:
            return {"status": "no_data", "predictions": {}}

        df = self._prepare_features(latest)
        predictions = {}

        for (platform, campaign_id), group in df.groupby(["platform_str", "campaign_id_str"]):
            if len(group) == 0:
                continue

            row = group.iloc[0:1]
            features = row[self._feature_cols()]

            pred = {
                "platform": platform,
                "campaign_id": campaign_id,
            }

            if self._cpl_model:
                cpl_pred = float(self._cpl_model.predict(features)[0])
                pred["predicted_cpl_24h"] = round(cpl_pred, 2)

            if self._roas_model:
                roas_pred = float(self._roas_model.predict(features)[0])
                pred["predicted_roas_24h"] = round(roas_pred, 2)

            predictions[f"{platform}:{campaign_id}"] = pred

        return {"status": "ok", "predictions": predictions}

    def _prepare_features(self, records: list) -> pd.DataFrame:
        """Convert DB records to feature DataFrame."""
        rows = []
        for r in records:
            snapshot = r.snapshot_at if isinstance(r.snapshot_at, datetime) else datetime.fromisoformat(str(r.snapshot_at))
            rows.append({
                "snapshot_at": snapshot,
                "platform_str": r.platform,
                "campaign_id_str": r.campaign_id,
                "hour": snapshot.hour,
                "dow": snapshot.weekday(),
                "is_weekend": 1 if snapshot.weekday() >= 5 else 0,
                "platform_google": 1 if r.platform == "google_ads" else 0,
                "platform_meta": 1 if r.platform == "meta_ads" else 0,
                "spend_usd": r.spend_usd or 0,
                "impressions": r.impressions or 0,
                "clicks": r.clicks or 0,
                "conversions": r.conversions or 0,
                "cpl_usd": r.cpl_usd,
                "cpc_usd": r.cpc_usd or 0,
                "ctr_pct": r.ctr_pct or 0,
                "roas": r.roas,
                "frequency": r.frequency or 0,
                "daily_budget_usd": r.daily_budget_usd or 0,
            })

        df = pd.DataFrame(rows)

        # Compute spend velocity (spend change rate)
        df["spend_velocity"] = df.groupby(["platform_str", "campaign_id_str"])["spend_usd"].diff().fillna(0)

        return df

    def _feature_cols(self) -> list[str]:
        return [
            "hour", "dow", "is_weekend",
            "platform_google", "platform_meta",
            "spend_usd", "impressions", "clicks", "conversions",
            "cpc_usd", "ctr_pct", "frequency",
            "daily_budget_usd", "spend_velocity",
        ]

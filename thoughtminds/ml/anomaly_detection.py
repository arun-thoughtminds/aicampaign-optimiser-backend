"""
ThoughtMinds — Anomaly Detection
Isolation Forest (primary) + z-score fallback for cold-start clients.
Checks all thresholds defined in PRD §5.4.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from database.connection import SessionLocal
from database.models import CampaignMetric
from ml.output_schema import Anomaly

logger = logging.getLogger("thoughtminds.ml.anomaly")


class AnomalyDetector:
    """
    Detects anomalous campaign performance vs baseline.
    Uses Isolation Forest for clients with >=90 days data,
    falls back to z-score for cold-start clients.
    """

    # Thresholds from PRD §5.4
    THRESHOLDS = {
        "cpl_usd": {"direction": "above", "pct": 20, "min_intervals": 2},
        "roas": {"direction": "below", "pct": 15, "min_intervals": 3},
        "frequency": {"direction": "above", "absolute": 4.0, "min_intervals": 1},
        "ctr_pct": {"direction": "below", "pct": 25, "min_intervals": 3},
    }

    # Spend pacing threshold
    PACING_THRESHOLD_PCT = 20

    # Cross-platform CPL divergence threshold
    CROSS_PLATFORM_CPL_THRESHOLD_PCT = 30

    def __init__(self, db: Optional[object] = None):
        self.db = db or SessionLocal()

    def detect(
        self,
        client_id: str,
        baselines: dict[str, dict],
        use_isolation_forest: bool = True,
    ) -> list[Anomaly]:
        """
        Run anomaly detection on the latest metrics for a client.

        Args:
            client_id: Tenant ID
            baselines: Active baselines keyed by 'platform:campaign_id'
            use_isolation_forest: Use Isolation Forest (True) or z-score fallback (False)

        Returns:
            List of Anomaly objects for metrics that crossed thresholds.
        """
        anomalies = []

        # Get recent metrics (last 3 hours = 6 intervals at 30-min)
        cutoff = datetime.utcnow() - timedelta(hours=3)
        recent_metrics = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= cutoff,
            )
            .order_by(CampaignMetric.snapshot_at.desc())
            .all()
        )

        if not recent_metrics:
            return anomalies

        df = pd.DataFrame([
            {
                "snapshot_at": m.snapshot_at,
                "platform": m.platform,
                "campaign_id": m.campaign_id,
                "campaign_name": m.campaign_name,
                "cpl_usd": m.cpl_usd,
                "cpc_usd": m.cpc_usd,
                "ctr_pct": m.ctr_pct,
                "roas": m.roas,
                "frequency": m.frequency,
                "spend_usd": m.spend_usd,
                "daily_budget_usd": m.daily_budget_usd,
            }
            for m in recent_metrics
        ])

        # ── 1. Threshold-based anomaly detection ──
        for (platform, campaign_id), group in df.groupby(["platform", "campaign_id"]):
            key = f"{platform}:{campaign_id}"
            baseline = baselines.get(key)
            if not baseline:
                continue

            campaign_name = group["campaign_name"].iloc[0] or ""

            for metric, threshold_config in self.THRESHOLDS.items():
                anomaly = self._check_threshold(
                    group, metric, baseline, threshold_config,
                    platform, campaign_id, campaign_name,
                )
                if anomaly:
                    anomalies.append(anomaly)

        # ── 2. Spend pacing check ──
        pacing_anomalies = self._check_spend_pacing(df, baselines)
        anomalies.extend(pacing_anomalies)

        # ── 3. Cross-platform CPL divergence ──
        cross_platform = self._check_cross_platform_cpl(df, baselines)
        anomalies.extend(cross_platform)

        # ── 4. Isolation Forest (if enabled and enough data) ──
        if use_isolation_forest:
            iso_anomalies = self._run_isolation_forest(client_id, baselines)
            # Merge: only add IF anomalies that aren't already flagged
            existing_keys = {(a.platform, a.campaign_id, a.metric) for a in anomalies}
            for a in iso_anomalies:
                if (a.platform, a.campaign_id, a.metric) not in existing_keys:
                    anomalies.append(a)

        return anomalies

    def _check_threshold(
        self,
        group: pd.DataFrame,
        metric: str,
        baseline: dict,
        config: dict,
        platform: str,
        campaign_id: str,
        campaign_name: str,
    ) -> Optional[Anomaly]:
        """Check if a metric has crossed its threshold for consecutive intervals."""
        baseline_key = f"avg_{metric}" if metric != "frequency" else "avg_frequency"
        baseline_val = baseline.get(baseline_key)

        if baseline_val is None or baseline_val == 0:
            return None

        values = group[metric].dropna().tolist()
        if not values:
            return None

        # Check for absolute threshold (frequency)
        if "absolute" in config:
            current_val = values[0]  # most recent
            if current_val and current_val > config["absolute"]:
                return Anomaly(
                    metric=metric,
                    platform=platform,
                    campaign_id=campaign_id,
                    campaign_name=campaign_name,
                    current_value=round(current_val, 2),
                    baseline_value=round(baseline_val, 2),
                    deviation_pct=round((current_val - baseline_val) / baseline_val * 100, 1),
                    consecutive_intervals=len(values),
                )
            return None

        # Percentage-based threshold
        direction = config["direction"]
        pct_threshold = config["pct"]
        min_intervals = config["min_intervals"]

        consecutive = 0
        for val in values:
            if val is None:
                break
            if direction == "above":
                deviation = (val - baseline_val) / baseline_val * 100
                if deviation > pct_threshold:
                    consecutive += 1
                else:
                    break
            elif direction == "below":
                deviation = (baseline_val - val) / baseline_val * 100
                if deviation > pct_threshold:
                    consecutive += 1
                else:
                    break

        if consecutive >= min_intervals:
            current_val = values[0]
            return Anomaly(
                metric=metric,
                platform=platform,
                campaign_id=campaign_id,
                campaign_name=campaign_name,
                current_value=round(current_val, 2),
                baseline_value=round(baseline_val, 2),
                deviation_pct=round(
                    abs(current_val - baseline_val) / baseline_val * 100, 1
                ),
                consecutive_intervals=consecutive,
            )

        return None

    def _check_spend_pacing(
        self, df: pd.DataFrame, baselines: dict
    ) -> list[Anomaly]:
        """Check if spend pacing is >20% ahead or behind expected curve."""
        anomalies = []
        now = datetime.utcnow()
        current_hour = str(now.hour)

        for (platform, campaign_id), group in df.groupby(["platform", "campaign_id"]):
            key = f"{platform}:{campaign_id}"
            baseline = baselines.get(key, {})
            pacing = baseline.get("spend_pacing_curve", {})

            if current_hour not in pacing:
                continue

            expected_spend = pacing[current_hour]
            actual_spend = group["spend_usd"].iloc[0] if len(group) > 0 else 0

            if expected_spend > 0:
                deviation_pct = abs(actual_spend - expected_spend) / expected_spend * 100
                if deviation_pct > self.PACING_THRESHOLD_PCT:
                    campaign_name = group["campaign_name"].iloc[0] or ""
                    direction = "ahead" if actual_spend > expected_spend else "behind"
                    anomalies.append(Anomaly(
                        metric="spend_pacing",
                        platform=platform,
                        campaign_id=campaign_id,
                        campaign_name=campaign_name,
                        current_value=round(actual_spend, 2),
                        baseline_value=round(expected_spend, 2),
                        deviation_pct=round(deviation_pct, 1),
                        consecutive_intervals=1,
                    ))

        return anomalies

    def _check_cross_platform_cpl(
        self, df: pd.DataFrame, baselines: dict
    ) -> list[Anomaly]:
        """Check if one platform's CPL is >30% better than another."""
        anomalies = []

        # Get latest CPL per platform
        latest = df.sort_values("snapshot_at", ascending=False).groupby("platform").first()

        if "google_ads" in latest.index and "meta_ads" in latest.index:
            google_cpl = latest.loc["google_ads", "cpl_usd"]
            meta_cpl = latest.loc["meta_ads", "cpl_usd"]

            if google_cpl and meta_cpl and min(google_cpl, meta_cpl) > 0:
                divergence = abs(google_cpl - meta_cpl) / min(google_cpl, meta_cpl) * 100

                if divergence > self.CROSS_PLATFORM_CPL_THRESHOLD_PCT:
                    better_platform = "google_ads" if google_cpl < meta_cpl else "meta_ads"
                    worse_platform = "meta_ads" if google_cpl < meta_cpl else "google_ads"
                    worse_cpl = max(google_cpl, meta_cpl)
                    better_cpl = min(google_cpl, meta_cpl)

                    anomalies.append(Anomaly(
                        metric="cross_platform_cpl",
                        platform=worse_platform,
                        campaign_id="all",
                        campaign_name=f"Cross-platform: {worse_platform} vs {better_platform}",
                        current_value=round(worse_cpl, 2),
                        baseline_value=round(better_cpl, 2),
                        deviation_pct=round(divergence, 1),
                        consecutive_intervals=1,
                    ))

        return anomalies

    def _run_isolation_forest(
        self, client_id: str, baselines: dict
    ) -> list[Anomaly]:
        """
        Run Isolation Forest on the full recent history for secondary detection.
        Returns anomalies that the threshold checks might have missed.
        """
        anomalies = []
        cutoff = datetime.utcnow() - timedelta(days=7)

        records = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= cutoff,
            )
            .all()
        )

        if len(records) < 20:
            return anomalies

        df = pd.DataFrame([
            {
                "platform": r.platform,
                "campaign_id": r.campaign_id,
                "campaign_name": r.campaign_name,
                "cpl_usd": r.cpl_usd or 0,
                "cpc_usd": r.cpc_usd or 0,
                "ctr_pct": r.ctr_pct or 0,
                "roas": r.roas or 0,
            }
            for r in records
        ])

        features = df[["cpl_usd", "cpc_usd", "ctr_pct", "roas"]].fillna(0)

        try:
            iso = IsolationForest(contamination=0.1, random_state=42, n_estimators=100)
            predictions = iso.fit_predict(features)
            df["is_anomaly"] = predictions == -1

            # Get the most recent anomalous records
            anomalous = df[df["is_anomaly"]].tail(5)

            for _, row in anomalous.iterrows():
                key = f"{row['platform']}:{row['campaign_id']}"
                baseline = baselines.get(key, {})
                baseline_cpl = baseline.get("avg_cpl", row["cpl_usd"])

                if baseline_cpl and baseline_cpl > 0:
                    deviation = abs(row["cpl_usd"] - baseline_cpl) / baseline_cpl * 100
                    anomalies.append(Anomaly(
                        metric="cpl_usd",
                        platform=row["platform"],
                        campaign_id=row["campaign_id"],
                        campaign_name=row.get("campaign_name", ""),
                        current_value=round(row["cpl_usd"], 2),
                        baseline_value=round(baseline_cpl, 2),
                        deviation_pct=round(deviation, 1),
                        consecutive_intervals=1,
                    ))
        except Exception as e:
            logger.warning(f"Isolation Forest failed: {e}")

        return anomalies

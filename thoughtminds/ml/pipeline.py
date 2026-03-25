"""
ThoughtMinds — ML Pipeline Orchestrator
End-to-end: fetch metrics → anomaly detection → prediction → pacing → budget scoring → output JSON.
"""

import logging
from datetime import datetime
from typing import Optional

from database.connection import SessionLocal
from database.models import Client
from ml.baseline import BaselineEngine
from ml.anomaly_detection import AnomalyDetector
from ml.performance_prediction import PerformancePredictor
from ml.budget_scorer import BudgetScenarioScorer
from ml.output_schema import ModelOutput, BusinessRulesContext

logger = logging.getLogger("thoughtminds.ml.pipeline")


class MLPipeline:
    """
    Orchestrates the full ML scoring pipeline for a single client per interval.
    Produces a ModelOutput payload for the Claude agent.
    """

    def __init__(self, db: Optional[object] = None):
        self.db = db or SessionLocal()
        self.baseline_engine = BaselineEngine(self.db)
        self.anomaly_detector = AnomalyDetector(self.db)
        self.predictor = PerformancePredictor(self.db)
        self.budget_scorer = BudgetScenarioScorer()

    def run(self, client_id: str) -> ModelOutput:
        """
        Execute the full ML pipeline for a client.

        Steps:
        1. Load active baseline
        2. Check data sufficiency (cold start handling)
        3. Run anomaly detection
        4. Run CPL/ROAS prediction
        5. Score budget scenarios
        6. Produce and validate ModelOutput
        """
        logger.info(f"[{client_id}] Starting ML pipeline run")

        # ── 1. Load client config and baseline ──
        client = self.db.query(Client).filter(Client.id == client_id).first()
        if not client:
            logger.error(f"[{client_id}] Client not found")
            return self._empty_output(client_id)

        baselines = self.baseline_engine.get_active_baseline(client_id)
        if not baselines:
            logger.warning(f"[{client_id}] No active baseline — computing now")
            baseline_data = self.baseline_engine.compute_baseline(client_id)
            if baseline_data["status"] == "computed":
                self.baseline_engine.save_baseline(client_id, baseline_data)
                baselines = self.baseline_engine.get_active_baseline(client_id)
            else:
                logger.warning(f"[{client_id}] Cannot compute baseline — insufficient data")
                return self._empty_output(client_id)

        # ── 2. Cold start check ──
        has_enough_data, days_of_data = self.baseline_engine.has_sufficient_data(client_id)
        use_full_model = has_enough_data

        logger.info(
            f"[{client_id}] Data: {days_of_data} days. "
            f"Mode: {'full model' if use_full_model else 'z-score fallback (cold start)'}"
        )

        # ── 3. Anomaly detection ──
        anomalies = self.anomaly_detector.detect(
            client_id=client_id,
            baselines=baselines,
            use_isolation_forest=use_full_model,
        )

        logger.info(f"[{client_id}] Detected {len(anomalies)} anomalies")

        # ── 4. Determine alert severity ──
        alert_required = len(anomalies) > 0
        alert_severity = self._compute_severity(anomalies)

        # ── 5. Budget scenario scoring ──
        recommended_action = None
        if alert_required:
            business_rules = {
                "budget_caps": client.budget_caps or {},
                "frozen_campaigns": client.frozen_campaigns or [],
                "max_single_action_usd": client.max_single_action_usd,
                "auto_execute_threshold_usd": client.auto_execute_threshold_usd,
            }

            recommended_action = self.budget_scorer.score(
                anomalies=anomalies,
                baselines=baselines,
                business_rules=business_rules,
            )

        # ── 6. Build output ──
        output = ModelOutput(
            client_id=client_id,
            evaluated_at=datetime.utcnow().isoformat(),
            alert_required=alert_required,
            alert_severity=alert_severity,
            anomalies=anomalies,
            recommended_action=recommended_action,
            business_rules_context=BusinessRulesContext(
                budget_caps=client.budget_caps or {},
                frozen_campaigns=client.frozen_campaigns or [],
                max_single_action_usd=client.max_single_action_usd,
                auto_execute_threshold_usd=client.auto_execute_threshold_usd,
            ),
        )

        logger.info(
            f"[{client_id}] Pipeline complete. "
            f"Alert: {alert_required}, Severity: {alert_severity}, "
            f"Action: {recommended_action.type if recommended_action else 'none'}"
        )

        return output

    def _compute_severity(self, anomalies: list) -> Optional[str]:
        """Determine overall alert severity from individual anomalies."""
        if not anomalies:
            return None

        max_deviation = max(a.deviation_pct for a in anomalies)
        max_intervals = max(a.consecutive_intervals for a in anomalies)

        if max_deviation > 40 or max_intervals >= 5:
            return "high"
        elif max_deviation > 25 or max_intervals >= 3:
            return "medium"
        else:
            return "low"

    def _empty_output(self, client_id: str) -> ModelOutput:
        """Return a no-alert output for cases where pipeline can't run."""
        return ModelOutput(
            client_id=client_id,
            alert_required=False,
        )

    def train_models(self, client_id: str):
        """Train all ML models for a client (called during setup/retraining)."""
        logger.info(f"[{client_id}] Training models...")

        # Train performance predictor
        self.predictor.train(client_id)

        # Train time series (Prophet) — optional, may fail with insufficient data
        try:
            from ml.time_series import SpendPacingAnalyzer
            pacing = SpendPacingAnalyzer(self.db)
            pacing.train(client_id)
        except Exception as e:
            logger.warning(f"[{client_id}] Prophet training skipped: {e}")

        logger.info(f"[{client_id}] Model training complete")

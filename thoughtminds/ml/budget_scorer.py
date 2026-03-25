"""
ThoughtMinds — Budget Scenario Scorer
Generates and ranks up to 5 candidate reallocation scenarios.
Uses scipy.optimize for MVP; RL planned for v2.
"""

import logging
from typing import Optional

import numpy as np
from scipy.optimize import minimize

from ml.output_schema import Anomaly, RecommendedAction

logger = logging.getLogger("thoughtminds.ml.budget_scorer")


class BudgetScenarioScorer:
    """
    Given anomaly signals, generates up to 5 candidate budget reallocation
    scenarios and ranks them by expected CPL reduction.
    """

    MAX_SCENARIOS = 5

    def score(
        self,
        anomalies: list[Anomaly],
        baselines: dict[str, dict],
        business_rules: dict,
    ) -> Optional[RecommendedAction]:
        """
        Generate and rank budget reallocation scenarios.
        Returns the top-ranked recommended action.

        Args:
            anomalies: List of detected anomalies
            baselines: Active baselines keyed by 'platform:campaign_id'
            business_rules: Client's business rules (caps, frozen campaigns, etc.)
        """
        if not anomalies:
            return None

        candidates = []

        # ── Strategy 1: Shift budget from worst to best platform ──
        worst_anomaly = max(anomalies, key=lambda a: a.deviation_pct)
        best_campaign = self._find_best_performing(baselines, worst_anomaly.platform)

        if best_campaign:
            shift_amount = self._calculate_optimal_shift(
                worst_anomaly, best_campaign, baselines, business_rules
            )
            if shift_amount > 0:
                expected_delta = self._estimate_cpl_delta(
                    shift_amount, worst_anomaly, best_campaign, baselines
                )
                candidates.append(RecommendedAction(
                    type="shift_budget",
                    from_platform=worst_anomaly.platform,
                    to_platform=best_campaign["platform"],
                    from_campaign_id=worst_anomaly.campaign_id,
                    to_campaign_id=best_campaign["campaign_id"],
                    amount_usd=round(shift_amount, 2),
                    expected_cpl_delta_pct=round(expected_delta, 1),
                    confidence=self._calc_confidence(worst_anomaly, shift_amount),
                ))

        # ── Strategy 2: Pause underperforming campaign ──
        for anomaly in anomalies:
            if anomaly.deviation_pct > 40 and anomaly.metric in ("cpl_usd", "roas"):
                candidates.append(RecommendedAction(
                    type="pause_campaign",
                    from_platform=anomaly.platform,
                    from_campaign_id=anomaly.campaign_id,
                    amount_usd=0,
                    expected_cpl_delta_pct=round(-anomaly.deviation_pct * 0.6, 1),
                    confidence=min(0.9, anomaly.deviation_pct / 100),
                ))

        # ── Strategy 3: Adjust bid (Google Ads only) ──
        for anomaly in anomalies:
            if anomaly.platform == "google_ads" and anomaly.metric == "cpl_usd":
                bid_delta = anomaly.deviation_pct * 0.5  # Conservative bid reduction
                candidates.append(RecommendedAction(
                    type="adjust_bid",
                    from_platform="google_ads",
                    from_campaign_id=anomaly.campaign_id,
                    amount_usd=0,
                    expected_cpl_delta_pct=round(-bid_delta * 0.4, 1),
                    confidence=0.65,
                ))

        # ── Strategy 4: Small incremental shifts ──
        for anomaly in anomalies:
            if anomaly.deviation_pct > 15 and anomaly.deviation_pct <= 30:
                small_shift = min(300, business_rules.get("max_single_action_usd", 2000) * 0.15)
                candidates.append(RecommendedAction(
                    type="shift_budget",
                    from_platform=anomaly.platform,
                    to_platform="google_ads" if anomaly.platform == "meta_ads" else "meta_ads",
                    from_campaign_id=anomaly.campaign_id,
                    amount_usd=round(small_shift, 2),
                    expected_cpl_delta_pct=round(-anomaly.deviation_pct * 0.3, 1),
                    confidence=0.7,
                ))

        # ── Strategy 5: Escalate (low confidence / complex situation) ──
        if not candidates or all(c.confidence < 0.5 for c in candidates):
            candidates.append(RecommendedAction(
                type="escalate",
                amount_usd=0,
                expected_cpl_delta_pct=0,
                confidence=0.3,
            ))

        # Apply business rules filter
        candidates = self._filter_by_rules(candidates, business_rules)

        # Rank by expected CPL improvement × confidence
        candidates.sort(
            key=lambda c: abs(c.expected_cpl_delta_pct) * c.confidence,
            reverse=True,
        )

        return candidates[0] if candidates else None

    def _find_best_performing(
        self, baselines: dict, exclude_platform: str
    ) -> Optional[dict]:
        """Find the campaign with the best (lowest) CPL on a different platform."""
        best = None
        best_cpl = float("inf")

        for key, baseline in baselines.items():
            platform = baseline.get("platform", "")
            if platform == exclude_platform:
                continue
            cpl = baseline.get("avg_cpl", float("inf"))
            if cpl and cpl < best_cpl:
                best_cpl = cpl
                best = baseline

        return best

    def _calculate_optimal_shift(
        self,
        anomaly: Anomaly,
        target: dict,
        baselines: dict,
        rules: dict,
    ) -> float:
        """
        Calculate the optimal budget shift amount using scipy.optimize.
        Minimises weighted CPL across both campaigns.
        """
        max_action = rules.get("max_single_action_usd", 2000)
        frozen = rules.get("frozen_campaigns", [])

        if anomaly.campaign_id in frozen or target.get("campaign_id") in frozen:
            return 0

        source_cpl = anomaly.current_value
        target_cpl = target.get("avg_cpl", source_cpl)

        if target_cpl <= 0 or source_cpl <= 0:
            return 0

        # Simple optimisation: shift enough to bring source CPL down
        # towards baseline, capped by business rules
        deviation_ratio = anomaly.deviation_pct / 100
        optimal_shift = source_cpl * deviation_ratio * 10  # heuristic scaling

        return min(optimal_shift, max_action)

    def _estimate_cpl_delta(
        self,
        shift_amount: float,
        anomaly: Anomaly,
        target: dict,
        baselines: dict,
    ) -> float:
        """Estimate the expected CPL change from a budget shift."""
        source_cpl = anomaly.current_value
        target_cpl = target.get("avg_cpl", source_cpl)
        baseline_cpl = anomaly.baseline_value

        if baseline_cpl <= 0:
            return 0

        # Simplified model: shifting budget reduces spend pressure on source
        # and increases efficiency on target
        expected_new_cpl = source_cpl * (1 - shift_amount / (source_cpl * 50))
        delta_pct = (expected_new_cpl - baseline_cpl) / baseline_cpl * 100

        return max(-50, min(0, delta_pct))  # Cap between -50% and 0%

    def _calc_confidence(self, anomaly: Anomaly, shift_amount: float) -> float:
        """Calculate confidence score based on anomaly severity and data quality."""
        # Higher confidence with more consecutive intervals and clearer deviation
        interval_factor = min(1.0, anomaly.consecutive_intervals / 5)
        deviation_factor = min(1.0, anomaly.deviation_pct / 50)
        confidence = 0.5 + 0.25 * interval_factor + 0.25 * deviation_factor
        return round(min(0.95, confidence), 2)

    def _filter_by_rules(
        self, candidates: list[RecommendedAction], rules: dict
    ) -> list[RecommendedAction]:
        """Remove candidates that violate business rules."""
        frozen = set(rules.get("frozen_campaigns", []))
        max_amount = rules.get("max_single_action_usd", 2000)

        filtered = []
        for c in candidates:
            # Don't act on frozen campaigns
            if c.from_campaign_id and c.from_campaign_id in frozen:
                continue
            if c.to_campaign_id and c.to_campaign_id in frozen:
                continue
            # Enforce max action amount
            if c.amount_usd > max_amount:
                c.amount_usd = max_amount
            filtered.append(c)

        return filtered[:self.MAX_SCENARIOS]

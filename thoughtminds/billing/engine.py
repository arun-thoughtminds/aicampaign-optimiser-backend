"""
ThoughtMinds — Billing Engine
Handles baseline reporting, performance fee calculation, and invoice generation.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from database.connection import SessionLocal
from database.models import Client, CampaignMetric, BaselineReport, ActionLog

logger = logging.getLogger("thoughtminds.billing")


class BillingEngine:
    """
    Billing engine implementing PRD §9 pricing model:
    - Base fee: $500–$1,000/month
    - Performance fee: 25% of monthly CPL saving vs signed baseline
    - Cap: Performance fee capped at 5× base fee/month
    """

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def calculate_monthly_invoice(
        self,
        client_id: str,
        month: int,
        year: int,
    ) -> dict:
        """
        Calculate the monthly invoice for a client.

        Formula:
            performance_fee = (baseline_cpl - actual_cpl) × lead_volume × 0.25
            total_invoice = base_fee + min(performance_fee, base_fee × 5)
        """
        client = self.db.query(Client).filter(Client.id == client_id).first()
        if not client:
            raise ValueError(f"Client {client_id} not found")

        # Get date range for the month
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1)
        else:
            end_date = datetime(year, month + 1, 1)

        # Get active baselines
        baselines = (
            self.db.query(BaselineReport)
            .filter(
                BaselineReport.client_id == client_id,
                BaselineReport.is_active == True,
            )
            .all()
        )

        if not baselines:
            return {
                "client_id": client_id,
                "month": f"{year}-{month:02d}",
                "status": "no_baseline",
                "total_invoice_usd": client.base_fee_usd,
                "base_fee_usd": client.base_fee_usd,
                "performance_fee_usd": 0,
                "note": "No signed baseline — billing base fee only",
            }

        # Calculate actual metrics for the month
        metrics = (
            self.db.query(CampaignMetric)
            .filter(
                CampaignMetric.client_id == client_id,
                CampaignMetric.snapshot_at >= start_date,
                CampaignMetric.snapshot_at < end_date,
            )
            .all()
        )

        total_spend = sum(m.spend_usd or 0 for m in metrics)
        total_conversions = sum(m.conversions or 0 for m in metrics)
        actual_cpl = total_spend / total_conversions if total_conversions > 0 else 0

        # Weighted baseline CPL
        baseline_cpls = [b.avg_cpl for b in baselines if b.avg_cpl]
        baseline_cpl = sum(baseline_cpls) / len(baseline_cpls) if baseline_cpls else 0

        # Apply adjustments
        adjusted_baseline = self._apply_adjustments(
            baseline_cpl, client_id, month, year
        )

        # Calculate fees
        base_fee = client.base_fee_usd or 750
        performance_pct = client.performance_fee_pct or 0.25
        fee_cap_mult = client.fee_cap_multiplier or 5.0

        if actual_cpl < adjusted_baseline and adjusted_baseline > 0:
            cpl_saving = adjusted_baseline - actual_cpl
            raw_performance_fee = cpl_saving * total_conversions * performance_pct
            capped_performance_fee = min(raw_performance_fee, base_fee * fee_cap_mult)
        else:
            cpl_saving = 0
            raw_performance_fee = 0
            capped_performance_fee = 0

        total_invoice = base_fee + capped_performance_fee
        total_saving = cpl_saving * total_conversions
        client_net_saving = total_saving - total_invoice

        return {
            "client_id": client_id,
            "client_name": client.name,
            "month": f"{year}-{month:02d}",
            "status": "calculated",
            "baseline_cpl_usd": round(baseline_cpl, 2),
            "adjusted_baseline_cpl_usd": round(adjusted_baseline, 2),
            "actual_cpl_usd": round(actual_cpl, 2),
            "cpl_saving_usd": round(cpl_saving, 2),
            "total_conversions": total_conversions,
            "total_spend_usd": round(total_spend, 2),
            "total_saving_usd": round(total_saving, 2),
            "base_fee_usd": round(base_fee, 2),
            "raw_performance_fee_usd": round(raw_performance_fee, 2),
            "capped_performance_fee_usd": round(capped_performance_fee, 2),
            "total_invoice_usd": round(total_invoice, 2),
            "client_net_saving_usd": round(client_net_saving, 2),
            "fee_cap_applied": raw_performance_fee > capped_performance_fee,
        }

    def _apply_adjustments(
        self,
        baseline_cpl: float,
        client_id: str,
        month: int,
        year: int,
    ) -> float:
        """
        Apply adjustments to baseline per PRD §9.3:
        - External factors: market CPL rise >15%
        - Seasonality: client's own seasonal index
        """
        adjusted = baseline_cpl

        # ── External factors adjustment ──
        # In production, this would check Google Ads industry benchmarks
        # For now, use a placeholder that can be overridden
        market_cpl_change_pct = self._get_market_cpl_change(client_id, month, year)
        if market_cpl_change_pct > 15:
            adjusted *= (1 + market_cpl_change_pct / 100)
            logger.info(
                f"[{client_id}] External factors adjustment: "
                f"market CPL up {market_cpl_change_pct}%, "
                f"baseline adjusted from ${baseline_cpl:.2f} to ${adjusted:.2f}"
            )

        # ── Seasonality adjustment ──
        seasonal_index = self._get_seasonal_index(client_id, month)
        if seasonal_index != 1.0:
            adjusted *= seasonal_index
            logger.info(
                f"[{client_id}] Seasonality adjustment: "
                f"index={seasonal_index}, baseline=${adjusted:.2f}"
            )

        return adjusted

    def _get_market_cpl_change(self, client_id: str, month: int, year: int) -> float:
        """
        Get market-wide CPL change for the client's industry.
        TODO: Integrate with Google Ads Benchmarks API.
        """
        # Placeholder — returns 0 (no market shift)
        return 0.0

    def _get_seasonal_index(self, client_id: str, month: int) -> float:
        """
        Get the client's seasonal index for this month.
        Uses historical data to compute monthly multiplier.
        """
        # Check if client has stored seasonal data in baseline
        baselines = (
            self.db.query(BaselineReport)
            .filter(
                BaselineReport.client_id == client_id,
                BaselineReport.seasonal_index.isnot(None),
            )
            .first()
        )

        if baselines and baselines.seasonal_index:
            return baselines.seasonal_index.get(str(month), 1.0)

        return 1.0


class BaselineReportGenerator:
    """Generates the 30-day baseline report for client sign-off."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def generate(self, client_id: str) -> dict:
        """
        Generate a baseline report summarising 30-day average performance.
        This report must be signed by the client before go-live.
        """
        from ml.baseline import BaselineEngine

        engine = BaselineEngine(self.db)
        baseline_data = engine.compute_baseline(client_id)

        if baseline_data["status"] != "computed":
            return {"status": "insufficient_data", "report": None}

        # Build human-readable report
        report = {
            "title": "ThoughtMinds — 30-Day Baseline Performance Report",
            "client_id": client_id,
            "period": {
                "start": baseline_data["period_start"],
                "end": baseline_data["period_end"],
            },
            "generated_at": datetime.utcnow().isoformat(),
            "status": "awaiting_sign_off",
            "campaigns": [],
        }

        for key, campaign in baseline_data.get("campaigns", {}).items():
            report["campaigns"].append({
                "platform": campaign["platform"],
                "campaign_name": campaign.get("campaign_name", campaign["campaign_id"]),
                "geo": campaign.get("geo", "All"),
                "avg_cpl_usd": round(campaign.get("avg_cpl_usd", 0), 2),
                "avg_cpc_usd": round(campaign.get("avg_cpc_usd", 0), 2),
                "avg_ctr_pct": round(campaign.get("avg_ctr_pct", 0), 2),
                "avg_roas": round(campaign.get("avg_roas", 0), 2),
                "data_points": campaign.get("data_points", 0),
            })

        report["summary"] = {
            "total_campaigns": len(report["campaigns"]),
            "weighted_avg_cpl": self._weighted_avg(report["campaigns"], "avg_cpl_usd"),
            "weighted_avg_roas": self._weighted_avg(report["campaigns"], "avg_roas"),
        }

        return {"status": "generated", "report": report}

    def _weighted_avg(self, campaigns: list[dict], field: str) -> float:
        values = [c[field] for c in campaigns if c[field] > 0]
        return round(sum(values) / len(values), 2) if values else 0

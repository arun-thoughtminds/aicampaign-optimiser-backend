"""
ThoughtMinds — Action Executor
Routes actions to the correct platform executor and handles logging.
"""

import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from database.connection import SessionLocal
from database.models import ActionLog, AlertHistory
from actions.google_ads_actions import GoogleAdsActionExecutor
from actions.meta_ads_actions import MetaAdsActionExecutor

logger = logging.getLogger("thoughtminds.actions.executor")


class ActionExecutor:
    """
    Routes approved actions to the correct platform executor.
    Logs all actions (pre-action state, execution result, post-action state).
    """

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()
        self.google_executor = GoogleAdsActionExecutor()
        self.meta_executor = MetaAdsActionExecutor()

    def execute_from_alert(self, alert: AlertHistory, approved_by: str = "auto"):
        """
        Execute the recommended action from an alert.
        Called after approval or for auto-execute actions.
        """
        action_data = alert.recommended_action or {}
        anomaly_data = alert.anomaly_data or {}

        action_type = action_data.get("type", "escalate")
        platform = action_data.get("from_platform") or anomaly_data.get("platform", "unknown")
        campaign_id = action_data.get("from_campaign_id") or anomaly_data.get("campaign_id", "unknown")
        amount = action_data.get("amount_usd", 0)

        # Execute the action
        result = self.execute(
            action_type=action_type,
            platform=platform,
            campaign_id=campaign_id,
            amount_usd=amount,
            action_data=action_data,
        )

        # Log to actions_log
        action_log = ActionLog(
            client_id=alert.client_id,
            action_type=action_type,
            platform=platform,
            campaign_id=campaign_id,
            amount_usd=amount,
            triggered_at=alert.created_at,
            approved_at=datetime.utcnow() if approved_by != "auto" else None,
            approved_by=approved_by,
            pre_action_cpl=anomaly_data.get("current_value"),
            model_confidence_at_trigger=action_data.get("confidence", 0),
            claude_recommendation_text=alert.claude_message,
            outcome="pending",
        )
        self.db.add(action_log)
        self.db.commit()

        logger.info(
            f"[{alert.client_id}] Action executed: {action_type} on {platform}/{campaign_id} "
            f"(${amount:.0f}) by {approved_by}. Result: {result.get('status')}"
        )

        return result

    def execute(
        self,
        action_type: str,
        platform: str,
        campaign_id: str,
        amount_usd: float = 0,
        action_data: dict = None,
    ) -> dict:
        """
        Execute a campaign action on the appropriate platform.

        Args:
            action_type: shift_budget | pause_campaign | adjust_bid | escalate
            platform: google_ads | meta_ads
            campaign_id: Platform-native campaign/ad group ID
            amount_usd: Dollar amount for budget actions
            action_data: Full action data dict from ML model
        """
        action_data = action_data or {}

        try:
            if action_type == "shift_budget":
                return self._execute_budget_shift(platform, campaign_id, amount_usd, action_data)
            elif action_type == "pause_campaign":
                return self._execute_pause(platform, campaign_id)
            elif action_type == "adjust_bid":
                return self._execute_bid_adjustment(platform, campaign_id, action_data)
            elif action_type == "escalate":
                return {"status": "escalated", "message": "Action requires human review"}
            else:
                logger.warning(f"Unknown action type: {action_type}")
                return {"status": "error", "error": f"Unknown action type: {action_type}"}

        except Exception as e:
            logger.error(f"Action execution failed: {e}")
            return {"status": "error", "error": str(e)}

    def _execute_budget_shift(
        self, platform: str, campaign_id: str, amount_usd: float, action_data: dict
    ) -> dict:
        """Execute a budget shift on the specified platform."""
        if platform == "google_ads":
            return self.google_executor.shift_budget(
                customer_id=action_data.get("customer_id", ""),
                campaign_id=campaign_id,
                new_daily_budget_usd=amount_usd,
            )
        elif platform == "meta_ads":
            return self.meta_executor.shift_budget(
                campaign_id=campaign_id,
                new_daily_budget_usd=amount_usd,
            )
        else:
            return {"status": "error", "error": f"Unsupported platform for budget shift: {platform}"}

    def _execute_pause(self, platform: str, campaign_id: str) -> dict:
        """Pause a campaign/ad group/ad set."""
        if platform == "google_ads":
            return self.google_executor.pause_ad_group(
                customer_id="",
                ad_group_id=campaign_id,
            )
        elif platform == "meta_ads":
            return self.meta_executor.pause_adset(adset_id=campaign_id)
        else:
            return {"status": "error", "error": f"Unsupported platform for pause: {platform}"}

    def _execute_bid_adjustment(
        self, platform: str, campaign_id: str, action_data: dict
    ) -> dict:
        """Adjust target CPA bid."""
        if platform == "google_ads":
            # Calculate new CPA from expected delta
            current_cpl = action_data.get("current_cpl", 100)
            delta_pct = action_data.get("expected_cpl_delta_pct", -10)
            new_cpa = current_cpl * (1 + delta_pct / 100)

            return self.google_executor.adjust_target_cpa(
                customer_id="",
                campaign_id=campaign_id,
                new_target_cpa_usd=new_cpa,
            )
        else:
            return {"status": "error", "error": "Bid adjustment only supported for Google Ads"}

    def update_outcomes(self, hours_after: int = 24):
        """
        Check outcomes of actions taken `hours_after` hours ago.
        Updates post_action_cpl and outcome in actions_log.
        """
        from database.models import CampaignMetric

        cutoff = datetime.utcnow() - datetime.timedelta(hours=hours_after)
        pending_actions = (
            self.db.query(ActionLog)
            .filter(
                ActionLog.outcome == "pending",
                ActionLog.created_at <= cutoff,
            )
            .all()
        )

        for action in pending_actions:
            # Get latest CPL for this campaign
            latest_metric = (
                self.db.query(CampaignMetric)
                .filter(
                    CampaignMetric.client_id == action.client_id,
                    CampaignMetric.campaign_id == action.campaign_id,
                )
                .order_by(CampaignMetric.snapshot_at.desc())
                .first()
            )

            if latest_metric and latest_metric.cpl_usd:
                action.post_action_cpl = latest_metric.cpl_usd

                if action.pre_action_cpl and action.pre_action_cpl > 0:
                    change = (latest_metric.cpl_usd - action.pre_action_cpl) / action.pre_action_cpl
                    if change < -0.05:
                        action.outcome = "improved"
                    elif change > 0.05:
                        action.outcome = "worsened"
                    else:
                        action.outcome = "no_change"

        self.db.commit()
        logger.info(f"Updated outcomes for {len(pending_actions)} actions")

"""
ThoughtMinds — Decision Engine
Implements Claude decision logic from PRD §6.4.
Determines: auto-execute, request approval, or escalate.
"""

import logging

from ml.output_schema import ModelOutput

logger = logging.getLogger("thoughtminds.claude_agent.decision")


class DecisionEngine:
    """
    Implements the full decision matrix from PRD §6.4 and §6.6.

    Decision flow:
    1. alert_required == false → no action
    2. Business rule violation → escalate only
    3. Confidence < 0.6 → escalate only
    4. Pause campaign → always require approval
    5. Amount ≤ $500 → auto-execute
    6. Amount $501–$2000 → require approval
    7. Amount > $2000 → require approval + escalate to manager/CIO
    """

    def decide(self, model_output: ModelOutput) -> dict:
        """
        Apply decision logic to determine the action type.

        Returns:
            dict with:
            - action: 'auto_execute' | 'request_approval' | 'escalate' | 'approval_and_escalate' | 'no_action'
            - reason: human-readable explanation
            - requires_escalation: bool
        """
        if not model_output.alert_required:
            return {
                "action": "no_action",
                "reason": "No anomaly detected",
                "requires_escalation": False,
            }

        action = model_output.recommended_action
        rules = model_output.business_rules_context

        if not action:
            return {
                "action": "escalate",
                "reason": "Alert detected but no recommended action generated",
                "requires_escalation": True,
            }

        # ── Check business rule violations ──
        violation = self._check_business_rules(action, rules)
        if violation:
            return {
                "action": "escalate",
                "reason": f"Business rule violation: {violation}",
                "requires_escalation": True,
            }

        # ── Low confidence → escalate only ──
        if action.confidence < 0.6:
            return {
                "action": "escalate",
                "reason": f"Low model confidence ({action.confidence:.0%}) — deferring to human",
                "requires_escalation": True,
            }

        # ── Pause campaign → always require approval ──
        if action.type == "pause_campaign":
            return {
                "action": "request_approval",
                "reason": "Campaign pauses always require human approval",
                "requires_escalation": False,
            }

        # ── Amount-based decision ──
        auto_threshold = rules.auto_execute_threshold_usd
        max_action = rules.max_single_action_usd

        if action.amount_usd <= auto_threshold:
            return {
                "action": "auto_execute",
                "reason": f"Amount ${action.amount_usd:,.0f} within auto-execute threshold (${auto_threshold:,.0f})",
                "requires_escalation": False,
            }

        if action.amount_usd <= max_action:
            return {
                "action": "request_approval",
                "reason": f"Amount ${action.amount_usd:,.0f} exceeds auto-execute threshold — approval required",
                "requires_escalation": False,
            }

        # > max_single_action_usd → approval + escalation
        return {
            "action": "approval_and_escalate",
            "reason": f"Amount ${action.amount_usd:,.0f} exceeds max action threshold (${max_action:,.0f}) — approval + escalation required",
            "requires_escalation": True,
        }

    def _check_business_rules(self, action, rules) -> str | None:
        """
        Check if the recommended action violates any business rules.
        Returns the violation description, or None if valid.
        """
        frozen = set(rules.frozen_campaigns)

        # Check if acting on a frozen campaign
        if action.from_campaign_id and action.from_campaign_id in frozen:
            return f"Campaign {action.from_campaign_id} is frozen — cannot modify"

        if action.to_campaign_id and action.to_campaign_id in frozen:
            return f"Target campaign {action.to_campaign_id} is frozen — cannot modify"

        # Check amount vs cap
        if action.amount_usd > rules.max_single_action_usd:
            return (
                f"Action amount ${action.amount_usd:,.0f} exceeds "
                f"max single action ${rules.max_single_action_usd:,.0f}"
            )

        # Check budget caps
        for campaign_id, cap in rules.budget_caps.items():
            if action.to_campaign_id == campaign_id:
                if action.amount_usd > cap:
                    return f"Shift to {campaign_id} would exceed budget cap of ${cap:,.0f}"

        return None

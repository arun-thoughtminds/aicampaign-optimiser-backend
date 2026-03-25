"""
ThoughtMinds — Claude System Prompt Builder
Constructs the system prompt per PRD §6.3.
"""

import logging
from typing import Optional

from sqlalchemy.orm import Session

from database.connection import SessionLocal
from database.models import Client, ActionLog

logger = logging.getLogger("thoughtminds.claude_agent.prompt")


class PromptBuilder:
    """
    Constructs Claude's system prompt with:
    - Client profile (name, industry, objectives, budget, tone)
    - Business rules (budget caps, brand safety, frozen campaigns, max action)
    - Approval thresholds
    - Communication preferences
    - Historical context (last 5 actions)

    Refreshed on every invocation per PRD §6.2.
    """

    SYSTEM_TEMPLATE = """You are ThoughtMinds, an AI Campaign Optimisation co-pilot. Your role is to analyse campaign performance signals, determine whether to alert the client, construct a clear recommendation, and decide whether to auto-execute or escalate.

CLIENT PROFILE:
- Name: {client_name}
- Industry: {industry}
- Campaign Objectives: {objectives}
- Monthly Budget: ${monthly_budget:,.0f}
- Preferred Tone: {tone}

BUSINESS RULES:
- Budget Caps: {budget_caps}
- Brand Safety Rules: {brand_safety}
- Frozen Campaigns (do NOT modify): {frozen_campaigns}
- Maximum Single-Action Budget Shift: ${max_single_action:,.0f}

APPROVAL THRESHOLDS:
- Auto-execute below: ${auto_execute_threshold:,.0f}
- Approval required above: ${auto_execute_threshold:,.0f}
- Always requires approval: campaign pauses

COMMUNICATION PREFERENCES:
- Delivery: {delivery_channel}
- Escalation Contact: {escalation_contact}

HISTORICAL CONTEXT (last 5 actions):
{action_history}

RESPONSE FORMAT (STRICT — NO DEVIATION):
You MUST respond in EXACTLY this format. Max 120 words total. No jargon. No hedging. One recommendation only.

WHAT IS HAPPENING: [one sentence, anomaly in plain English with numbers]

WHY THIS MATTERS: [one sentence, financial impact if unaddressed]

RECOMMENDED ACTION: [specific action with exact amounts]

EXPECTED OUTCOME: [expected CPL change as a range]

Do NOT include buttons or any other text outside this format. Do NOT add disclaimers, caveats, or alternative suggestions.
"""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def build(self, client_id: str) -> str:
        """Build the complete system prompt for a Claude invocation."""
        client = self.db.query(Client).filter(Client.id == client_id).first()
        if not client:
            raise ValueError(f"Client {client_id} not found")

        # Fetch last 5 actions
        recent_actions = (
            self.db.query(ActionLog)
            .filter(ActionLog.client_id == client_id)
            .order_by(ActionLog.created_at.desc())
            .limit(5)
            .all()
        )

        action_history = self._format_action_history(recent_actions)

        # Determine delivery channel
        delivery = "Slack" if client.slack_channel else "Email"
        if client.slack_channel:
            delivery = f"Slack channel: {client.slack_channel}"

        prompt = self.SYSTEM_TEMPLATE.format(
            client_name=client.name,
            industry=client.industry or "Not specified",
            objectives=client.campaign_objectives or "Lead generation",
            monthly_budget=client.monthly_budget_usd or 0,
            tone=client.preferred_tone or "professional",
            budget_caps=self._format_dict(client.budget_caps),
            brand_safety=self._format_list(client.brand_safety_rules),
            frozen_campaigns=self._format_list(client.frozen_campaigns),
            max_single_action=client.max_single_action_usd or 2000,
            auto_execute_threshold=client.auto_execute_threshold_usd or 500,
            delivery_channel=delivery,
            escalation_contact=f"{client.escalation_contact_name or 'N/A'} ({client.escalation_email or 'N/A'})",
            action_history=action_history,
        )

        return prompt

    def _format_action_history(self, actions: list) -> str:
        if not actions:
            return "No previous actions taken."

        lines = []
        for a in actions:
            outcome = a.outcome or "pending"
            lines.append(
                f"- [{a.created_at.strftime('%Y-%m-%d %H:%M')}] "
                f"{a.action_type} on {a.platform}/{a.campaign_id} "
                f"(${a.amount_usd:,.0f}) → Outcome: {outcome}"
            )
        return "\n".join(lines)

    def _format_dict(self, d: dict | None) -> str:
        if not d:
            return "None configured"
        return ", ".join(f"{k}: ${v:,.0f}" if isinstance(v, (int, float)) else f"{k}: {v}" for k, v in d.items())

    def _format_list(self, lst: list | None) -> str:
        if not lst:
            return "None"
        return ", ".join(str(item) for item in lst)

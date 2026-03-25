"""
ThoughtMinds — Alert Message Formatter
Validates and enforces the strict alert format from PRD §6.5.
"""

import logging
import re

from ml.output_schema import ModelOutput

logger = logging.getLogger("thoughtminds.claude_agent.formatter")


class AlertFormatter:
    """
    Enforces the strict alert format:
    WHAT IS HAPPENING: [one sentence]
    WHY THIS MATTERS: [one sentence]
    RECOMMENDED ACTION: [specific action]
    EXPECTED OUTCOME: [CPL change range]

    Max 120 words. No jargon. No hedging. One recommendation only.
    """

    REQUIRED_SECTIONS = [
        "WHAT IS HAPPENING:",
        "WHY THIS MATTERS:",
        "RECOMMENDED ACTION:",
        "EXPECTED OUTCOME:",
    ]

    MAX_WORDS = 120

    def format(self, claude_response: str, model_output: ModelOutput) -> str:
        """
        Validate and clean Claude's response.
        If the response doesn't match the required format, generate a fallback.
        """
        if not claude_response:
            return self.generate_fallback(model_output)

        # Check all required sections are present
        has_all_sections = all(
            section in claude_response for section in self.REQUIRED_SECTIONS
        )

        if not has_all_sections:
            logger.warning("Claude response missing required sections — using fallback")
            return self.generate_fallback(model_output)

        # Enforce word limit
        word_count = len(claude_response.split())
        if word_count > self.MAX_WORDS * 1.5:  # Allow some flexibility
            # Truncate to reasonable length
            claude_response = self._truncate(claude_response)

        return claude_response.strip()

    def generate_fallback(self, model_output: ModelOutput) -> str:
        """
        Generate a formatted alert message without Claude.
        Used when Claude API is unavailable or returns invalid format.
        """
        if not model_output.anomalies:
            return ""

        # Use the most severe anomaly
        worst = max(model_output.anomalies, key=lambda a: a.deviation_pct)
        action = model_output.recommended_action

        # Build WHAT IS HAPPENING
        direction = "risen" if worst.metric in ("cpl_usd", "frequency") else "dropped"
        what = (
            f"Your {worst.platform.replace('_', ' ').title()} "
            f"{worst.campaign_name or worst.campaign_id} "
            f"{worst.metric.replace('_', ' ').upper()} has {direction} to "
            f"${worst.current_value:.0f}" if worst.metric in ("cpl_usd", "cpc_usd")
            else f"{worst.current_value:.1f}"
        )
        what += f" — {worst.deviation_pct:.0f}% {'above' if direction == 'risen' else 'below'} your ${worst.baseline_value:.0f} baseline"
        what += f" for the last {worst.consecutive_intervals} intervals."

        # Build WHY THIS MATTERS
        if worst.metric == "cpl_usd":
            monthly_waste = (worst.current_value - worst.baseline_value) * 30 * 10  # rough estimate
            why = f"At current pace, you are on track to overspend by ${monthly_waste:,.0f} this month vs baseline."
        elif worst.metric == "roas":
            why = f"Declining ROAS indicates ad spend efficiency is dropping — revenue impact imminent."
        elif worst.metric == "frequency":
            why = f"Audience saturation (frequency {worst.current_value:.1f}) means diminishing returns on every dollar spent."
        else:
            why = f"This trend, if unaddressed, will continue to erode campaign performance."

        # Build RECOMMENDED ACTION
        if action:
            if action.type == "shift_budget":
                rec = (
                    f"Shift ${action.amount_usd:,.0f} daily budget from "
                    f"{action.from_platform.replace('_', ' ').title() if action.from_platform else 'underperforming'} "
                    f"to {action.to_platform.replace('_', ' ').title() if action.to_platform else 'better performing'} campaigns."
                )
            elif action.type == "pause_campaign":
                rec = f"Pause the underperforming campaign {action.from_campaign_id} to stop waste."
            elif action.type == "adjust_bid":
                rec = f"Reduce target CPA bid by {abs(action.expected_cpl_delta_pct):.0f}% on {action.from_platform}."
            else:
                rec = "Escalate to campaign manager for review."
        else:
            rec = "Review campaign performance and consider budget reallocation."

        # Build EXPECTED OUTCOME
        if action and action.expected_cpl_delta_pct:
            low = worst.baseline_value * (1 + (action.expected_cpl_delta_pct + 5) / 100)
            high = worst.baseline_value * (1 + (action.expected_cpl_delta_pct - 5) / 100)
            outcome = f"CPL should drop from ${worst.current_value:.0f} to ${min(low, high):.0f}–${max(low, high):.0f} within 48 hours."
        else:
            outcome = "Improvement expected within 48 hours of action."

        message = f"""WHAT IS HAPPENING: {what}

WHY THIS MATTERS: {why}

RECOMMENDED ACTION: {rec}

EXPECTED OUTCOME: {outcome}"""

        return message

    def _truncate(self, text: str) -> str:
        """Truncate to approximately MAX_WORDS words while keeping sections intact."""
        lines = text.strip().split("\n")
        result_lines = []
        total_words = 0

        for line in lines:
            words_in_line = len(line.split())
            if total_words + words_in_line > self.MAX_WORDS + 20:
                break
            result_lines.append(line)
            total_words += words_in_line

        return "\n".join(result_lines)

"""
ThoughtMinds — Claude Agent
Receives ML model JSON, applies reasoning, generates recommendations.
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Optional
from collections import defaultdict

from config.settings import settings
from ml.output_schema import ModelOutput
from claude_agent.prompt_builder import PromptBuilder
from claude_agent.decision_engine import DecisionEngine
from claude_agent.alert_formatter import AlertFormatter

logger = logging.getLogger("thoughtminds.claude_agent")


class ClaudeAgent:
    """
    Claude agent that:
    1. Receives ML model output JSON
    2. Applies business rules and decision logic
    3. Calls Claude API for alert message generation
    4. Returns formatted recommendation with action decision

    Rate limit: max 2 invocations per client per 30-min window.
    """

    MAX_INVOCATIONS_PER_WINDOW = 2
    WINDOW_MINUTES = 30

    def __init__(self, db=None):
        self.prompt_builder = PromptBuilder(db)
        self.decision_engine = DecisionEngine()
        self.alert_formatter = AlertFormatter()
        self._invocation_log: dict[str, list[datetime]] = defaultdict(list)

    def process(self, model_output: ModelOutput) -> dict:
        """
        Process ML model output and generate a recommendation.

        Returns:
            dict with keys:
            - action: 'auto_execute' | 'request_approval' | 'escalate' | 'no_action'
            - message: formatted alert text (if action needed)
            - raw_claude_response: Claude's raw output
            - decision_details: decision engine reasoning
        """
        client_id = model_output.client_id

        # ── No alert needed ──
        if not model_output.alert_required:
            return {
                "action": "no_action",
                "message": None,
                "raw_claude_response": None,
                "decision_details": "No anomaly detected",
            }

        # ── Rate limit check ──
        if not self._check_rate_limit(client_id):
            logger.warning(f"[{client_id}] Rate limit reached — skipping this interval")
            return {
                "action": "rate_limited",
                "message": None,
                "raw_claude_response": None,
                "decision_details": f"Rate limited: max {self.MAX_INVOCATIONS_PER_WINDOW} per {self.WINDOW_MINUTES} min",
            }

        # ── Decision engine: what action type? ──
        decision = self.decision_engine.decide(model_output)

        # ── Generate alert message via Claude ──
        try:
            system_prompt = self.prompt_builder.build(client_id)
            user_message = model_output.model_dump_json(indent=2)
            claude_response = self._call_claude(system_prompt, user_message)

            # Validate and format the response
            formatted_message = self.alert_formatter.format(
                claude_response, model_output
            )

        except Exception as e:
            logger.error(f"[{client_id}] Claude invocation failed: {e}")
            # Fallback: generate message without Claude
            formatted_message = self.alert_formatter.generate_fallback(model_output)
            claude_response = None

        # Record invocation
        self._invocation_log[client_id].append(datetime.utcnow())

        return {
            "action": decision["action"],
            "message": formatted_message,
            "raw_claude_response": claude_response,
            "decision_details": decision,
            "model_output": model_output,
        }

    def _call_claude(self, system_prompt: str, user_message: str) -> str:
        """Call the Anthropic Claude API."""
        api_key = settings.claude.api_key

        if not api_key:
            logger.warning("No Anthropic API key configured — using fallback message generation")
            raise ValueError("Anthropic API key not configured")

        import anthropic

        client = anthropic.Anthropic(api_key=api_key)

        response = client.messages.create(
            model=settings.claude.model,
            max_tokens=settings.claude.max_tokens,
            temperature=settings.claude.temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_message}
            ],
        )

        return response.content[0].text

    def _check_rate_limit(self, client_id: str) -> bool:
        """Check if we're within the rate limit for this client."""
        cutoff = datetime.utcnow() - timedelta(minutes=self.WINDOW_MINUTES)
        recent = [t for t in self._invocation_log.get(client_id, []) if t > cutoff]
        self._invocation_log[client_id] = recent  # Clean up old entries
        return len(recent) < self.MAX_INVOCATIONS_PER_WINDOW

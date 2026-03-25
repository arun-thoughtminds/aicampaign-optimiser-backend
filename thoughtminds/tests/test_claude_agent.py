"""Tests for Claude agent decision engine and alert formatter."""

import pytest
from claude_agent.decision_engine import DecisionEngine
from claude_agent.alert_formatter import AlertFormatter
from ml.output_schema import (
    ModelOutput, Anomaly, RecommendedAction, BusinessRulesContext,
)


class TestDecisionEngine:
    def setup_method(self):
        self.engine = DecisionEngine()

    def _make_output(self, action_type="shift_budget", amount=400, confidence=0.8):
        return ModelOutput(
            client_id="test",
            alert_required=True,
            alert_severity="medium",
            anomalies=[
                Anomaly(
                    metric="cpl_usd",
                    platform="meta_ads",
                    campaign_id="meta-001",
                    current_value=94,
                    baseline_value=70,
                    deviation_pct=35,
                    consecutive_intervals=3,
                )
            ],
            recommended_action=RecommendedAction(
                type=action_type,
                from_platform="meta_ads",
                to_platform="google_ads",
                amount_usd=amount,
                expected_cpl_delta_pct=-18.5,
                confidence=confidence,
            ),
            business_rules_context=BusinessRulesContext(
                budget_caps={},
                frozen_campaigns=["frozen-camp-999"],
                max_single_action_usd=2000,
                auto_execute_threshold_usd=500,
            ),
        )

    def test_no_alert_returns_no_action(self):
        output = ModelOutput(client_id="test", alert_required=False)
        result = self.engine.decide(output)
        assert result["action"] == "no_action"

    def test_auto_execute_under_threshold(self):
        output = self._make_output(amount=400)
        result = self.engine.decide(output)
        assert result["action"] == "auto_execute"

    def test_approval_required_over_threshold(self):
        output = self._make_output(amount=1500)
        result = self.engine.decide(output)
        assert result["action"] == "request_approval"

    def test_escalation_for_high_amount(self):
        output = self._make_output(amount=3000)
        result = self.engine.decide(output)
        assert result["action"] == "approval_and_escalate"
        assert result["requires_escalation"] is True

    def test_pause_always_requires_approval(self):
        output = self._make_output(action_type="pause_campaign", amount=0)
        result = self.engine.decide(output)
        assert result["action"] == "request_approval"

    def test_low_confidence_escalates(self):
        output = self._make_output(confidence=0.4)
        result = self.engine.decide(output)
        assert result["action"] == "escalate"

    def test_frozen_campaign_escalates(self):
        output = self._make_output()
        output.recommended_action.from_campaign_id = "frozen-camp-999"
        result = self.engine.decide(output)
        assert result["action"] == "escalate"
        assert "frozen" in result["reason"].lower()


class TestAlertFormatter:
    def setup_method(self):
        self.formatter = AlertFormatter()

    def test_valid_format_passes(self):
        text = """WHAT IS HAPPENING: CPL rose to $94.

WHY THIS MATTERS: Over $28k monthly waste.

RECOMMENDED ACTION: Shift $800 from Meta to Google.

EXPECTED OUTCOME: CPL drops to $74-78."""

        output = ModelOutput(client_id="test", alert_required=True)
        result = self.formatter.format(text, output)
        assert "WHAT IS HAPPENING" in result
        assert "RECOMMENDED ACTION" in result

    def test_fallback_generation(self):
        output = ModelOutput(
            client_id="test",
            alert_required=True,
            anomalies=[
                Anomaly(
                    metric="cpl_usd",
                    platform="meta_ads",
                    campaign_id="meta-001",
                    campaign_name="Meta UAE",
                    current_value=94,
                    baseline_value=70,
                    deviation_pct=35,
                    consecutive_intervals=3,
                )
            ],
            recommended_action=RecommendedAction(
                type="shift_budget",
                from_platform="meta_ads",
                to_platform="google_ads",
                amount_usd=800,
                expected_cpl_delta_pct=-18.5,
                confidence=0.82,
            ),
        )
        result = self.formatter.generate_fallback(output)
        assert "WHAT IS HAPPENING" in result
        assert "WHY THIS MATTERS" in result
        assert "RECOMMENDED ACTION" in result
        assert "EXPECTED OUTCOME" in result

    def test_missing_sections_triggers_fallback(self):
        bad_response = "This is a bad response without sections"
        output = ModelOutput(
            client_id="test",
            alert_required=True,
            anomalies=[
                Anomaly(
                    metric="cpl_usd", platform="meta_ads",
                    campaign_id="m1", current_value=94,
                    baseline_value=70, deviation_pct=35,
                    consecutive_intervals=3,
                )
            ],
        )
        result = self.formatter.format(bad_response, output)
        assert "WHAT IS HAPPENING" in result  # Falls back to generated format

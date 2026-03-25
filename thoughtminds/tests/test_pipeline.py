"""Tests for the full ML pipeline (end-to-end with mock data)."""

import pytest
from ml.output_schema import ModelOutput
from ml.pipeline import MLPipeline


class TestMLPipeline:
    def test_pipeline_returns_model_output(self, db, sample_client, sample_metrics, sample_baselines):
        """Pipeline should produce a valid ModelOutput."""
        pipeline = MLPipeline(db)
        output = pipeline.run(sample_client.id)

        assert isinstance(output, ModelOutput)
        assert output.client_id == sample_client.id

    def test_pipeline_with_no_data(self, db, sample_client):
        """Pipeline should handle clients with no data gracefully."""
        pipeline = MLPipeline(db)
        output = pipeline.run(sample_client.id)

        assert isinstance(output, ModelOutput)
        # With no baselines, should return no alert or compute on the fly
        assert output.client_id == sample_client.id

    def test_output_schema_validation(self, db, sample_client, sample_metrics, sample_baselines):
        """Output should be serialisable and match the PRD schema."""
        pipeline = MLPipeline(db)
        output = pipeline.run(sample_client.id)

        # Should serialise to JSON without errors
        json_str = output.model_dump_json()
        assert "client_id" in json_str
        assert "alert_required" in json_str

        # Deserialise back
        parsed = ModelOutput.model_validate_json(json_str)
        assert parsed.client_id == output.client_id

    def test_severity_computation(self):
        """Test severity levels based on deviation and intervals."""
        from ml.output_schema import Anomaly

        pipeline = MLPipeline()

        # High severity
        high_anomalies = [Anomaly(
            metric="cpl_usd", platform="meta_ads", campaign_id="m1",
            current_value=130, baseline_value=70, deviation_pct=85,
            consecutive_intervals=5,
        )]
        assert pipeline._compute_severity(high_anomalies) == "high"

        # Medium severity
        med_anomalies = [Anomaly(
            metric="cpl_usd", platform="meta_ads", campaign_id="m1",
            current_value=94, baseline_value=70, deviation_pct=35,
            consecutive_intervals=3,
        )]
        assert pipeline._compute_severity(med_anomalies) == "medium"

        # Low severity
        low_anomalies = [Anomaly(
            metric="ctr_pct", platform="google_ads", campaign_id="g1",
            current_value=2.0, baseline_value=2.5, deviation_pct=20,
            consecutive_intervals=2,
        )]
        assert pipeline._compute_severity(low_anomalies) == "low"

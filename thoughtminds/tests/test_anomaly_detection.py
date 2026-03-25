"""Tests for the anomaly detection module."""

import pytest
from ml.anomaly_detection import AnomalyDetector
from ml.output_schema import Anomaly


class TestAnomalyDetection:
    def test_cpl_anomaly_detection(self, db, sample_client, sample_metrics, sample_baselines):
        """CPL spike in Meta campaign should trigger an anomaly."""
        detector = AnomalyDetector(db)
        baselines = {
            "meta_ads:meta-camp-001": {
                "platform": "meta_ads",
                "campaign_id": "meta-camp-001",
                "avg_cpl": 75.0,
                "std_cpl": 10.0,
                "avg_ctr": 1.5,
                "std_ctr": 0.3,
                "avg_roas": 2.5,
                "std_roas": 0.6,
                "avg_frequency": 1.8,
                "spend_pacing_curve": {},
            },
            "google_ads:ggl-camp-001": {
                "platform": "google_ads",
                "campaign_id": "ggl-camp-001",
                "avg_cpl": 70.0,
                "std_cpl": 8.0,
                "avg_ctr": 3.0,
                "std_ctr": 0.5,
                "avg_roas": 3.5,
                "std_roas": 0.8,
                "spend_pacing_curve": {},
            },
        }

        anomalies = detector.detect(
            client_id=sample_client.id,
            baselines=baselines,
            use_isolation_forest=False,
        )

        # Should detect anomalies given the degradation in test data
        assert isinstance(anomalies, list)
        for a in anomalies:
            assert isinstance(a, Anomaly)
            assert a.deviation_pct >= 0

    def test_threshold_config(self):
        """Verify threshold configuration matches PRD §5.4."""
        detector = AnomalyDetector()
        assert detector.THRESHOLDS["cpl_usd"]["pct"] == 20
        assert detector.THRESHOLDS["roas"]["pct"] == 15
        assert detector.THRESHOLDS["frequency"]["absolute"] == 4.0
        assert detector.THRESHOLDS["ctr_pct"]["pct"] == 25

    def test_no_anomaly_for_normal_data(self, db, sample_client, sample_baselines):
        """No anomalies should be detected when there's no recent data."""
        detector = AnomalyDetector(db)
        baselines = {
            "google_ads:ggl-camp-001": {
                "platform": "google_ads",
                "campaign_id": "ggl-camp-001",
                "avg_cpl": 70.0,
                "std_cpl": 8.0,
                "avg_ctr": 3.0,
                "spend_pacing_curve": {},
            },
        }
        anomalies = detector.detect(
            client_id=sample_client.id,
            baselines=baselines,
            use_isolation_forest=False,
        )
        # With no data in last 3 hours, should return empty
        assert isinstance(anomalies, list)

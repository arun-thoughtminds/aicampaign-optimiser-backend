"""Tests for data ingestion connectors (mock mode)."""

import pytest
from ingestion.connectors.google_ads import GoogleAdsConnector
from ingestion.connectors.meta_ads import MetaAdsConnector


class TestGoogleAdsConnector:
    def test_authenticate_mock_mode(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        assert connector.authenticate() is True

    def test_platform_name(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        assert connector.platform_name == "google_ads"

    def test_fetch_campaigns_returns_data(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        campaigns = connector.fetch_campaigns()
        assert len(campaigns) > 0
        assert all("campaign_id" in c for c in campaigns)
        assert all("campaign_name" in c for c in campaigns)

    def test_fetch_metrics_schema(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        metrics = connector.fetch_metrics()
        assert len(metrics) > 0

        required_fields = [
            "client_id", "snapshot_at", "platform", "campaign_id",
            "spend_usd", "impressions", "clicks", "conversions",
            "cpl_usd", "cpc_usd", "ctr_pct",
        ]
        for m in metrics:
            for field in required_fields:
                assert field in m, f"Missing field: {field}"
            assert m["platform"] == "google_ads"
            assert m["client_id"] == "test-client"

    def test_backfill_returns_historical_data(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        data = connector.backfill(days=10)
        assert len(data) > 0

    def test_metrics_have_realistic_values(self):
        connector = GoogleAdsConnector(client_id="test-client", mock_mode=True)
        metrics = connector.fetch_metrics()
        for m in metrics:
            assert m["spend_usd"] >= 0
            assert m["impressions"] >= 0
            assert m["clicks"] >= 0
            assert m["ctr_pct"] >= 0


class TestMetaAdsConnector:
    def test_authenticate_mock_mode(self):
        connector = MetaAdsConnector(client_id="test-client", mock_mode=True)
        assert connector.authenticate() is True

    def test_platform_name(self):
        connector = MetaAdsConnector(client_id="test-client", mock_mode=True)
        assert connector.platform_name == "meta_ads"

    def test_fetch_metrics_has_frequency(self):
        connector = MetaAdsConnector(client_id="test-client", mock_mode=True)
        metrics = connector.fetch_metrics()
        assert len(metrics) > 0
        # Meta metrics should include frequency
        for m in metrics:
            assert "frequency" in m
            assert m["frequency"] is not None

    def test_fetch_specific_campaigns(self):
        connector = MetaAdsConnector(client_id="test-client", mock_mode=True)
        metrics = connector.fetch_metrics(campaign_ids=["meta-camp-001"])
        assert len(metrics) == 1
        assert metrics[0]["campaign_id"] == "meta-camp-001"

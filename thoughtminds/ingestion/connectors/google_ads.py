"""
ThoughtMinds — Google Ads Connector
Full OAuth2 scaffold + mock mode with realistic synthetic data.
"""

import random
import math
from datetime import datetime, timedelta
from typing import Any

from ingestion.connectors.base import BaseConnector
from config.settings import settings


class GoogleAdsConnector(BaseConnector):
    """
    Google Ads API v17+ connector.
    When GOOGLE_ADS_MOCK_MODE=true, returns realistic synthetic data.
    When credentials are provided and mock_mode=false, uses google-ads Python client.
    """

    def __init__(self, client_id: str, mock_mode: bool | None = None):
        _mock = mock_mode if mock_mode is not None else settings.google_ads.mock_mode
        super().__init__(client_id=client_id, mock_mode=_mock)
        self._credentials = {
            "client_id": settings.google_ads.client_id,
            "client_secret": settings.google_ads.client_secret,
            "refresh_token": settings.google_ads.refresh_token,
            "developer_token": settings.google_ads.developer_token,
            "login_customer_id": settings.google_ads.login_customer_id,
        }
        self._api_client = None

    @property
    def platform_name(self) -> str:
        return "google_ads"

    def authenticate(self) -> bool:
        if self.mock_mode:
            return True
        # ── Live OAuth2 flow ──
        # Requires: pip install google-ads
        try:
            from google.ads.googleads.client import GoogleAdsClient
            self._api_client = GoogleAdsClient.load_from_dict({
                "client_id": self._credentials["client_id"],
                "client_secret": self._credentials["client_secret"],
                "refresh_token": self._credentials["refresh_token"],
                "developer_token": self._credentials["developer_token"],
                "login_customer_id": self._credentials["login_customer_id"],
                "use_proto_plus": True,
            })
            return True
        except Exception as e:
            print(f"[GoogleAds] Authentication failed: {e}")
            return False

    def fetch_campaigns(self) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_campaigns()
        # TODO: Live API — GoogleAdsService.search with campaign query
        raise NotImplementedError("Live Google Ads campaign fetch not yet activated")

    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_metrics(campaign_ids)
        # TODO: Live API — GoogleAdsService.search with metrics query
        raise NotImplementedError("Live Google Ads metrics fetch not yet activated")

    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_backfill(days)
        # TODO: Live API — historical data pull with date range segments
        raise NotImplementedError("Live Google Ads backfill not yet activated")

    # ──────────────────────────────────────────────
    # Mock Data Generators (realistic patterns)
    # ──────────────────────────────────────────────

    _CAMPAIGNS = [
        {"id": "ggl-camp-001", "name": "Google Search — UAE — Brand", "geo": "UAE", "daily_budget": 500},
        {"id": "ggl-camp-002", "name": "Google Search — UAE — Non-Brand", "geo": "UAE", "daily_budget": 800},
        {"id": "ggl-camp-003", "name": "Google Search — KSA — Brand", "geo": "KSA", "daily_budget": 400},
        {"id": "ggl-camp-004", "name": "Google Display — UAE — Retargeting", "geo": "UAE", "daily_budget": 300},
        {"id": "ggl-camp-005", "name": "Google Search — UK — Lead Gen", "geo": "UK", "daily_budget": 600},
    ]

    def _mock_campaigns(self) -> list[dict[str, Any]]:
        return [
            {
                "campaign_id": c["id"],
                "campaign_name": c["name"],
                "geo": c["geo"],
                "daily_budget_usd": c["daily_budget"],
                "status": "ENABLED",
            }
            for c in self._CAMPAIGNS
        ]

    def _mock_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        now = datetime.utcnow()
        results = []
        campaigns = self._CAMPAIGNS
        if campaign_ids:
            campaigns = [c for c in campaigns if c["id"] in campaign_ids]

        for camp in campaigns:
            metrics = self._generate_realistic_metrics(camp, now)
            results.append(metrics)
        return results

    def _mock_backfill(self, days: int = 90) -> list[dict[str, Any]]:
        results = []
        now = datetime.utcnow()
        for day_offset in range(days, 0, -1):
            snapshot_time = now - timedelta(days=day_offset)
            # 48 intervals per day (every 30 min)
            for interval in range(0, 48, 4):  # sample every 2 hours for backfill
                ts = snapshot_time.replace(
                    hour=(interval // 2) % 24,
                    minute=(interval % 2) * 30,
                )
                for camp in self._CAMPAIGNS:
                    metrics = self._generate_realistic_metrics(camp, ts, add_degradation=(day_offset < 10))
                    results.append(metrics)
        return results

    def _generate_realistic_metrics(
        self, campaign: dict, snapshot_at: datetime, add_degradation: bool = False
    ) -> dict[str, Any]:
        """Generate realistic Google Ads metrics with optional degradation pattern."""
        base_spend = campaign["daily_budget"] / 48  # per 30-min interval
        hour = snapshot_at.hour
        dow = snapshot_at.weekday()

        # Hourly traffic pattern (higher during business hours)
        hour_mult = 0.3 + 0.7 * math.exp(-0.5 * ((hour - 14) / 4) ** 2)
        # Weekend dip
        dow_mult = 0.7 if dow >= 5 else 1.0

        spend = base_spend * hour_mult * dow_mult * random.uniform(0.85, 1.15)
        impressions = int(spend * random.uniform(80, 150))
        ctr = random.uniform(0.02, 0.06)
        clicks = max(1, int(impressions * ctr))
        conv_rate = random.uniform(0.03, 0.08)
        conversions = max(0, int(clicks * conv_rate))

        # Degradation simulation (CPL spike)
        if add_degradation and "Non-Brand" in campaign["name"]:
            spend *= 1.35
            conversions = max(1, int(conversions * 0.6))

        cpl = spend / conversions if conversions > 0 else 0
        cpc = spend / clicks if clicks > 0 else 0
        roas = random.uniform(2.0, 5.0) * (0.6 if add_degradation else 1.0)

        return {
            "client_id": self.client_id,
            "snapshot_at": snapshot_at.isoformat(),
            "platform": "google_ads",
            "campaign_id": campaign["id"],
            "campaign_name": campaign["name"],
            "geo": campaign["geo"],
            "spend_usd": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "conversions": conversions,
            "cpl_usd": round(cpl, 2),
            "cpc_usd": round(cpc, 2),
            "ctr_pct": round(clicks / impressions * 100, 2) if impressions > 0 else 0,
            "roas": round(roas, 2),
            "frequency": None,  # Not applicable for Google
            "budget_remaining_usd": round(campaign["daily_budget"] - spend * random.uniform(5, 20), 2),
            "daily_budget_usd": campaign["daily_budget"],
        }

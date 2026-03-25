"""
ThoughtMinds — Meta Ads Connector
Access token auth scaffold + mock mode with realistic synthetic data.
"""

import random
import math
from datetime import datetime, timedelta
from typing import Any

from ingestion.connectors.base import BaseConnector
from config.settings import settings


class MetaAdsConnector(BaseConnector):
    """
    Meta Marketing API v19+ connector.
    When META_ADS_MOCK_MODE=true, returns realistic synthetic data.
    When credentials are provided and mock_mode=false, uses Meta Marketing API.
    """

    def __init__(self, client_id: str, mock_mode: bool | None = None):
        _mock = mock_mode if mock_mode is not None else settings.meta_ads.mock_mode
        super().__init__(client_id=client_id, mock_mode=_mock)
        self._credentials = {
            "access_token": settings.meta_ads.access_token,
            "ad_account_id": settings.meta_ads.ad_account_id,
            "app_secret": settings.meta_ads.app_secret,
        }
        self._api = None

    @property
    def platform_name(self) -> str:
        return "meta_ads"

    def authenticate(self) -> bool:
        if self.mock_mode:
            return True
        # ── Live access token flow ──
        try:
            import httpx
            resp = httpx.get(
                "https://graph.facebook.com/v19.0/me",
                params={"access_token": self._credentials["access_token"]},
            )
            resp.raise_for_status()
            self._api = {"access_token": self._credentials["access_token"]}
            return True
        except Exception as e:
            print(f"[MetaAds] Authentication failed: {e}")
            return False

    def fetch_campaigns(self) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_campaigns()
        # TODO: GET /act_{ad_account_id}/campaigns
        raise NotImplementedError("Live Meta Ads campaign fetch not yet activated")

    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_metrics(campaign_ids)
        # TODO: GET /act_{ad_account_id}/insights with campaign breakdowns
        raise NotImplementedError("Live Meta Ads metrics fetch not yet activated")

    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        if self.mock_mode:
            return self._mock_backfill(days)
        # TODO: Insights API with date_preset or time_range
        raise NotImplementedError("Live Meta Ads backfill not yet activated")

    # ──────────────────────────────────────────────
    # Mock Data Generators (realistic patterns)
    # ──────────────────────────────────────────────

    _CAMPAIGNS = [
        {"id": "meta-camp-001", "name": "Meta — UAE — Lead Gen — Lookalike", "geo": "UAE", "daily_budget": 600},
        {"id": "meta-camp-002", "name": "Meta — UAE — Retargeting — Website Visitors", "geo": "UAE", "daily_budget": 350},
        {"id": "meta-camp-003", "name": "Meta — KSA — Awareness — Video", "geo": "KSA", "daily_budget": 450},
        {"id": "meta-camp-004", "name": "Meta — UAE — Conversions — Broad", "geo": "UAE", "daily_budget": 700},
        {"id": "meta-camp-005", "name": "Meta — UK — Lead Gen — Interest", "geo": "UK", "daily_budget": 500},
    ]

    def _mock_campaigns(self) -> list[dict[str, Any]]:
        return [
            {
                "campaign_id": c["id"],
                "campaign_name": c["name"],
                "geo": c["geo"],
                "daily_budget_usd": c["daily_budget"],
                "status": "ACTIVE",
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
            for interval in range(0, 48, 4):  # sample every 2 hours
                ts = snapshot_time.replace(
                    hour=(interval // 2) % 24,
                    minute=(interval % 2) * 30,
                )
                for camp in self._CAMPAIGNS:
                    add_saturation = (day_offset < 15 and "Lookalike" in camp["name"])
                    metrics = self._generate_realistic_metrics(camp, ts, add_saturation=add_saturation)
                    results.append(metrics)
        return results

    def _generate_realistic_metrics(
        self, campaign: dict, snapshot_at: datetime, add_saturation: bool = False
    ) -> dict[str, Any]:
        """Generate realistic Meta Ads metrics with optional audience saturation."""
        base_spend = campaign["daily_budget"] / 48
        hour = snapshot_at.hour
        dow = snapshot_at.weekday()

        # Social media peak hours (evenings)
        hour_mult = 0.4 + 0.6 * math.exp(-0.5 * ((hour - 20) / 3) ** 2)
        # Weekends slightly better for Meta
        dow_mult = 1.1 if dow >= 5 else 1.0

        spend = base_spend * hour_mult * dow_mult * random.uniform(0.8, 1.2)
        reach = int(spend * random.uniform(150, 300))
        impressions = int(reach * random.uniform(1.2, 2.5))
        ctr = random.uniform(0.008, 0.025)
        clicks = max(1, int(impressions * ctr))
        conv_rate = random.uniform(0.02, 0.06)
        conversions = max(0, int(clicks * conv_rate))

        # Frequency — increases with audience saturation
        base_frequency = impressions / reach if reach > 0 else 1.0
        frequency = base_frequency
        if add_saturation:
            frequency = min(base_frequency * 2.5, 6.0)  # Saturated audience
            conversions = max(1, int(conversions * 0.4))  # Drop conversions
            spend *= 1.2  # Spend efficiency drops

        cpl = spend / conversions if conversions > 0 else 0
        cpc = spend / clicks if clicks > 0 else 0
        cpm = (spend / impressions * 1000) if impressions > 0 else 0
        roas = random.uniform(1.5, 4.0) * (0.5 if add_saturation else 1.0)

        return {
            "client_id": self.client_id,
            "snapshot_at": snapshot_at.isoformat(),
            "platform": "meta_ads",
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
            "frequency": round(frequency, 2),
            "budget_remaining_usd": round(campaign["daily_budget"] - spend * random.uniform(5, 20), 2),
            "daily_budget_usd": campaign["daily_budget"],
        }

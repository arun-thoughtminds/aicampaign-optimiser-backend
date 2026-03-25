"""
ThoughtMinds — HubSpot CRM Connector (v2 Stub)
Interface defined. API integration deferred until keys are provided.
"""

from typing import Any
from datetime import datetime

from ingestion.connectors.base import BaseConnector


class HubSpotConnector(BaseConnector):
    """
    HubSpot CRM API connector — v2 stub.
    Schema and interface defined. Activate by injecting API key.

    Expected data: Lead quality score, deal stage, close rate, source attribution by campaign.
    """

    @property
    def platform_name(self) -> str:
        return "hubspot"

    def authenticate(self) -> bool:
        if self.mock_mode:
            return True
        # TODO: Implement HubSpot API key authentication
        # Endpoint: GET https://api.hubapi.com/crm/v3/objects/contacts
        # Auth: Bearer token via HUBSPOT_API_KEY
        raise NotImplementedError("HubSpot authentication — awaiting API key")

    def fetch_campaigns(self) -> list[dict[str, Any]]:
        # TODO: Map HubSpot campaigns to internal schema
        raise NotImplementedError("HubSpot campaign fetch — v2 feature")

    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        # TODO: Pull lead quality scores, deal stages, close rates
        # Expected schema per record:
        # {
        #     "client_id": str,
        #     "snapshot_at": ISO timestamp,
        #     "platform": "hubspot",
        #     "campaign_id": str (source campaign attribution),
        #     "lead_quality_score": float,
        #     "deal_stage": str,
        #     "close_rate": float,
        #     "lead_count": int,
        # }
        raise NotImplementedError("HubSpot metrics fetch — v2 feature")

    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        raise NotImplementedError("HubSpot backfill — v2 feature")

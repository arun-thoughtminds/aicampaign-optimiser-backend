"""
ThoughtMinds — Salesforce CRM Connector (v2 Stub)
Interface defined. API integration deferred until keys are provided.
"""

from typing import Any

from ingestion.connectors.base import BaseConnector


class SalesforceConnector(BaseConnector):
    """
    Salesforce REST API connector — v2 stub.
    Schema and interface defined. Activate by injecting OAuth credentials.

    Expected data: Opportunity conversion, lead-to-close time, revenue attribution by campaign.
    """

    @property
    def platform_name(self) -> str:
        return "salesforce"

    def authenticate(self) -> bool:
        if self.mock_mode:
            return True
        # TODO: Implement Salesforce OAuth2 flow
        # - Client ID + Client Secret + Username + Password + Security Token
        # - Endpoint: https://login.salesforce.com/services/oauth2/token
        raise NotImplementedError("Salesforce authentication — awaiting credentials")

    def fetch_campaigns(self) -> list[dict[str, Any]]:
        raise NotImplementedError("Salesforce campaign fetch — v2 feature")

    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        # Expected schema per record:
        # {
        #     "client_id": str,
        #     "snapshot_at": ISO timestamp,
        #     "platform": "salesforce",
        #     "campaign_id": str,
        #     "opportunity_count": int,
        #     "conversion_rate": float,
        #     "avg_lead_to_close_days": float,
        #     "revenue_attributed_usd": float,
        # }
        raise NotImplementedError("Salesforce metrics fetch — v2 feature")

    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        raise NotImplementedError("Salesforce backfill — v2 feature")

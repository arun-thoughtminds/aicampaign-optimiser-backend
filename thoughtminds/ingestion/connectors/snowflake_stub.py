"""
ThoughtMinds — Snowflake Connector (v2 Stub)
Interface defined. API integration deferred until keys are provided.
"""

from typing import Any

from ingestion.connectors.base import BaseConnector


class SnowflakeConnector(BaseConnector):
    """
    Snowflake Connector — v2 stub.
    Used for custom client metrics enrichment only.
    Activate by injecting Snowflake credentials.
    """

    @property
    def platform_name(self) -> str:
        return "snowflake"

    def authenticate(self) -> bool:
        if self.mock_mode:
            return True
        # TODO: Implement Snowflake connector
        # pip install snowflake-connector-python
        # snowflake.connector.connect(account=..., user=..., password=..., warehouse=..., database=..., schema=...)
        raise NotImplementedError("Snowflake authentication — awaiting credentials")

    def fetch_campaigns(self) -> list[dict[str, Any]]:
        raise NotImplementedError("Snowflake does not have campaigns — enrichment only")

    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        # TODO: Query custom enrichment tables
        # Expected: client-specific custom metrics joined by campaign_id
        raise NotImplementedError("Snowflake metrics fetch — v2 feature")

    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        raise NotImplementedError("Snowflake backfill — v2 feature")

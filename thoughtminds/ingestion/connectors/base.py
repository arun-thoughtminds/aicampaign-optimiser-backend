"""
ThoughtMinds — Base Connector Interface
All data source connectors must implement this abstract class.
"""

from abc import ABC, abstractmethod
from typing import Any
from datetime import datetime


class BaseConnector(ABC):
    """Abstract base for all data source connectors."""

    def __init__(self, client_id: str, mock_mode: bool = True):
        self.client_id = client_id
        self.mock_mode = mock_mode

    @abstractmethod
    def authenticate(self) -> bool:
        """Establish connection / refresh tokens. Returns True on success."""
        ...

    @abstractmethod
    def fetch_campaigns(self) -> list[dict[str, Any]]:
        """Return list of campaigns with metadata."""
        ...

    @abstractmethod
    def fetch_metrics(self, campaign_ids: list[str] | None = None) -> list[dict[str, Any]]:
        """
        Fetch current metrics for the given campaigns (or all if None).
        Returns list of dicts matching the campaign_metrics schema.
        """
        ...

    @abstractmethod
    def backfill(self, days: int = 90) -> list[dict[str, Any]]:
        """
        Pull historical data for the given number of days.
        Used during onboarding.
        """
        ...

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Return the platform identifier: 'google_ads', 'meta_ads', etc."""
        ...

"""
ThoughtMinds — Meta Ads Action Executor
Wraps Meta Marketing API for budget shifts and ad set pausing.
"""

import logging
from typing import Any

import httpx

from config.settings import settings

logger = logging.getLogger("thoughtminds.actions.meta_ads")


class MetaAdsActionExecutor:
    """
    Executes campaign actions via Meta Marketing API.
    Mock mode returns success with simulated response.
    """

    BASE_URL = "https://graph.facebook.com/v19.0"

    def __init__(self, mock_mode: bool | None = None):
        self.mock_mode = mock_mode if mock_mode is not None else settings.meta_ads.mock_mode
        self._access_token = settings.meta_ads.access_token
        self._ad_account_id = settings.meta_ads.ad_account_id

    def shift_budget(
        self,
        campaign_id: str,
        new_daily_budget_usd: float,
    ) -> dict[str, Any]:
        """
        Change daily budget for a campaign.
        API: POST /act_{ad_account_id}/campaigns — daily_budget field
        """
        if self.mock_mode:
            logger.info(
                f"[MOCK] Meta Ads budget shift: campaign={campaign_id}, "
                f"new_daily_budget=${new_daily_budget_usd:.2f}"
            )
            return {
                "status": "success",
                "mock": True,
                "campaign_id": campaign_id,
                "new_daily_budget_usd": new_daily_budget_usd,
            }

        # Meta uses cents
        daily_budget_cents = int(new_daily_budget_usd * 100)

        try:
            response = httpx.post(
                f"{self.BASE_URL}/{campaign_id}",
                params={
                    "access_token": self._access_token,
                    "daily_budget": daily_budget_cents,
                },
            )
            response.raise_for_status()

            return {
                "status": "success",
                "campaign_id": campaign_id,
                "new_daily_budget_usd": new_daily_budget_usd,
                "api_response": response.json(),
            }

        except Exception as e:
            logger.error(f"Meta Ads budget shift failed: {e}")
            return {"status": "error", "error": str(e)}

    def pause_adset(
        self,
        adset_id: str,
    ) -> dict[str, Any]:
        """
        Pause an ad set.
        API: POST /act_{ad_account_id}/adsets — status: PAUSED
        """
        if self.mock_mode:
            logger.info(f"[MOCK] Meta Ads pause ad set: {adset_id}")
            return {
                "status": "success",
                "mock": True,
                "adset_id": adset_id,
                "new_status": "PAUSED",
            }

        try:
            response = httpx.post(
                f"{self.BASE_URL}/{adset_id}",
                params={
                    "access_token": self._access_token,
                    "status": "PAUSED",
                },
            )
            response.raise_for_status()

            return {
                "status": "success",
                "adset_id": adset_id,
                "new_status": "PAUSED",
                "api_response": response.json(),
            }

        except Exception as e:
            logger.error(f"Meta Ads pause failed: {e}")
            return {"status": "error", "error": str(e)}

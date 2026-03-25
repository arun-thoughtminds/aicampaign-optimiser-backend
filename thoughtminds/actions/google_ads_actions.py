"""
ThoughtMinds — Google Ads Action Executor
Wraps Google Ads API for budget shifts, pausing, and bid adjustments.
"""

import logging
from typing import Any

from config.settings import settings

logger = logging.getLogger("thoughtminds.actions.google_ads")


class GoogleAdsActionExecutor:
    """
    Executes campaign actions via Google Ads API.
    Mock mode returns success with simulated response.
    """

    def __init__(self, mock_mode: bool | None = None):
        self.mock_mode = mock_mode if mock_mode is not None else settings.google_ads.mock_mode
        self._client = None

    def _get_client(self):
        """Get authenticated Google Ads client."""
        if self.mock_mode:
            return None
        try:
            from google.ads.googleads.client import GoogleAdsClient
            self._client = GoogleAdsClient.load_from_dict({
                "client_id": settings.google_ads.client_id,
                "client_secret": settings.google_ads.client_secret,
                "refresh_token": settings.google_ads.refresh_token,
                "developer_token": settings.google_ads.developer_token,
                "login_customer_id": settings.google_ads.login_customer_id,
                "use_proto_plus": True,
            })
            return self._client
        except Exception as e:
            logger.error(f"Google Ads client init failed: {e}")
            raise

    def shift_budget(
        self,
        customer_id: str,
        campaign_id: str,
        new_daily_budget_usd: float,
    ) -> dict[str, Any]:
        """
        Change daily budget for a campaign.
        API: CampaignBudgetService.mutateCampaignBudgets
        """
        if self.mock_mode:
            logger.info(
                f"[MOCK] Google Ads budget shift: campaign={campaign_id}, "
                f"new_daily_budget=${new_daily_budget_usd:.2f}"
            )
            return {
                "status": "success",
                "mock": True,
                "campaign_id": campaign_id,
                "new_daily_budget_usd": new_daily_budget_usd,
            }

        # ── Live API ──
        client = self._get_client()
        budget_service = client.get_service("CampaignBudgetService")

        # Convert to micros (Google Ads uses micros)
        amount_micros = int(new_daily_budget_usd * 1_000_000)

        operation = client.get_type("CampaignBudgetOperation")
        budget = operation.update
        budget.resource_name = f"customers/{customer_id}/campaignBudgets/{campaign_id}"
        budget.amount_micros = amount_micros

        field_mask = client.get_type("FieldMask")
        field_mask.paths.append("amount_micros")
        operation.update_mask.CopyFrom(field_mask)

        response = budget_service.mutate_campaign_budgets(
            customer_id=customer_id,
            operations=[operation],
        )

        return {
            "status": "success",
            "resource_name": response.results[0].resource_name,
            "new_daily_budget_usd": new_daily_budget_usd,
        }

    def pause_ad_group(
        self,
        customer_id: str,
        ad_group_id: str,
    ) -> dict[str, Any]:
        """
        Pause an ad group.
        API: AdGroupService.mutateAdGroups — status: PAUSED
        """
        if self.mock_mode:
            logger.info(f"[MOCK] Google Ads pause ad group: {ad_group_id}")
            return {
                "status": "success",
                "mock": True,
                "ad_group_id": ad_group_id,
                "new_status": "PAUSED",
            }

        client = self._get_client()
        ad_group_service = client.get_service("AdGroupService")

        operation = client.get_type("AdGroupOperation")
        ad_group = operation.update
        ad_group.resource_name = f"customers/{customer_id}/adGroups/{ad_group_id}"
        ad_group.status = client.enums.AdGroupStatusEnum.PAUSED

        field_mask = client.get_type("FieldMask")
        field_mask.paths.append("status")
        operation.update_mask.CopyFrom(field_mask)

        response = ad_group_service.mutate_ad_groups(
            customer_id=customer_id,
            operations=[operation],
        )

        return {
            "status": "success",
            "resource_name": response.results[0].resource_name,
            "new_status": "PAUSED",
        }

    def adjust_target_cpa(
        self,
        customer_id: str,
        campaign_id: str,
        new_target_cpa_usd: float,
    ) -> dict[str, Any]:
        """
        Adjust target CPA bid for a campaign.
        API: CampaignService — target_cpa.target_cpa_micros
        """
        if self.mock_mode:
            logger.info(
                f"[MOCK] Google Ads adjust CPA: campaign={campaign_id}, "
                f"new_target_cpa=${new_target_cpa_usd:.2f}"
            )
            return {
                "status": "success",
                "mock": True,
                "campaign_id": campaign_id,
                "new_target_cpa_usd": new_target_cpa_usd,
            }

        client = self._get_client()
        campaign_service = client.get_service("CampaignService")

        target_cpa_micros = int(new_target_cpa_usd * 1_000_000)

        operation = client.get_type("CampaignOperation")
        campaign = operation.update
        campaign.resource_name = f"customers/{customer_id}/campaigns/{campaign_id}"
        campaign.target_cpa.target_cpa_micros = target_cpa_micros

        field_mask = client.get_type("FieldMask")
        field_mask.paths.append("target_cpa.target_cpa_micros")
        operation.update_mask.CopyFrom(field_mask)

        response = campaign_service.mutate_campaigns(
            customer_id=customer_id,
            operations=[operation],
        )

        return {
            "status": "success",
            "resource_name": response.results[0].resource_name,
            "new_target_cpa_usd": new_target_cpa_usd,
        }

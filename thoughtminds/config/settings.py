"""
ThoughtMinds — Global Configuration
Loaded from environment variables via Pydantic BaseSettings.
"""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional


class DatabaseSettings(BaseSettings):
    url: str = Field(default="sqlite:///./thoughtminds.db", alias="DATABASE_URL")

    model_config = {"env_prefix": "", "extra": "ignore"}


class GoogleAdsSettings(BaseSettings):
    mock_mode: bool = Field(default=True, alias="GOOGLE_ADS_MOCK_MODE")
    client_id: str = Field(default="", alias="GOOGLE_ADS_CLIENT_ID")
    client_secret: str = Field(default="", alias="GOOGLE_ADS_CLIENT_SECRET")
    refresh_token: str = Field(default="", alias="GOOGLE_ADS_REFRESH_TOKEN")
    developer_token: str = Field(default="", alias="GOOGLE_ADS_DEVELOPER_TOKEN")
    login_customer_id: str = Field(default="", alias="GOOGLE_ADS_LOGIN_CUSTOMER_ID")

    model_config = {"env_prefix": "", "extra": "ignore"}


class MetaAdsSettings(BaseSettings):
    mock_mode: bool = Field(default=True, alias="META_ADS_MOCK_MODE")
    access_token: str = Field(default="", alias="META_ADS_ACCESS_TOKEN")
    ad_account_id: str = Field(default="", alias="META_ADS_AD_ACCOUNT_ID")
    app_secret: str = Field(default="", alias="META_ADS_APP_SECRET")

    model_config = {"env_prefix": "", "extra": "ignore"}


class ClaudeSettings(BaseSettings):
    api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    model: str = Field(default="claude-sonnet-4-6", alias="CLAUDE_MODEL")
    max_tokens: int = Field(default=1000, alias="CLAUDE_MAX_TOKENS")
    temperature: float = Field(default=0.0, alias="CLAUDE_TEMPERATURE")

    model_config = {"env_prefix": "", "extra": "ignore"}


class SlackSettings(BaseSettings):
    bot_token: str = Field(default="", alias="SLACK_BOT_TOKEN")
    signing_secret: str = Field(default="", alias="SLACK_SIGNING_SECRET")
    app_token: str = Field(default="", alias="SLACK_APP_TOKEN")

    model_config = {"env_prefix": "", "extra": "ignore"}


class MLflowSettings(BaseSettings):
    tracking_uri: str = Field(default="sqlite:///./mlflow.db", alias="MLFLOW_TRACKING_URI")

    model_config = {"env_prefix": "", "extra": "ignore"}


class SchedulerSettings(BaseSettings):
    poll_interval_ad_platforms_minutes: int = Field(
        default=30, alias="POLL_INTERVAL_AD_PLATFORMS_MINUTES"
    )
    poll_interval_crm_minutes: int = Field(
        default=60, alias="POLL_INTERVAL_CRM_MINUTES"
    )

    model_config = {"env_prefix": "", "extra": "ignore"}


class Settings(BaseSettings):
    """Root settings — aggregates all sub-settings."""

    secret_key: str = Field(default="change-me-in-production", alias="SECRET_KEY")

    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    google_ads: GoogleAdsSettings = Field(default_factory=GoogleAdsSettings)
    meta_ads: MetaAdsSettings = Field(default_factory=MetaAdsSettings)
    claude: ClaudeSettings = Field(default_factory=ClaudeSettings)
    slack: SlackSettings = Field(default_factory=SlackSettings)
    mlflow: MLflowSettings = Field(default_factory=MLflowSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


# Singleton
settings = Settings()

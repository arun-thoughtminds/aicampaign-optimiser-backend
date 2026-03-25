"""
ThoughtMinds — Slack Bot
Sends formatted alerts with interactive buttons, handles events.
"""

import logging
from typing import Optional

from config.settings import settings

logger = logging.getLogger("thoughtminds.slack_bot")


class SlackBot:
    """
    Slack Bolt app for sending campaign alerts with interactive buttons.
    Handles Approve / Reject / Snooze interactions.
    """

    def __init__(self):
        self._app = None
        self._client = None
        self._initialized = False

    def initialize(self):
        """Initialize Slack Bolt app with credentials."""
        token = settings.slack.bot_token
        if not token:
            logger.warning("Slack bot token not configured — running in mock mode")
            self._initialized = False
            return

        try:
            from slack_bolt import App
            from slack_sdk import WebClient

            self._app = App(
                token=token,
                signing_secret=settings.slack.signing_secret,
            )
            self._client = WebClient(token=token)
            self._initialized = True

            # Register interaction handlers
            from slack_bot.handlers import register_handlers
            register_handlers(self._app)

            logger.info("Slack bot initialized successfully")

        except Exception as e:
            logger.error(f"Slack bot initialization failed: {e}")
            self._initialized = False

    def send_alert(
        self,
        channel: str,
        message: str,
        alert_id: int,
        action_type: str = "request_approval",
    ) -> Optional[str]:
        """
        Send a formatted alert message to a Slack channel.

        Args:
            channel: Slack channel ID or name
            message: Formatted alert text
            alert_id: ID for tracking the alert response
            action_type: 'auto_execute' | 'request_approval' | 'escalate'

        Returns:
            Message timestamp (ts) for tracking, or None on failure.
        """
        from slack_bot.message_builder import MessageBuilder
        builder = MessageBuilder()

        if action_type == "auto_execute":
            blocks = builder.build_fyi_message(message)
        elif action_type in ("request_approval", "approval_and_escalate"):
            blocks = builder.build_approval_message(message, alert_id)
        else:
            blocks = builder.build_escalation_message(message, alert_id)

        if not self._initialized:
            logger.info(f"[MOCK] Would send to #{channel}: {message[:100]}...")
            return "mock_ts_" + str(alert_id)

        try:
            response = self._client.chat_postMessage(
                channel=channel,
                blocks=blocks,
                text=message[:300],  # Fallback text
            )
            return response["ts"]

        except Exception as e:
            logger.error(f"Failed to send Slack message: {e}")
            return None

    def send_escalation(
        self,
        channel: str,
        escalation_email: str,
        message: str,
        alert_id: int,
    ):
        """Send alert to both standard channel AND escalation contact."""
        # Send to channel
        self.send_alert(channel, message, alert_id, "escalate")

        # DM escalation contact (if possible)
        if self._initialized and escalation_email:
            try:
                user_response = self._client.users_lookupByEmail(email=escalation_email)
                user_id = user_response["user"]["id"]
                from slack_bot.message_builder import MessageBuilder
                blocks = MessageBuilder().build_escalation_message(message, alert_id)
                self._client.chat_postMessage(
                    channel=user_id,
                    blocks=blocks,
                    text=f"⚠️ ESCALATION: {message[:300]}",
                )
            except Exception as e:
                logger.warning(f"Could not DM escalation contact: {e}")

    @property
    def is_initialized(self) -> bool:
        return self._initialized

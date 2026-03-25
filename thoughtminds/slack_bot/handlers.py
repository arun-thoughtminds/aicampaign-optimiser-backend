"""
ThoughtMinds — Slack Interaction Handlers
Handles Approve / Reject / Snooze button clicks.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from database.connection import SessionLocal
from database.models import AlertHistory, ActionLog

logger = logging.getLogger("thoughtminds.slack_bot.handlers")


def register_handlers(app):
    """Register Slack Bolt action handlers."""

    @app.action("approve_action")
    def handle_approve(ack, body, say):
        ack()
        alert_id = int(body["actions"][0]["value"])
        user = body["user"]["username"]
        logger.info(f"Alert {alert_id} APPROVED by {user}")

        _process_approval(alert_id, user)

        say(f"✅ Action approved by @{user}. Executing now...")

    @app.action("reject_action")
    def handle_reject(ack, body, say, client):
        ack()
        alert_id = int(body["actions"][0]["value"])
        user = body["user"]["username"]
        logger.info(f"Alert {alert_id} REJECTED by {user}")

        # Open modal for rejection reason
        try:
            client.views_open(
                trigger_id=body["trigger_id"],
                view={
                    "type": "modal",
                    "callback_id": f"reject_reason_{alert_id}",
                    "title": {"type": "plain_text", "text": "Rejection Reason"},
                    "submit": {"type": "plain_text", "text": "Submit"},
                    "blocks": [
                        {
                            "type": "input",
                            "block_id": "reason_block",
                            "label": {"type": "plain_text", "text": "Why are you rejecting this recommendation?"},
                            "element": {
                                "type": "plain_text_input",
                                "action_id": "reason_input",
                                "multiline": True,
                                "placeholder": {"type": "plain_text", "text": "Optional: help us improve recommendations"},
                            },
                            "optional": True,
                        }
                    ],
                },
            )
        except Exception as e:
            logger.warning(f"Could not open rejection modal: {e}")
            _process_rejection(alert_id, user, reason=None)
            say(f"❌ Action rejected by @{user}.")

    @app.action("snooze_action")
    def handle_snooze(ack, body, say):
        ack()
        alert_id = int(body["actions"][0]["value"])
        user = body["user"]["username"]
        logger.info(f"Alert {alert_id} SNOOZED by {user}")

        _process_snooze(alert_id, user)

        say(f"⏸️ Alert snoozed for 2 hours by @{user}. Will re-evaluate then.")

    @app.view_submission("reject_reason_.*")
    def handle_rejection_reason(ack, body, view):
        ack()
        callback_id = view["callback_id"]
        alert_id = int(callback_id.split("_")[-1])
        user = body["user"]["username"]

        reason = (
            view["state"]["values"]
            .get("reason_block", {})
            .get("reason_input", {})
            .get("value", "")
        )

        _process_rejection(alert_id, user, reason)


def _process_approval(alert_id: int, user: str):
    """Handle alert approval — update DB and trigger action execution."""
    db = SessionLocal()
    try:
        alert = db.query(AlertHistory).filter(AlertHistory.id == alert_id).first()
        if alert:
            alert.response = "approved"
            alert.response_at = datetime.utcnow()

            # Trigger action execution
            from actions.executor import ActionExecutor
            executor = ActionExecutor(db)
            executor.execute_from_alert(alert, approved_by=user)

            db.commit()
            logger.info(f"Alert {alert_id} approved and action executed")
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to process approval for alert {alert_id}: {e}")
    finally:
        db.close()


def _process_rejection(alert_id: int, user: str, reason: Optional[str] = None):
    """Handle alert rejection — log reason for model feedback."""
    db = SessionLocal()
    try:
        alert = db.query(AlertHistory).filter(AlertHistory.id == alert_id).first()
        if alert:
            alert.response = "rejected"
            alert.response_at = datetime.utcnow()

            # Log rejection in actions_log for model feedback
            action_log = ActionLog(
                client_id=alert.client_id,
                action_type="escalate",
                platform=alert.anomaly_data.get("platform", "unknown") if alert.anomaly_data else "unknown",
                campaign_id=alert.anomaly_data.get("campaign_id", "unknown") if alert.anomaly_data else "unknown",
                amount_usd=0,
                triggered_at=alert.created_at,
                approved_by=None,
                outcome="no_change",
                reject_reason=reason or "No reason provided",
                claude_recommendation_text=alert.claude_message,
            )
            db.add(action_log)

            db.commit()
            logger.info(f"Alert {alert_id} rejected by {user}. Reason: {reason}")
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to process rejection for alert {alert_id}: {e}")
    finally:
        db.close()


def _process_snooze(alert_id: int, user: str):
    """Handle snooze — suppress re-alert for 2 hours."""
    db = SessionLocal()
    try:
        alert = db.query(AlertHistory).filter(AlertHistory.id == alert_id).first()
        if alert:
            alert.response = "snoozed"
            alert.response_at = datetime.utcnow()
            alert.snooze_until = datetime.utcnow() + timedelta(hours=2)
            db.commit()
            logger.info(f"Alert {alert_id} snoozed until {alert.snooze_until}")
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to process snooze for alert {alert_id}: {e}")
    finally:
        db.close()

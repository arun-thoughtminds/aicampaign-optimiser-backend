"""
ThoughtMinds — Slack Message Builder
Constructs Block Kit messages matching PRD §6.5 / §8.2 format.
"""


class MessageBuilder:
    """
    Builds Slack Block Kit messages for:
    - Approval requests (Approve / Reject / Snooze buttons)
    - FYI notifications (auto-executed, no buttons)
    - Escalation messages
    """

    def build_approval_message(self, alert_text: str, alert_id: int) -> list[dict]:
        """Build a Block Kit message with Approve / Reject / Snooze buttons."""
        sections = self._parse_alert_sections(alert_text)

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "🚨 Campaign Alert — Action Required",
                    "emoji": True,
                },
            },
            {"type": "divider"},
        ]

        # Add each section
        for label, content in sections.items():
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{label}*\n{content}",
                },
            })

        blocks.append({"type": "divider"})

        # Action buttons
        blocks.append({
            "type": "actions",
            "block_id": f"alert_actions_{alert_id}",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "✅ Approve", "emoji": True},
                    "style": "primary",
                    "action_id": "approve_action",
                    "value": str(alert_id),
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "❌ Reject", "emoji": True},
                    "style": "danger",
                    "action_id": "reject_action",
                    "value": str(alert_id),
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "⏸️ Snooze 2 Hours", "emoji": True},
                    "action_id": "snooze_action",
                    "value": str(alert_id),
                },
            ],
        })

        return blocks

    def build_fyi_message(self, alert_text: str) -> list[dict]:
        """Build a notification-only message (auto-executed, no buttons)."""
        sections = self._parse_alert_sections(alert_text)

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "ℹ️ Auto-Optimisation Applied",
                    "emoji": True,
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "This action was auto-executed because the amount was within your auto-execute threshold.",
                    }
                ],
            },
            {"type": "divider"},
        ]

        for label, content in sections.items():
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{label}*\n{content}",
                },
            })

        return blocks

    def build_escalation_message(self, alert_text: str, alert_id: int) -> list[dict]:
        """Build an escalation message with urgent styling."""
        sections = self._parse_alert_sections(alert_text)

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "⚠️ ESCALATION — Requires Immediate Attention",
                    "emoji": True,
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "This alert has been escalated due to high impact, low confidence, or business rule conflict.",
                    }
                ],
            },
            {"type": "divider"},
        ]

        for label, content in sections.items():
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{label}*\n{content}",
                },
            })

        blocks.append({"type": "divider"})

        blocks.append({
            "type": "actions",
            "block_id": f"escalation_actions_{alert_id}",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "✅ Approve", "emoji": True},
                    "style": "primary",
                    "action_id": "approve_action",
                    "value": str(alert_id),
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "❌ Reject", "emoji": True},
                    "style": "danger",
                    "action_id": "reject_action",
                    "value": str(alert_id),
                },
            ],
        })

        return blocks

    def _parse_alert_sections(self, text: str) -> dict[str, str]:
        """Parse the structured alert text into sections."""
        sections = {}
        current_label = None
        current_content = []

        for line in text.strip().split("\n"):
            line = line.strip()
            if not line:
                continue

            # Check if this is a section header
            found = False
            for header in ["WHAT IS HAPPENING:", "WHY THIS MATTERS:", "RECOMMENDED ACTION:", "EXPECTED OUTCOME:"]:
                if line.startswith(header):
                    if current_label:
                        sections[current_label] = " ".join(current_content)
                    current_label = header.rstrip(":")
                    content_after = line[len(header):].strip()
                    current_content = [content_after] if content_after else []
                    found = True
                    break

            if not found and current_label:
                current_content.append(line)

        if current_label:
            sections[current_label] = " ".join(current_content)

        return sections

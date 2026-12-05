"""Human approval for risky actions: Slack or Telegram buttons, or the local API."""

from __future__ import annotations

import hashlib
import hmac
import logging
import time

import httpx

log = logging.getLogger("approvals")


def approval_text(action: dict) -> str:
    return (
        f"Remediation needs approval: *{action['runbook']}* on `{action['target']}`\n"
        f"Why: {action['reason']}\nAction #{action['id']} (expires if nobody answers)"
    )


class LogNotifier:
    """Default: approvals are visible at GET /api/approvals and decided via POST."""

    async def request(self, action: dict) -> None:
        log.warning(
            "approval required", extra={"fields": {"action_id": action["id"], "runbook": action["runbook"]}}
        )


class SlackNotifier:
    def __init__(self, token: str, channel: str, client: httpx.AsyncClient | None = None):
        self.token, self.channel = token, channel
        self.client = client or httpx.AsyncClient(timeout=10)

    def payload(self, action: dict) -> dict:
        return {
            "channel": self.channel,
            "text": approval_text(action),
            "blocks": [
                {"type": "section", "text": {"type": "mrkdwn", "text": approval_text(action)}},
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "style": "primary",
                            "action_id": "approve",
                            "value": str(action["id"]),
                            "text": {"type": "plain_text", "text": "Approve"},
                        },
                        {
                            "type": "button",
                            "style": "danger",
                            "action_id": "reject",
                            "value": str(action["id"]),
                            "text": {"type": "plain_text", "text": "Reject"},
                        },
                    ],
                },
            ],
        }

    async def request(self, action: dict) -> None:
        r = await self.client.post(
            "https://slack.com/api/chat.postMessage",
            json=self.payload(action),
            headers={"Authorization": f"Bearer {self.token}"},
        )
        r.raise_for_status()


def verify_slack_signature(
    signing_secret: str,
    timestamp: str,
    body: bytes,
    signature: str,
    now: float | None = None,
    tolerance: int = 300,
) -> bool:
    """https://api.slack.com/authentication/verifying-requests-from-slack"""
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        if abs((now or time.time()) - int(timestamp)) > tolerance:
            return False
    except ValueError:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, client: httpx.AsyncClient | None = None):
        self.token, self.chat_id = token, chat_id
        self.client = client or httpx.AsyncClient(timeout=10)

    def payload(self, action: dict) -> dict:
        return {
            "chat_id": self.chat_id,
            "text": approval_text(action).replace("*", "").replace("`", ""),
            "reply_markup": {
                "inline_keyboard": [
                    [
                        {"text": "Approve", "callback_data": f"approve:{action['id']}"},
                        {"text": "Reject", "callback_data": f"reject:{action['id']}"},
                    ]
                ]
            },
        }

    async def request(self, action: dict) -> None:
        r = await self.client.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage", json=self.payload(action)
        )
        r.raise_for_status()


def parse_decision(value: str) -> tuple[str, int] | None:
    """'approve:12' -> ('approve', 12)."""
    try:
        verb, ident = value.split(":", 1)
        if verb in ("approve", "reject"):
            return verb, int(ident)
    except ValueError:
        pass
    return None

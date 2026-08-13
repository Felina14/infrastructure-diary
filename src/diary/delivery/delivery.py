"""Delivery: SES email + Slack webhook, behind one sink interface.

LocalDelivery prints/collects for offline runs and tests. Slack uses urllib so
there is no third-party dependency to bundle.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Optional, Protocol

from ..models import Entry


class DeliverySink(Protocol):
    def deliver(self, entry: Entry) -> None: ...


def _format_email(entry: Entry) -> tuple[str, str]:
    subject = f"Your account's diary — {entry.date}"
    lead = "A quiet one." if entry.quiet else "Here's what mattered."
    body = f"{entry.date}\n\n{entry.body}\n\n— {lead}\n"
    return subject, body


class LocalDelivery:
    def __init__(self) -> None:
        self.sent: list[Entry] = []

    def deliver(self, entry: Entry) -> None:
        self.sent.append(entry)
        subject, body = _format_email(entry)
        print("=" * 60)
        print(subject)
        print("-" * 60)
        print(body)
        print("=" * 60)


class SesSlackDelivery:
    def __init__(
        self,
        ses_client: Any = None,
        sender: Optional[str] = None,
        recipient: Optional[str] = None,
        slack_webhook: Optional[str] = None,
    ):
        self._ses = ses_client
        self.sender = sender or os.environ.get("DIARY_SENDER", "")
        self.recipient = recipient or os.environ.get("DIARY_RECIPIENT", "")
        self.slack_webhook = slack_webhook or os.environ.get("SLACK_WEBHOOK_URL", "")

    def deliver(self, entry: Entry) -> None:
        subject, body = _format_email(entry)
        if self.sender and self.recipient:
            self._send_email(subject, body)
        if self.slack_webhook:
            self._post_slack(entry)

    def _send_email(self, subject: str, body: str) -> None:
        ses = self._ses
        if ses is None:
            from ..aws import client

            ses = client("ses")
        ses.send_email(
            Source=self.sender,
            Destination={"ToAddresses": [self.recipient]},
            Message={
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": body}},
            },
        )

    def _post_slack(self, entry: Entry) -> None:
        header = f":notebook: *{entry.date}*"
        text = f"{header}\n{entry.body}"
        data = json.dumps({"text": text}).encode("utf-8")
        req = urllib.request.Request(
            self.slack_webhook, data=data, headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=10)  # noqa: S310 (trusted webhook URL)


def build_delivery() -> DeliverySink:
    if os.environ.get("DIARY_SENDER") or os.environ.get("SLACK_WEBHOOK_URL"):
        return SesSlackDelivery()
    return LocalDelivery()

"""Notifications: a JSON webhook (Discord, Slack and most chat tools accept it) and/or e-mail over SMTP."""

from __future__ import annotations

import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import httpx


@dataclass(frozen=True)
class Alert:
    title: str
    url: str
    message: str


class Notifier(Protocol):
    def send(self, alert: Alert) -> None: ...


class WebhookNotifier:
    def __init__(self, url: str) -> None:
        self.url = url

    def send(self, alert: Alert) -> None:
        text = f"**{alert.title}**\n{alert.message}\n{alert.url}"
        # "content" is Discord's field, "text" is Slack's; sending both works for either.
        httpx.post(self.url, json={"content": text, "text": text}, timeout=10).raise_for_status()


class EmailNotifier:
    def __init__(self, host: str, port: int, user: str, password: str, to: str) -> None:
        self.host, self.port, self.user, self.password, self.to = host, port, user, password, to

    def send(self, alert: Alert) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"Fiyat uyarısı: {alert.title}"
        msg["From"] = self.user
        msg["To"] = self.to
        msg.set_content(f"{alert.message}\n\n{alert.url}")
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(self.user, self.password)
            smtp.send_message(msg)


def from_env(env: dict[str, str] | None = None) -> list[Notifier]:
    env = dict(os.environ) if env is None else env
    out: list[Notifier] = []
    if url := env.get("PRICEWATCH_WEBHOOK_URL"):
        out.append(WebhookNotifier(url))
    if env.get("PRICEWATCH_SMTP_HOST") and env.get("PRICEWATCH_EMAIL_TO"):
        out.append(
            EmailNotifier(
                env["PRICEWATCH_SMTP_HOST"],
                int(env.get("PRICEWATCH_SMTP_PORT", "587")),
                env.get("PRICEWATCH_SMTP_USER", ""),
                env.get("PRICEWATCH_SMTP_PASSWORD", ""),
                env["PRICEWATCH_EMAIL_TO"],
            )
        )
    return out

"""Optional lead alerts. Each provider fails independently and is a no-op when unset."""
from __future__ import annotations

import asyncio
import os
import smtplib
from email.message import EmailMessage
from urllib.parse import quote

import httpx

from src.models import WarmLead


async def dispatch_alerts(leads: list[WarmLead]) -> int:
    if not leads: return 0
    summary = "IntentScout: " + str(len(leads)) + " new warm lead(s)\n" + "\n".join(f"{x.name} ({x.warmth_score}): {x.profile_url}" for x in leads[:8])
    sent = 0
    async with httpx.AsyncClient(timeout=12) as client:
        recipients = [x.strip() for x in os.getenv("WHATSAPP_RECIPIENTS", "").split(",") if x.strip()]
        keys = [x.strip() for x in os.getenv("CALLMEBOT_API_KEYS", "").split(",") if x.strip()]
        for phone, key in zip(recipients, keys):
            try:
                r = await client.get("https://api.callmebot.com/whatsapp.php", params={"phone": phone, "text": summary, "apikey": key}); r.raise_for_status(); sent += 1
            except httpx.HTTPError: pass
        token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
        if token and chat:
            try:
                r = await client.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat, "text": summary}); r.raise_for_status(); sent += 1
            except httpx.HTTPError: pass
        webhook = os.getenv("DISCORD_WEBHOOK_URL")
        if webhook:
            try:
                r = await client.post(webhook, json={"content": summary[:1900]}); r.raise_for_status(); sent += 1
            except httpx.HTTPError: pass
    host, user = os.getenv("SMTP_HOST"), os.getenv("SMTP_USER"); target = os.getenv("SMTP_TO")
    if host and user and target:
        try:
            message = EmailMessage(); message["Subject"] = "IntentScout warm leads"; message["From"] = user; message["To"] = target; message.set_content(summary)
            with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465")), timeout=10) as server:
                server.login(user, os.getenv("SMTP_PASSWORD", "")); server.send_message(message)
            sent += 1
        except (OSError, smtplib.SMTPException): pass
    return sent


def whatsapp_link(phone: str, lead: WarmLead) -> str:
    return f"https://wa.me/{''.join(c for c in phone if c.isdigit())}?text={quote(f'{lead.name}: {lead.warmth_score}/100 — {lead.profile_url}') }"

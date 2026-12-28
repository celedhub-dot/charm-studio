"""The saved chats: one chat with its messages, WhatsApp's 24-hour window, and which number a message goes out from."""
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict

import asyncpg
from fastapi import HTTPException

from core import ORDER_SELECT, SETTINGS, WA_ALL, db, row_dict
from logins import permitted
from whatsapp import is_group_chat


REPLY_WINDOW = 24 * 3600  # WhatsApp only allows free-form replies within 24h of the customer's last message


def conversation_public(r: asyncpg.Record) -> Dict[str, Any]:
    d = row_dict(r)
    last_in = r["window_inbound_at"]  # only messages that reached WhatsApp's API open the reply window
    closes = last_in.timestamp() + REPLY_WINDOW if last_in else None
    d["window_open"] = bool(closes and closes > time.time())
    d["window_closes_at"] = datetime.fromtimestamp(closes, timezone.utc).isoformat() if closes else None
    return d


async def _thread(label: str, phone: str) -> Dict[str, Any]:
    contact = await db().fetchrow(
        "SELECT c.*, EXISTS (SELECT 1 FROM saved_contacts s WHERE s.phone = c.customer_phone) AS saved_contact, 0 AS order_count FROM wa_contacts c WHERE number_label = $1 AND customer_phone = $2", label, phone
    )
    if not contact:
        raise HTTPException(404, "No chat with this customer on that number yet.")
    messages = await db().fetch(
        "SELECT * FROM (SELECT * FROM wa_messages WHERE number_label = $1 AND customer_phone = $2 "
        "ORDER BY created_at DESC LIMIT 300) t ORDER BY created_at ASC",
        label, phone,
    )
    orders = await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE customer_phone = $1 ORDER BY created_at DESC LIMIT 50", phone
    )
    stats = await db().fetchrow(
        """SELECT min(created_at) AS first_message_at, count(*) AS messages,
                  count(*) FILTER (WHERE direction = 'in') AS from_customer,
                  count(*) FILTER (WHERE media_id <> '' AND (media_mime LIKE 'image/%' OR media_mime LIKE 'video/%')) AS photos,
                  count(*) FILTER (WHERE media_id <> '' AND NOT (media_mime LIKE 'image/%' OR media_mime LIKE 'video/%')) AS files
           FROM wa_messages WHERE number_label = $1 AND customer_phone = $2""",
        label, phone,
    )
    cfg = next((c for c in WA_ALL if c["logical_id"] == label), None)
    out_messages = [row_dict(m) for m in messages]
    senders = sorted({m.get("sender") for m in out_messages if m.get("sender")})
    if senders:  # group chat: show a saved contact's name instead of the number
        names = {r["phone"]: r["name"] for r in await db().fetch(
            "SELECT phone, name FROM saved_contacts WHERE phone = ANY($1::text[]) AND name <> ''", senders)}
        for m in out_messages:
            sender = m.get("sender") or ""
            # a saved contact's name for a number; a name copied from the phone (WhatsApp Web) is shown as it is
            m["sender_name"] = names.get(sender, "") if sender.isdigit() else sender
    return {
        "stats": row_dict(stats),
        "contact": conversation_public(contact),
        "messages": out_messages,
        "orders": [row_dict(o) for o in orders] if permitted("orders") and not is_group_chat(phone) else [],
        "pending_orders": contact["pending_details"] if permitted("orders") and not is_group_chat(phone) else [],
        "number": {
            "label": label,
            "exists": bool(cfg),
            "can_send": bool(cfg and cfg["active"] and cfg["token"]),
            "bot_mode": cfg.get("bot_mode") if cfg else None,
            "provider": cfg.get("provider") if cfg else None,
            "late_reply": late_reply_template_name(),
        },
    }


async def reply_window_open(cfg: Dict[str, Any], to: str) -> bool:
    last_in = await db().fetchval(
        "SELECT window_inbound_at FROM wa_contacts WHERE number_label = $1 AND customer_phone = $2", cfg["logical_id"], to
    )
    return bool(last_in and last_in.timestamp() + REPLY_WINDOW >= time.time())


async def ensure_reply_window(cfg: Dict[str, Any], to: str) -> None:
    if not await reply_window_open(cfg, to):
        raise HTTPException(
            409,
            "WhatsApp only allows typed replies within 24 hours of the customer's last message. "
            "This customer hasn't messaged in the last 24 hours, so send an approved template instead.",
        )


def sending_number(label: str) -> Dict[str, Any]:
    cfg = next((c for c in WA_ALL if c["logical_id"] == label), None)
    if not cfg or not cfg["active"] or not cfg["token"]:
        raise HTTPException(400, f"'{label}' isn't an active WhatsApp number in Settings.")
    return cfg


def clean_recipient(to: str) -> str:
    if is_group_chat((to or "").strip()):
        raise HTTPException(400, "Group chats are read-only here. Reply to the group from the WhatsApp app.")
    to = re.sub(r"\D", "", to or "")
    if not 8 <= len(to) <= 15:
        raise HTTPException(400, "Enter the customer's number with country code, e.g. 919876543210.")
    return to


def late_reply_template_name() -> str:
    """The late-reply template's name, if it's chosen and one of its blanks holds the staff's message."""
    t = SETTINGS.get("templates", {})
    ref = t.get("late_reply") or {}
    m = (t.get("maps") or {}).get(f"{ref.get('name')}|{ref.get('language')}") or {}
    return ref.get("name", "") if ref.get("name") and "{message}" in (m.get("header") or []) + (m.get("body") or []) else ""

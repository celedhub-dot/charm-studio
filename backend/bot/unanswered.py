"""What a customer sent and the bot can't read or leaves without an answer goes to the team: a voice note, a photo that isn't an
order screenshot, a link. Owner (31 Dec 2026): the chat is only marked, the customer gets no message for it."""
import re
from datetime import datetime

from core import db, log
from whatsapp import bot_stays_out
from bot.words import _acknowledgment
from bot.team import mark_for_team
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import FORM_PHOTO_NOTE
from bot.payment import PAYMENT_WAITS
from bot.first_answers import staff_in_chat

UNHEARD = {"audio": "Voice note in the chat, please listen", "video": "Video in the chat, please look",
           "document": "File in the chat, please open"}
LINK_RE = re.compile(r"\b(?:https?://|www\.)\S+", re.I)
SHARED_RE = re.compile(r"check out th(?:is|e) (?:product|item)", re.I)  # the app's own words with a shared product


async def mark_unheard(label: str, customer: str, kind: str) -> None:
    """A voice note, or a video or file without words: the bot can't know what it says."""
    if not await staff_in_chat(label, customer):
        await mark_for_team(label, customer, UNHEARD[kind])


async def mark_unanswered(label: str, customer: str, since: datetime, started: datetime, text: str) -> None:
    """After the bot looked at `text`, the customer's messages since `since` (it began at `started`): when it sent nothing and a
    photo or a link is among them, the team looks at it."""
    try:
        rows = await db().fetch(
            "SELECT direction, status, kind, body, ai_note, media_name, created_at FROM wa_messages WHERE number_label=$1 "
            "AND customer_phone=$2 AND created_at >= $3 ORDER BY created_at, seq", label, customer, since)
        if any(r["direction"] == "out" and r["status"] != "failed" and r["created_at"] >= started for r in rows):
            return  # answered
        # only what the bot looked at: a message that came in the meantime has its own turn
        photos = [r for r in rows if r["direction"] == "in" and r["kind"] == "image" and r["ai_note"] and r["ai_note"] != FORM_PHOTO_NOTE
                  and not r["ai_note"].startswith(SCREENSHOT_NOTE)]
        if photos and await _photo_used(label, customer, started):
            photos = []
        said = [r for r in rows if r["direction"] == "in" and r["kind"] in ("text", "image", "video", "document")
                and (r["body"] or "").strip() and r["body"].strip() in text and r["body"] != r["media_name"]]
        found = [name for name, there in (
            ("photos" if len(photos) > 1 else "photo", photos), ("video", [r for r in said if r["kind"] == "video"]),
            ("file", [r for r in said if r["kind"] == "document"]), ("link", [r for r in said if LINK_RE.search(r["body"])])) if there]
        if not found or await bot_stays_out(customer) or await staff_in_chat(label, customer):
            return
        words = [" ".join(LINK_RE.sub("", r["body"]).split()) for r in said if not SHARED_RE.search(r["body"])]
        words = " / ".join(w for w in words if w and not _acknowledgment.fullmatch(w))[:300]
        note = " and ".join(found).capitalize() + " in the chat" + (f": {words}" if words else "")
        await mark_for_team(label, customer, note)
    except Exception:  # noqa: BLE001  (the message itself is handled already)
        log.exception("Could not mark an unanswered message for the team")


async def _photo_used(label: str, customer: str, started: datetime) -> bool:
    """The bot just kept the photo as the logo of the order it is collecting, or it is a payment screenshot."""
    return bool(await db().fetchval(
        "SELECT EXISTS (SELECT 1 FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2 "
        "AND fields->>'charm' LIKE 'logo: sent%' AND updated_at > $3::timestamptz - interval '2 seconds') "
        f"OR EXISTS (SELECT 1 FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 AND {PAYMENT_WAITS})",
        label, customer, started))

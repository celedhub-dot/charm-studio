"""Reading the order details out of a whole chat with AI, some time after the last message."""
import json
import os
import re
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

import box_names
from core import active_numbers, db, log, now_utc
from order_ids import bad_od_id, detect_ids, id_core, ids_match, norm_id, shop_today
from ai import ai_ready, claude_text, parse_orders, whole_answer
from whatsapp import is_group_chat, is_saved_contact
from pieces import capitalize_engraving_name
from bot.details import fill_late_details
from bot.screenshots import read_new_screenshots, save_extracted_order, without_buyer
from bot.which_order import settle_order_id


CHAT_EXTRACT_SYSTEM = (
    "You read WhatsApp messages that one customer sent to a shop selling customised charms. "
    "Return ONLY a JSON array with one object per distinct order, keys order_id (the marketplace order or "
    "sub-order ID exactly as written), product_name (the name to print on the product; a numbered list of pieces is ONE order: "
    "'Asha | Ravi'; with two sides each: 'Front: A, Back: B | Front: A, Back: C', ' / ' for a new line on a side), colour, charm (as written, e.g. a charm number), quantity, notes, "
    "order_date (the date the order was placed on Meesho/Flipkart as YYYY-MM-DD, only if the customer says it; "
    "relative dates like 'kal'/'yesterday' use the 'Today' line). "
    "Use empty strings for unknown fields. Keep incomplete orders even when the order ID is missing. Merge corrections for the same order. If there are no order details, return []. No prose. "
    "Lines starting 'Shop staff said:' are the shop's own messages, not the customer's: use them only to understand the "
    "customer's answers (the shop asked for the name, so the customer's next line is the name; the shop asked 'charm 22, "
    "right?' and the customer said yes, so the charm is 22). Never take a detail from a shop line alone. "
    "A combo of different items is ONE order: give each item its own name and charm, labelled by item: product_name "
    "'Wallet: Asha | Keychain: Ravi', charm 'Wallet: 5 | Keychain: 3' ('Wallet pe Asha' then '5' = the wallet's charm; "
    "'billa' means the keychain). One name for 'all products' goes on every item. Keep digits that are part of a name "
    "('100NU Arti' is a name, not a charm). Different names in one box of pencils: the number of pencils after each name, "
    "'Asha (5 pencils) | Ravi (5 pencils)'; '10 pencils' alone is one box, never the quantity."
)
STAFF_ACTIVE_HOURS = 6  # a staff reply this recent means staff are handling the chat
STAFF_HOLD_MIN = int(os.environ.get("BOT_STAFF_HOLD_MINUTES", "15"))  # the bot stays quiet this long after a staff reply
READ_DEBOUNCE_S = float(os.environ.get("READ_DEBOUNCE_SECONDS", "20"))
# Ask-questions bot: wait this long after the customer's last message, then read everything they sent together
# (customers often split the details over several quick messages). 10 s: owner, 24 Dec 2026 (was 20). 0 = reply to
# each message straight away.
BOT_WAIT_S = float(os.environ.get("BOT_REPLY_WAIT_SECONDS", "10"))
READ_POLL_S = min(2.0, max(0.25, min(READ_DEBOUNCE_S, BOT_WAIT_S or READ_DEBOUNCE_S) / 2))  # how often the worker checks
LOOK_S = 15.0  # with nothing waiting, the database is asked only this often: each question is data that Render counts
_look = {"at": 0.0}  # when the worker asks the database next (time.monotonic)
READ_MAX_ATTEMPTS = 3
READ_RETRY_S = 120


async def _saved_lists(label: str, customer: str) -> str:
    """The customer's saved orders with several names, for the AI: names that came later belong to that list."""
    rows = await db().fetch(
        "SELECT order_id, product_name, charm FROM orders WHERE channel=$1 AND customer_phone=$2 AND product_name LIKE '%|%' "
        "AND created_at > now() - interval '30 days' ORDER BY created_at DESC LIMIT 3", label, customer)
    return "" if not rows else (
        "Saved already: " + json.dumps([dict(r) for r in rows], ensure_ascii=False) + "\nWhen the messages give more names for one of "
        "these, return that order with its WHOLE list: the saved names in their order, then the new ones ('-' for a piece whose name "
        "isn't given yet), and a charm per name. Don't return a saved order the messages say nothing about.\n")


async def _with_its_id(customer: str, found: List[Dict[str, str]], last: str) -> List[Dict[str, str]]:
    """The details of one order, and one Order ID without details (staff typed it, or it came on its own): one order."""
    has = lambda r: r.get("product_name") or r.get("charm")  # noqa: E731
    if len(found) != 2 or bool(has(found[0])) == bool(has(found[1])) or re.search(r"\b(?:new|another|second)\s+order\b", last, re.I):
        return found
    details, bare = sorted(found, key=lambda r: not has(r))
    if details.get("order_id") or not bare.get("order_id") or await db().fetchval(
            "SELECT 1 FROM orders WHERE customer_phone=$1 AND product_name <> '' AND "
            "regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','') = $2 LIMIT 1",
            customer, norm_id(bare["order_id"])):
        return found
    return [{**bare, **{k: v for k, v in details.items() if v}}]


async def read_order_details(label: str, customer: str, days: int = 3, limit: int = 20, in_progress: bool = False) -> Dict[str, Any]:
    if is_group_chat(customer):
        return {"orders": [], "used_ai": False, "group": True}  # group chats are never read
    if await is_saved_contact(customer):
        return {"orders": [], "used_ai": False, "saved_contact": True}  # saved contacts' chats are never read
    """Read the customer's recent messages and save any orders found (AI if configured, else order-ID patterns)."""
    cfg = next((c for c in active_numbers() if c["logical_id"] == label), None)
    if cfg:
        try:
            await read_new_screenshots(cfg, label, customer, now_utc() - timedelta(days=days))
        except Exception:  # noqa: BLE001
            log.exception("Screenshot reading failed for %s", customer)
    # Include every new inbound message plus recent context for corrections.
    rows = await db().fetch(
        """WITH recent AS (
             SELECT id FROM wa_messages WHERE number_label=$1 AND customer_phone=$2
               AND direction='in' AND (body<>'' OR ai_note LIKE '\U0001F4F7%') AND created_at > now() - make_interval(days => $3)
             ORDER BY created_at DESC LIMIT $4
           )
           SELECT concat_ws(chr(10), NULLIF(m.body,''), CASE WHEN m.ai_note LIKE '\U0001F4F7%' THEN m.ai_note END) AS body,
                  m.created_at,c.pending_details FROM wa_messages m JOIN wa_contacts c
             ON (c.number_label,c.customer_phone)=(m.number_label,m.customer_phone)
           WHERE m.number_label=$1 AND m.customer_phone=$2 AND m.direction='in' AND (m.body<>'' OR m.ai_note LIKE '\U0001F4F7%')
             AND (m.id IN (SELECT id FROM recent) OR m.created_at >=
                  coalesce(c.details_read_at,now() - make_interval(days => $3)))
           ORDER BY m.created_at,m.id""", label, customer, days, limit)
    lines = [(r["created_at"], r["body"]) for r in rows]
    if rows:  # the shop staff's messages in between: what they asked tells what the customer's answers are
        staff = await db().fetch(
            "SELECT body, created_at FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
            "AND source IN ('staff','phone_app') AND body<>'' AND created_at >= $3::timestamptz - interval '2 hours' AND created_at <= $4::timestamptz "
            "ORDER BY created_at, id", label, customer, rows[0]["created_at"], rows[-1]["created_at"])
        lines += [(s["created_at"], "Shop staff said: " + " ".join(s["body"].split())[:4096]) for s in staff]
        lines.sort(key=lambda x: x[0])
    transcript = without_buyer("\n".join(body for _, body in lines))
    if rows and rows[0]["pending_details"]:
        transcript = "Previously collected incomplete orders: " + json.dumps(rows[0]["pending_details"], ensure_ascii=False) + "\n" + transcript
    if not transcript.strip():
        return {"orders": [], "used_ai": False}
    found: List[Dict[str, str]] = []
    used_ai = False
    if ai_ready():
        try:
            found = parse_orders(whole_answer(await claude_text(
                CHAT_EXTRACT_SYSTEM, f"Today: {shop_today().isoformat()}\n{await _saved_lists(label, customer)}\n{transcript}", max_tokens=8000,
                effort="medium")))
            used_ai = True
        except Exception:  # noqa: BLE001
            log.exception("AI order reading failed; falling back to order-ID patterns")
    for oid in detect_ids(transcript):  # catch IDs the AI missed (or when no AI is configured)
        if not any(r.get("order_id") and ids_match(oid, r["order_id"]) for r in found):
            found.append({"order_id": oid, "product_name": "", "colour": "", "charm": "", "quantity": "", "notes": ""})
    found = await _with_its_id(customer, found, rows[-1]["body"] if rows else "")
    if len(found) == 1 and not found[0].get("order_id") and not re.search(r"\b(?:new|another|second)\s+order\b", rows[-1]["body"], re.I):
        updated = await fill_late_details(label, customer, found[0])
        if updated:
            found[0]["order_id"] = updated["order_id"]
    for row in found:
        if row.get("product_name"):
            row["product_name"] = capitalize_engraving_name(box_names.tidy_all(row["product_name"]))
        if len(id_core(row.get("order_id") or "")) > 20:
            row["order_id"] = ""  # a typing slip: the details wait for the right ID
        if row.get("order_id") and not bad_od_id(row["order_id"]):
            row["order_id"] = await settle_order_id(label, customer, row["order_id"])
        if in_progress and not (row.get("product_name") and row.get("charm")):
            row["source"] = "pending"  # something is still missing: the bot carries on with this order
    saved = [o for o in [await save_extracted_order(label, customer, r) for r in found] if o]
    if used_ai and rows:
        await db().execute(
            "UPDATE wa_contacts SET pending_details = $3, details_read_at = $4 "
            "WHERE number_label = $1 AND customer_phone = $2 AND (details_read_at IS NULL OR details_read_at <= $4)",
            label, customer, [r for r in found if not r.get("order_id")], rows[-1]["created_at"])
    return {"orders": saved, "used_ai": used_ai}


async def staff_handling(label: str, customer: str) -> bool:
    """Staff are looking after this chat: the bot is paused in it, or staff replied in the last few hours."""
    return bool(await db().fetchval(
        "SELECT coalesce((SELECT bot_paused_at IS NOT NULL FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2), false) "
        "OR EXISTS (SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
        "AND source IN ('staff','phone_app') AND created_at > now() - make_interval(hours => $3))",
        label, customer, STAFF_ACTIVE_HOURS))


async def schedule_read(label: str, customer: str) -> None:
    """Read the chat's order details after a quiet period, so a burst of messages triggers one read.

    The due time lives on the chat row, so reads that are waiting when the server restarts (every deploy)
    still happen: the worker below picks them up when the app comes back."""
    await db().execute(
        "UPDATE wa_contacts SET read_due_at = now() + make_interval(secs => $3), read_attempts = 0 "
        "WHERE number_label = $1 AND customer_phone = $2",
        label, customer, READ_DEBOUNCE_S,
    )
    look_in(READ_DEBOUNCE_S)


def look_in(seconds: float) -> None:
    """Something is due then: the worker asks the database no later than that."""
    _look["at"] = min(_look["at"], time.monotonic() + seconds)


async def next_due() -> Optional[float]:
    """Seconds until the next read or bot reply is due (0 or less: now), None when nothing waits."""
    return await db().fetchval(
        "SELECT extract(epoch FROM LEAST((SELECT min(bot_due_at) FROM wa_contacts), (SELECT min(read_due_at) FROM wa_contacts)) - now())::float8")


async def run_due_reads() -> int:
    """Read every chat whose quiet period is over. Returns how many were read."""
    rows = await db().fetch(
        "SELECT number_label, customer_phone, read_due_at, read_attempts FROM wa_contacts "
        "WHERE read_due_at <= now() ORDER BY read_due_at LIMIT 20"
    )
    done = 0
    for r in rows:
        # Claim it: only if nobody else did and no newer message pushed the time back.
        claimed = await db().fetchval(
            "UPDATE wa_contacts SET read_due_at = NULL WHERE number_label = $1 AND customer_phone = $2 "
            "AND read_due_at = $3 RETURNING 1",
            r["number_label"], r["customer_phone"], r["read_due_at"],
        )
        if not claimed:
            continue
        try:
            await read_order_details(r["number_label"], r["customer_phone"])
            done += 1
        except Exception:  # noqa: BLE001
            attempts = r["read_attempts"] + 1
            log.exception("Reading order details failed for %s (attempt %d)", r["customer_phone"], attempts)
            if attempts < READ_MAX_ATTEMPTS:
                await db().execute(
                    "UPDATE wa_contacts SET read_due_at = now() + make_interval(secs => $3), read_attempts = $4 "
                    "WHERE number_label = $1 AND customer_phone = $2 AND read_due_at IS NULL",
                    r["number_label"], r["customer_phone"], READ_RETRY_S, attempts,
                )
                look_in(READ_RETRY_S)
    return done

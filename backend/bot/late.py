"""A message that arrives long after the customer sent it: while our server is off WhatsApp keeps the messages, and then brings them
one by one, some of them a day later (31 Dec 2026). The bot doesn't answer the same order again for each of them, and an old message
never changes what the customer said after it."""
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, FrozenSet, List, Tuple

import query_form
from core import PARTIAL_SOURCES, db, now_utc, said_before
from order_ids import SHOP_UTC_OFFSET, detect_ids, ids_match
from bot.details import gives_details
from bot.first_answers import staff_in_chat
from bot.menu import menu_choice, query_choice
from bot.screenshots import SCREENSHOT_NOTE, read_photo
from bot.team import mark_for_team
from bot.words import GREETING_RE, _acknowledgment


LATE_S = 600  # sent longer ago than this
# words that tell the team nothing new about an order
_PLAIN = set("a an and the is it its this that my me i we you your to for of on in with at please pls plz kindly sir madam ji hai h ho ka ki ke ko "
             "me mein mai main par pe se aur ya ye yeh yh woh bhi name naam names charm charms colour color colours quantity qty order id no "
             "number photo photos form want make print write product item customer".split())


async def chat_went_on(label: str, customer: str, at: datetime) -> bool:
    """Sent at `at`, a while ago, and we have written to the customer since: the chat went on without this message."""
    return (now_utc() - at).total_seconds() > LATE_S and bool(await db().fetchval(
        "SELECT EXISTS (SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
        "AND status <> 'failed' AND created_at > $3)", label, customer, at))


async def payment_was_asked(label: str, customer: str, at: datetime) -> bool:
    """We had sent the payment QR before the customer sent this photo: only then can it be the payment screenshot."""
    return bool(await db().fetchval(
        "SELECT EXISTS (SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
        "AND media_name='payment-qr.jpg' AND created_at < $3)", label, customer, at))


def nothing_new(text: str, known: List[str]) -> bool:
    """Everything this message says is in the order already, or in what the customer wrote after it."""
    said = {w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in _PLAIN}
    words = {w for k in known for w in re.findall(r"[^\W_]+", (k or "").casefold())}
    joined = " ".join(re.sub(r"[\W_]+", "", (k or "").casefold()) for k in known)  # "B.R." is "BR"
    return all(w in words or (not w.isdigit() and w in joined) for w in said)


async def _for_team(label: str, customer: str, at: datetime, what: str) -> None:
    if not await staff_in_chat(label, customer):
        sent = at.astimezone(timezone(SHOP_UTC_OFFSET))
        await mark_for_team(label, customer, f"Arrived late (sent {sent.day} {sent:%b}, {sent:%I:%M %p}): " + " ".join(what.split())[:240])


def what_to_do(said: str, kind: str, note: str, at: datetime, rows: List[Any], newer: List[str]) -> Tuple[str, str]:
    """("bot", ""): the bot answers it like any other. ("team", words): the customer is told nothing, the team sees these words.
    ("", ""): nothing to do. rows: the customer's orders. newer: what they wrote after this message. note: what was read in the photo."""
    if said and (GREETING_RE.fullmatch(said) or _acknowledgment.fullmatch(said) or menu_choice(said) or query_choice(said)):
        return "", ""  # "Hi", "ok", a tap in a menu: answered long ago
    if query_form.read_text(said):
        return "bot", ""  # a filled Query form goes to the team by its own rule
    full = [r for r in rows if r["product_name"] and r["source"] not in PARTIAL_SOURCES]
    saved_since = any(r["created_at"] >= at for r in full)
    order_page = note.startswith(SCREENSHOT_NOTE)
    ids = detect_ids(said) + (re.findall(r"Order ID ((?:OD)?\d+)", note) if order_page else [])
    another = [i for i in ids if not any(ids_match(i, r["order_id"]) for r in rows)]  # the Order ID of an order that isn't saved yet
    if not saved_since and (another or not full or not any(b.startswith("Order form") or gives_details(b) for b in newer)):
        return ("bot", "") if kind != "image" or said or order_page else ("team", "photo")
    if said.startswith("Order form") and not another and any(b.startswith("Order form") for b in newer):
        return "", ""  # they filled the form again after this one
    known = newer + [str(r[k] or "") for r in rows for k in ("order_id", "product_name", "charm", "colour", "caption", "notes", "quantity")]
    if another or said and not nothing_new(said, known):
        return "team", said or f"Order ID {another[0]}"
    if kind == "image" and not order_page:
        return "team", f"photo: {said}" if said else "photo"
    return "", ""


async def late_message(cfg: Dict[str, Any], label: str, customer: str, message_id: str, at: datetime, kind: str, text: str) -> bool:
    """A message the chat went on without. True: it is dealt with, the bot says nothing. False: the bot still needs it (an Order ID, a
    name or a question while no order is saved) and answers it like any other.
    Once the order is saved the message changes nothing in it: what it says that the order doesn't have is marked for the team."""
    rows = await db().fetch(
        "SELECT order_id, product_name, charm, colour, caption, notes, quantity, source, created_at FROM orders "
        "WHERE channel=$1 AND customer_phone=$2 AND created_at > now() - interval '30 days'", label, customer)
    newer = [r["body"] for r in await db().fetch(
        "SELECT body FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='in' AND body <> '' AND created_at > $3",
        label, customer, at)]
    note = ""
    if kind == "image":
        photo = await db().fetchrow("SELECT id, media_id, ai_note FROM wa_messages WHERE wa_message_id=$1", message_id)
        if photo and photo["media_id"]:
            note = photo["ai_note"] or await read_photo(cfg, label, customer, photo)
    who, words = what_to_do("" if text.strip() == "[photo]" else text.strip(), kind, note, at, rows, newer)
    if who == "team":
        await _for_team(label, customer, at, words)
    return who != "bot"


async def _answers_since(label: str, customer: str, since: datetime) -> FrozenSet[str]:
    """The lines the bot has sent since, when it looks at late messages only. Empty when the customer wrote after our last message: then
    an answer is an answer, also when it is the same one."""
    if (now_utc() - since).total_seconds() <= LATE_S:
        return frozenset()
    rows = await db().fetch(
        "SELECT body, source FROM wa_messages m WHERE number_label=$1 AND customer_phone=$2 AND direction='out' AND status <> 'failed' "
        "AND created_at > $3 AND NOT EXISTS (SELECT 1 FROM wa_messages n WHERE n.number_label=$1 AND n.customer_phone=$2 "
        "AND n.direction='in' AND n.created_at > (SELECT max(o.created_at) FROM wa_messages o WHERE o.number_label=$1 "
        "AND o.customer_phone=$2 AND o.direction='out'))", label, customer, since)
    return frozenset(x.strip() for r in rows if r["source"] == "bot" for x in (r["body"] or "").splitlines() if x.strip())


@asynccontextmanager
async def no_repeats(label: str, customer: str, since: datetime):
    """While the bot answers late messages it doesn't send a text again that the customer has had since, on its own or as
    a part of a longer one."""
    token = said_before.set(await _answers_since(label, customer, since))
    try:
        yield
    finally:
        said_before.reset(token)

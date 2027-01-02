"""What WhatsApp sends us: every notification is saved, then handled, and handled again after a crash. Each customer message goes
to the bot, or waits to be read, from here."""
import asyncio
import time
from datetime import datetime
from typing import Any, Dict, Optional

from core import WA_ALL, WA_NUMBERS, active_numbers, db, log, now_utc
from whatsapp import STATUS_ORDER, bot_stays_out, message_media, record_message
from bot.form import FORM_PHOTO_NOTE, bot_input, message_content, order_form_photos, query_photos
from bot.reading import BOT_WAIT_S, LOOK_S, READ_POLL_S, _look, look_in, next_due, run_due_reads, schedule_read, staff_handling
from bot.ask_ai import _msg_time
from bot.late import chat_went_on, late_message, no_repeats, payment_was_asked
from bot.payment import payment_proof
from bot.unanswered import UNHEARD, mark_unanswered, mark_unheard
from bot.reply import handle_bot_message


async def schedule_bot_reply(label: str, customer: str, at: datetime) -> None:
    """Hold the bot's reply until the customer pauses. Kept on the chat row, so a restart doesn't lose it."""
    await db().execute(
        "UPDATE wa_contacts SET bot_due_at = now() + make_interval(secs => $3), "
        "bot_since = LEAST(COALESCE(bot_since, $4), $4) WHERE number_label = $1 AND customer_phone = $2",
        label, customer, BOT_WAIT_S, at,
    )
    look_in(BOT_WAIT_S)


async def run_due_bot_replies() -> int:
    """Answer every chat whose customer has paused: all their messages since the first unanswered one, together."""
    rows = await db().fetch(
        "SELECT number_label, customer_phone, bot_due_at, bot_since FROM wa_contacts "
        "WHERE bot_due_at <= now() ORDER BY bot_due_at LIMIT 20"
    )
    done = 0
    for r in rows:
        claimed = await db().fetchval(
            "UPDATE wa_contacts SET bot_due_at = NULL, bot_since = NULL WHERE number_label = $1 AND customer_phone = $2 "
            "AND bot_due_at = $3 RETURNING 1",
            r["number_label"], r["customer_phone"], r["bot_due_at"],
        )
        if not claimed:
            continue  # another message arrived (the wait restarted) or another worker took it
        cfg = next((c for c in active_numbers() if c["logical_id"] == r["number_label"]), None)
        if not cfg or (cfg.get("bot_mode") or "ask") != "ask":
            continue
        try:
            combined = await bot_input(cfg, r["number_label"], r["customer_phone"], r["bot_since"] or now_utc())
        except Exception:  # noqa: BLE001
            log.exception("Could not gather messages for %s", r["customer_phone"])
            continue
        if not combined:
            continue
        started = now_utc()
        try:
            async with no_repeats(r["number_label"], r["customer_phone"], r["bot_since"] or started):
                await handle_bot_message(cfg, r["customer_phone"], combined)
            done += 1
        except Exception:  # noqa: BLE001  (no retry: a half-sent reply must not be sent twice)
            log.exception("Bot reply failed for %s", r["customer_phone"])
            await schedule_read(r["number_label"], r["customer_phone"])  # nothing they sent is lost
        await mark_unanswered(r["number_label"], r["customer_phone"], r["bot_since"] or started, started, combined)
    return done


async def read_worker() -> None:
    """Runs for the life of the app; also catches up on reads that were waiting before a restart. It asks the database when
    something is due, not every 2 seconds, and every LOOK_S for what it wasn't told (left by the server before a restart)."""
    _look["at"] = 0.0
    while True:
        if time.monotonic() >= _look["at"]:
            _look["at"] = time.monotonic() + LOOK_S  # first: what is scheduled from here on brings it forward again
            try:
                wait = await next_due()
                if wait is not None and wait <= 0:
                    await run_due_reads()
                    await run_due_bot_replies()
                    wait = 0
                if wait is not None:
                    look_in(wait)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("Read worker error")
                look_in(0)
        await asyncio.sleep(READ_POLL_S)


async def process_message(cfg: Dict[str, Any], names: Dict[str, str], msg: Dict[str, Any]) -> None:
    """One customer message: into Chats, then to the bot or the reader. Safe to run again after a crash."""
    label = cfg["logical_id"]
    # Rule: a customer who hides their number (WhatsApp username) is keyed by their user ID ("CA.8961...")
    customer = msg.get("from") or msg.get("from_user_id") or ""
    if not customer:
        log.warning("Message %s without a sender skipped", msg["id"])
        return
    kind, text = message_content(msg)
    await record_message(label, customer, "in", kind, text, msg["id"], "received", "customer",
                         name=names.get(customer, ""), at=_msg_time(msg), media=message_media(msg))
    for n, photo in enumerate(query_photos(msg), 1):  # Owner: photos from the Query form show in the chat
        await record_message(label, customer, "in", "image", "", f"{msg['id']}-photo{n}", "received", "customer",
                             at=_msg_time(msg), media={"media_id": photo["id"], "media_mime": photo["mime"],
                                                       "media_name": photo["name"]})
    for n, photo in enumerate(order_form_photos(msg), 1):  # Owner (20 Dec 2026): the order form's optional photos
        pid = f"{msg['id']}-photo{n}"
        await record_message(label, customer, "in", "image", "", pid, "received", "customer",
                             at=_msg_time(msg), media={"media_id": photo["id"], "media_mime": photo["mime"],
                                                       "media_name": photo["name"]})
        # a logo or design, not an order screenshot: never read for an Order ID or a buyer's name
        await db().execute("UPDATE wa_messages SET ai_note=$2, name_read=true WHERE wa_message_id=$1", pid, FORM_PHOTO_NOTE)
    mode = cfg.get("bot_mode") or "ask"
    if msg.get("group_id") or await bot_stays_out(customer):
        return  # group message or saved contact: stored in Chats only; the bot never replies or reads
    late = mode == "ask" and await chat_went_on(label, customer, _msg_time(msg))
    if kind == "image" and (not late or await payment_was_asked(label, customer, _msg_time(msg))) and await payment_proof(
            cfg, customer, msg["id"], mode == "ask" and not await staff_handling(label, customer)):
        return  # the payment screenshot for a waiting extra / gift wrap payment
    if kind == "image" and not text.strip():
        # every photo wakes the bot: it may be the screenshot of another order (read after the customer pauses)
        text = "[photo]"
    if mode == "read" and kind in ("image", "video", "document") and text.strip():
        await schedule_read(label, customer)  # a photo's caption can carry the order details
        return
    sent = msg.get(kind) or {}
    unheard = kind in UNHEARD and (sent.get("caption") or "") in ("", sent.get("filename"))  # a file's name isn't words
    if mode == "ask" and unheard:
        await mark_unheard(label, customer, kind)
    if kind not in ("text", "image", "video", "document") or not text.strip():
        return
    if late and (unheard or await late_message(cfg, label, customer, msg["id"], _msg_time(msg), kind, text)):
        return  # the chat went on without it: nothing is answered twice, and nothing newer is changed
    if mode == "ask" and await staff_handling(label, customer):
        # Rule: in a chat staff are handling, names and details the customer gives are still saved (read quietly,
        # nobody is messaged); the bot itself only replies where it isn't paused
        await schedule_read(label, customer)
    try:
        if mode == "ask" and BOT_WAIT_S > 0:
            await schedule_bot_reply(label, customer, _msg_time(msg))  # replies once the customer pauses
        elif mode == "ask":
            started, said = now_utc(), await bot_input(cfg, label, customer, _msg_time(msg)) or text
            async with no_repeats(label, customer, _msg_time(msg)):
                await handle_bot_message(cfg, customer, said)
            await mark_unanswered(label, customer, _msg_time(msg), started, said)
        elif mode == "read":
            await schedule_read(label, customer)
    except Exception:  # noqa: BLE001
        log.exception("Bot failed for message %s", msg["id"])
        if BOT_WAIT_S > 0 or mode == "read":
            raise  # only the reply's waiting time was being saved, nothing was sent: safe to try again


async def process_value(cfg: Dict[str, Any], value: Dict[str, Any], retry: bool = False) -> None:
    """Handle one webhook 'value' (Meta Cloud API format): messages, coexistence echoes, statuses."""
    label = cfg["logical_id"]
    names = {c.get("wa_id") or c.get("user_id"): ((c.get("profile") or {}).get("name") or "") for c in value.get("contacts") or []}
    failed: Optional[Exception] = None
    for msg in value.get("messages") or []:
        if not msg.get("id"):
            continue
        # A message counts as handled only once it is done; a retry takes up the ones a crash left halfway
        fresh = await db().fetchval(
            "INSERT INTO wa_events (message_id, received_at, done) VALUES ($1, now(), false) "
            "ON CONFLICT (message_id) DO UPDATE SET done = false WHERE $2::boolean AND NOT wa_events.done RETURNING message_id",
            msg["id"], retry,
        )
        if not fresh:
            continue  # duplicate delivery
        try:
            await process_message(cfg, names, msg)
        except Exception as e:  # noqa: BLE001  (the other messages still go through; this one is tried again)
            log.exception("Message %s failed", msg["id"])
            failed = e
            continue
        await db().execute("UPDATE wa_events SET done = true WHERE message_id = $1", msg["id"])
    for echo in value.get("message_echoes") or []:  # coexistence: sent from the WhatsApp Business app
        kind, text = message_content(echo)
        await record_message(label, echo.get("to") or echo.get("to_user_id") or "", "out", kind, text, echo.get("id"), "sent", "phone_app",
                             at=_msg_time(echo), media=message_media(echo))
    for st in value.get("statuses") or []:
        status = st.get("status") or ""
        if status not in STATUS_ORDER or not st.get("id"):
            continue
        err = (st.get("errors") or [{}])[0]
        await db().execute(
            "UPDATE wa_messages SET status = $2, error = CASE WHEN $3 <> '' THEN $3 ELSE error END "
            "WHERE wa_message_id = $1 AND array_position($4::text[], status) < array_position($4::text[], $2)",
            st["id"], status, str(err.get("message") or err.get("title") or "")[:300], STATUS_ORDER,
        )
    if failed:
        raise failed


def webhook_values(body: Dict[str, Any]):
    """Yield (field, value) from a Meta-style payload, or treat a flat payload as one value."""
    if isinstance(body.get("entry"), list):
        for entry in body["entry"]:
            for change in entry.get("changes", []) or []:
                yield change.get("field", "messages"), change.get("value", {}) or {}
    elif any(k in body for k in ("messages", "statuses", "message_echoes", "contacts")):
        yield "messages", body


async def process_webhook(body: Dict[str, Any], retry: bool = False):
    """Meta Cloud API webhook: route each value by its phone_number_id."""
    for _field, value in webhook_values(body):
        phone_id = (value.get("metadata") or {}).get("phone_number_id")
        cfg = WA_NUMBERS.get(str(phone_id)) if phone_id else None
        if cfg:  # unknown or paused numbers are ignored
            await process_value(cfg, value, retry)


async def process_number_webhook(cfg: Dict[str, Any], body: Dict[str, Any], retry: bool = False):
    """Per-number webhook (360dialog): the URL already identifies the number."""
    for _field, value in webhook_values(body):
        await process_value(cfg, value, retry)


# Every WhatsApp notification is saved before WhatsApp is told "received" (after that it is never sent again), and removed
# once it is handled. What a crash or restart leaves behind is taken up by webhook_worker.
WEBHOOK_TAKE_OVER_S = 120  # a notification still here after this long was dropped by a restart
WEBHOOK_MAX_ATTEMPTS = 6


async def save_webhook(number_id: str, body: Dict[str, Any]) -> int:
    return await db().fetchval("INSERT INTO wa_inbox (number_id, body, next_at) VALUES ($1, $2, now() + make_interval(secs => $3)) "
                               "RETURNING id", number_id, body, WEBHOOK_TAKE_OVER_S)


async def run_webhook(inbox_id: int, number_id: str, body: Dict[str, Any], retry: bool = False) -> bool:
    again = {"retry": True} if retry else {}
    try:
        if number_id:
            cfg = next((c for c in WA_ALL if c["id"] == number_id and c["active"] and c["token"]), None)
            if cfg:
                await process_number_webhook(cfg, body, **again)
        else:
            await process_webhook(body, **again)
    except Exception:  # noqa: BLE001
        log.exception("Webhook processing failed; it will be tried again")
        await db().execute(  # 1, 2, 4... minutes later; after the last try it stays for a person to look at
            "UPDATE wa_inbox SET attempts = attempts + 1, next_at = CASE WHEN attempts + 1 < $2 "
            "THEN now() + make_interval(mins => (2 ^ attempts)::int) END WHERE id = $1", inbox_id, WEBHOOK_MAX_ATTEMPTS)
        return False
    await db().execute("DELETE FROM wa_inbox WHERE id = $1", inbox_id)
    return True


async def run_due_webhooks() -> int:
    done = 0
    for r in await db().fetch("SELECT id, next_at FROM wa_inbox WHERE next_at <= now() ORDER BY id LIMIT 50"):
        row = await db().fetchrow(  # claim it: one worker only
            "UPDATE wa_inbox SET next_at = now() + make_interval(secs => $3) WHERE id = $1 AND next_at = $2 RETURNING number_id, body",
            r["id"], r["next_at"], WEBHOOK_TAKE_OVER_S)
        if row:
            done += await run_webhook(r["id"], row["number_id"], row["body"], retry=True)
    return done


async def webhook_worker() -> None:
    while True:
        try:
            done = await run_due_webhooks()
            if done:
                log.info("Took up %d WhatsApp notification(s) left by a restart or an error", done)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Webhook worker error")
        await asyncio.sleep(15)

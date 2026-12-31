"""Extra charges: the payment QR, gift wrap, and a payment screenshot."""
import base64
import re
from typing import Any, Dict

from core import EXTRA_CHARM_PRICE, EXTRA_NAME_PRICE, EXTRA_PEN_PRICE, db, log
from whatsapp import _cache_media, send_payload, send_wa, wa_upload
from pieces import GIFT_NOTE
from bot.extra_pens import pens_split
from bot.language import localize_reply
from bot.team import flag_query


GIFT_YES, GIFT_NO = "Yes, add gift wrap", "No, thanks"


async def latest_order_id(biz: str, customer: str) -> str:
    return await db().fetchval("SELECT order_id FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
                               "ORDER BY created_at DESC LIMIT 1", biz, customer) or ""


async def send_gift_qr(cfg: Dict[str, Any], customer: str, caption: str) -> bool:
    qr = await db().fetchval("SELECT value FROM app_settings WHERE key='gift_qr'") or {}
    if not isinstance(qr, dict) or not qr.get("data"):
        return False
    try:
        data, mime = base64.b64decode(qr["data"]), qr.get("mime") or "image/jpeg"
        media_id = await wa_upload(cfg, data, mime, "payment-qr.jpg")
        _cache_media(media_id, data, mime)
        resp = await send_payload(cfg, customer, {"messaging_product": "whatsapp", "to": customer, "type": "image",
                                                  "image": {"id": media_id, "caption": caption[:1024]}},
                                  kind="image", text=caption, source="bot",
                                  media={"media_id": media_id, "media_mime": mime, "media_name": "payment-qr.jpg"})
        return resp.is_success
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not send the payment QR: %s", type(exc).__name__)
        return False


async def answer_gift(cfg: Dict[str, Any], customer: str, yes: bool, language: str) -> None:
    """Owner: gift wrap is Rs 40; on Yes the bot sends the payment QR and the label asks to check the payment."""
    biz = cfg["logical_id"]
    if not yes:
        await send_wa(cfg, customer, await localize_reply("Okay, no gift wrap. Thank you!", language))
        return
    order_id = await latest_order_id(biz, customer)
    if order_id:
        await db().execute(
            "UPDATE orders SET notes = CASE WHEN notes ILIKE '%GIFT WRAP%' THEN notes WHEN notes = '' THEN $3 "
            "ELSE notes || '; ' || $3 END WHERE channel=$1 AND customer_phone=$2 AND order_id=$4",
            biz, customer, GIFT_NOTE, order_id)
    await flag_query(biz, customer, {"topic": "gift", "option": "wrap"}, order_id, "Gift wrap Rs 40: QR sent, waiting for the payment screenshot")
    caption = await localize_reply("Please pay Rs 40 for gift wrap with this QR code and share the payment screenshot here.", language)
    if not await send_gift_qr(cfg, customer, caption):
        await send_wa(cfg, customer, await localize_reply("Our team will share the payment details for gift wrap (Rs 40) here soon.", language))


def _count_extras(text: str) -> int:
    """'43' -> 1, 'Diary: 43, 12' -> 2, 'Asha: 4; Ravi: 9' -> 2"""
    return sum(len([x for x in re.sub(r"^[^:]{1,40}:", "", part).split(",") if x.strip()])
               for part in re.split(r"\s*[;|]\s*", text or "") if part.strip())


async def ask_extra_payment(cfg: Dict[str, Any], customer: str, order_id: str, language: str) -> bool:
    """Owner (19 Dec 2026): extra charms (and names, 23 Dec 2026) the customer chose are asked for again on their own, with the amount, the
    payment QR and "share the payment screenshot"; the query waits under Payment in Team Inquiry Chat."""
    biz = cfg["logical_id"]
    rows = await db().fetch("SELECT extra_names, extra_charms, extra_pens FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 "
                            "AND NOT extra_paid", biz, customer, order_id)
    charms = "; ".join(r["extra_charms"] for r in rows if r["extra_charms"])
    pens = sum(len(pens_split(dict(r))[1]) for r in rows)
    n = _count_extras(charms)
    names = [x.strip() for r in rows for x in (r["extra_names"] or "").split("|") if x.strip()]
    if not n and not pens and not names:
        return False
    total = EXTRA_CHARM_PRICE * n + EXTRA_NAME_PRICE * len(names) + EXTRA_PEN_PRICE * pens
    lines = ([f"Extra name: {', '.join(names)} (₹{EXTRA_NAME_PRICE} each)"] if names else []) + ([f"Extra charm: {charms} (₹20 each)"] if n else []) + ([f"Extra pen: {pens} (₹{EXTRA_PEN_PRICE} each)"] if pens else [])
    summary = "\n".join(lines) + f"\nTotal: ₹{total}"
    open_row = await db().fetchrow("SELECT inquiry_details FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 "
                                   "AND inquiry_status IN ('open','in_progress') AND inquiry_topic='payment'", biz, customer)
    if open_row and open_row["inquiry_details"] == summary:
        return False  # the same extras were already asked for: no second QR
    await flag_query(biz, customer, {"topic": "payment", "option": "extra", "details": summary}, order_id,
                     f"Extra payment ₹{total} for order {order_id}: QR sent, waiting for the payment screenshot\n{summary}")
    caption = summary + "\n\n" + await localize_reply(
        f"Please pay ₹{total} with this QR code and share the payment screenshot here. We'll add it to your order "
        "after checking the payment.", language)
    if not await send_gift_qr(cfg, customer, caption):
        await send_wa(cfg, customer, summary + "\n\n" + await localize_reply(
            f"Please pay ₹{total} for the extras. Our team will share the payment details here soon; then share the "
            "payment screenshot here.", language))
    return True


async def nothing_to_pay(biz: str, customer: str, order_id: str, what: str = "pen") -> None:
    """The customer doesn't want the extra pen (or name) any more: with nothing left to pay on the order, the open payment query says
    so and no screenshot is waited for. It stays open for the team (nothing closes on its own); one with a screenshot is
    left as it is."""
    rows = await db().fetch("SELECT extra_names, extra_charms, extra_pens, extra_paid FROM orders WHERE channel=$1 AND customer_phone=$2 "
                            "AND order_id=$3", biz, customer, order_id)
    if any(pens_split(dict(r))[1] or not r["extra_paid"] and (r["extra_names"] or r["extra_charms"]) for r in rows):
        return
    if await db().fetchval("SELECT 1 FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 AND inquiry_status IN ('open','in_progress') "
                           "AND inquiry_topic='payment' AND inquiry_option='extra' AND inquiry_order_id=$3 AND NOT inquiry_photos",
                           biz, customer, order_id):
        words = f"No extra {what} wanted any more: nothing to pay"
        await flag_query(biz, customer, {"topic": "change", "details": words}, order_id, f"{words} (order {order_id})")


PAYMENT_WAITS = ("inquiry_status IN ('open','in_progress') AND (inquiry_topic='payment' OR (inquiry_topic='gift' AND inquiry_option='wrap'))")


async def payment_proof(cfg: Dict[str, Any], customer: str, message_id: str, reply: bool) -> bool:
    """Owner (19 Dec 2026): a photo sent while an extra or gift wrap payment is waiting is the payment screenshot:
    it goes with the query (moved to the top) for the team to confirm, and the bot doesn't read it as an order."""
    biz = cfg["logical_id"]
    had = await db().fetchval(
        f"SELECT inquiry_photos FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 AND {PAYMENT_WAITS}", biz, customer)
    if had is None:
        return False
    await db().execute(
        """UPDATE wa_contacts SET inquiry_photos=true, inquiry_proof=$3, inquiry_updated_at=now(),
                  inquiry_message = CASE WHEN $4 THEN inquiry_message
                                         ELSE left(inquiry_message || E'\\nPayment screenshot received', 1600) END
           WHERE number_label=$1 AND customer_phone=$2""", biz, customer, message_id, had)
    first = not had
    if reply and first:
        lang = await db().fetchval("SELECT reply_language FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                                   biz, customer) or "English"
        await send_wa(cfg, customer, await localize_reply(
            "Thank you! We've received your payment screenshot. Our team will check it and confirm here.", lang))
    return True

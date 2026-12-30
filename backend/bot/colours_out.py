"""Colours out of stock (owner, 25 Dec 2026): telling the customer, and taking another colour."""
import re
from datetime import datetime
from typing import Any, Dict, List, Tuple

import bot_rule
import catalogue as cat
import order_names
from core import BOT_RULE, COLOURS_OUT, ORDER_SELECT, db, row_dict
from order_ids import detect_ids
from whatsapp import send_wa
from pieces import item_label
from bot.words import _follow_up_reply, fill_template
from bot.language import chat_language, localize_reply
from bot.team import flag_staff_inquiry
from bot.product import chat_product, item_palette


_COLOUR_FILLER_RE = re.compile(r"\b(?:colou?rs?|rang|please|pls|plz|chahiye|chaiye|wala|wali|kar|karo|do|dedo|de|dena|kardo|hi|ok|okay|sir|the|one|in|"
                               r"then|i|want|send|bhej|bhejo|theek|thik|hai|to|toh|instead|make|it)\b", re.I)


async def _colour_orders(biz: str, customer: str) -> List[Dict[str, Any]]:
    """The customer's orders whose label isn't made yet, newest first."""
    return [row_dict(r) for r in await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders o WHERE channel=$1 AND customer_phone=$2 AND created_at > now() - interval '60 days' "
        "AND NOT EXISTS (SELECT 1 FROM label_customers l WHERE l.order_id = o.order_id OR l.order_key = o.order_id) "
        "ORDER BY created_at DESC LIMIT 12", biz, customer)]


async def _colour_items(biz: str, customer: str, orders: List[Dict[str, Any]]) -> Dict[str, str]:
    """{order ID: the item} where the order's own row doesn't say it: from the customer's form, else the chat's product."""
    if not orders:
        return {}
    forms = await db().fetch("SELECT body FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='in' "
                             "AND body LIKE '%Order form%' ORDER BY created_at DESC LIMIT 20", biz, customer)
    product, out = (await chat_product(biz, customer)).get("_product", ""), {}
    for o in orders:
        body = next((f["body"] for f in forms if o["order_id"] in f["body"]), "")
        titles = list(dict.fromkeys(re.findall(r"^(?!Set \d|Order ID|Quantity|Photos|Combo of)([^\n]+?) - ", body, re.M)))
        out[o["order_id"]] = " + ".join(titles) or product
    return out


def colour_gaps(order: Dict[str, Any], product: str = "") -> List[Dict[str, Any]]:
    """The places in an order's colour that are out of stock: [{place, label, item, colour, left}]. An item is known
    from "Wallet: Black", the row's own item, or the ordered product."""
    out = []
    for i, part in enumerate((order.get("colour") or "").split("|")):
        m = re.match(r"\s*([A-Za-z][A-Za-z ]{1,20}):\s*(.*)$", part)
        label, colour = (m[1].strip(), m[2].strip()) if m else ("", part.strip())
        kinds = cat.items_in(label) if label else order_names.items_of(order) or cat.items_in(product)
        for kind in kinds:
            gone, left = bot_rule.colours_out(BOT_RULE, COLOURS_OUT, label or (product if cat.items_in(product) == [kind] else item_label(kind)), kind, cat.items_in)
            if colour and bot_rule._fits(colour, gone):
                out.append({"place": i, "label": label, "item": label or item_label(kind), "colour": colour, "left": left})
                break
    return out


def colour_out_note(gaps: List[Dict[str, Any]]) -> str:
    """Rule: an out-of-stock colour is never offered; the bot asks for another one."""
    lines = []
    for g in {(g["item"], g["colour"].lower()): g for g in gaps}.values():
        text = f"{g['colour']} colour is not available right now for {g['item']}. "
        lines.append(text + (f"Please send another colour: {', '.join(g['left'])}." if g["left"] else "Our team will reply here about the colour."))
    return "\n".join(lines)


async def answer_colour_out(cfg: Dict[str, Any], customer: str, text: str) -> bool:
    """A reply that is only a colour ("Blue please") goes in the place of the out-of-stock one; the order's other items
    keep theirs."""
    if not COLOURS_OUT or detect_ids(text):
        return False
    want = " ".join(_COLOUR_FILLER_RE.sub(" ", re.sub(r"[^\w/ ]", " ", text)).split())
    if not want or len(want) > 30:
        return False
    biz = cfg["logical_id"]
    orders = await _colour_orders(biz, customer)
    items = await _colour_items(biz, customer, orders)
    rows = [(r, colour_gaps(r, items[r["order_id"]])) for r in orders]
    rows = [(r, gaps) for r, gaps in rows if gaps]
    rows = [(r, gaps) for r, gaps in rows if r["order_id"] == rows[0][0]["order_id"]]
    language, done, again = await chat_language(biz, customer, text), [], []
    for r, gaps in rows:
        parts = [p.strip() for p in r["colour"].split("|")]
        for g in gaps:
            new = bot_rule._fits(want, g["left"])
            if new:
                parts[g["place"]] = (f"{g['label']}: " if g["label"] else "") + new
                done.append(f"{g['item']}: {new}" if g["label"] or len(gaps) > 1 or sum(o["order_id"] == r["order_id"] for o in orders) > 1 else new)
            elif bot_rule._fits(want, [g["colour"]]) or bot_rule._fits(want, item_palette()):
                again.append({**g, "colour": want.capitalize()})
        colour = " | ".join(parts)
        if colour != r["colour"]:
            await db().execute("UPDATE orders SET colour=$2 WHERE id=$1", r["id"], colour)
            await db().execute("UPDATE wa_conversations SET fields = fields || $4 WHERE business_number_id=$1 AND customer_phone=$2 "
                               "AND fields->>'order_id' = $3 AND fields ? 'colour'", biz, customer, r["order_id"], {"colour": colour})
    if not done and not again:
        return False
    if done:
        head = fill_template(await localize_reply(_follow_up_reply, language), {"order_id": rows[0][0]["order_id"]})
        await send_wa(cfg, customer, f"{head}\nColour: {', '.join(done)}")
    elif again:
        await send_wa(cfg, customer, await localize_reply(colour_out_note(again), language))
    return True


async def ask_colour_out(cfg: Dict[str, Any], customer: str, before: Dict[Any, str], since: datetime, form: bool) -> None:
    """After the bot saved an order (form or chat) with a colour that is out of stock: ask for another one. Only when the
    bot answered this message itself (never in a chat that is paused or with the team)."""
    biz = cfg["logical_id"]
    if not await db().fetchval("SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
                               "AND source='bot' AND created_at >= $3 LIMIT 1", biz, customer, since):
        return
    rows = await _colour_orders(biz, customer)
    items = await _colour_items(biz, customer, rows)
    changed = [r for r in rows if r["colour"] != before.get(r["id"], "") or (form and r["order_id"] == rows[0]["order_id"])]
    gaps = [g for r in changed for g in colour_gaps(r, items[r["order_id"]])]
    if not gaps:
        return
    if any(not g["left"] for g in gaps):
        await flag_staff_inquiry(biz, customer, "human_request", colour_out_note(gaps), changed[0]["order_id"])
    await send_wa(cfg, customer, await localize_reply(colour_out_note(gaps), await chat_language(biz, customer, "")))


async def _named_orders(biz: str, customer: str) -> Dict[Any, Tuple[str, ...]]:
    """The finished orders with a name (not one the bot is still asking about)."""
    rows = await db().fetch("SELECT id, order_id, product_name, charm, colour, quantity FROM orders WHERE channel=$1 "
                            "AND customer_phone=$2 AND product_name<>'' AND order_id NOT LIKE 'wa-%' "
                            "AND source NOT IN ('screenshot','pending') ORDER BY created_at", biz, customer)
    return {r["id"]: tuple(str(v or "") for v in list(r)[1:]) for r in rows}

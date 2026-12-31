"""Saving the order the bot collected, and telling the customer what was saved."""
import re
import uuid
from typing import Any, Dict, List, Optional

import box_names
import catalogue as cat
import order_names
from core import BOT_RULE, ORDER_SELECT, SETTINGS, db, row_dict
from order_ids import detect_ids, norm_id, parse_order_date
from whatsapp import send_wa
from pieces import (
    EXTRA_CHARM_NOTE, KEEP_NOTES, OFF_CHART_REPLY, capitalize_engraving_name, charms_by_name, clean_caption, combo_charms, combo_names,
    item_label, item_takes_charm, limit_charms, name_parts, piece_charms, whole,
)
from orders import insert_order, settle_boxes
from form_sync import order_form_id
from bot.words import bot_text, fill_template
from bot.language import localize_reply
from bot.extra_pens import save_extra_pens
from bot.details import all_given, form_sent_for, next_to_saved, send_order_form
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import save_form_sets, sets_text
from bot.form_charm import open_boxes
from bot.payment import ask_extra_payment
from bot.message import Message


async def save_order(msg: Message) -> bool:
    biz, customer, fields = msg.biz, msg.customer, msg.fields
    if not all_given(fields):
        return False
    form, chat_charm = fields.get("_sets") or "", ""
    if fields.get("charm") and open_boxes(form):  # the form's charm boxes were left empty: the chat's charm is saved with the form
        chat_charm, fields["charm"] = fields["charm"], ""
    base = {
        "order_id": fields.get("order_id") or f"wa-{uuid.uuid4().hex[:8]}",
        "product_name": fields.get("product_name", ""),
        "charm": fields.get("charm", ""),
        "notes": fields.get("notes", ""),
        "colour": fields.get("colour", ""),
        "quantity": fields.get("quantity", ""),
        "caption": clean_caption(fields.get("caption", "")),
        "source": "whatsapp",
        "channel": biz,
        "customer_phone": customer,
        "order_date": fields.get("order_date"),
    }
    pre_id = await db().fetchval(
        "SELECT id FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
        "AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3 ORDER BY created_at LIMIT 1",
        biz, customer, norm_id(base["order_id"]))
    names = combo_names(fields) if fields.get("_items") else {}
    shot_ids = list(dict.fromkeys(
        norm_id(i) for ln in msg.cleaned.splitlines() if ln.startswith(SCREENSHOT_NOTE) for i in detect_ids(ln)))
    waiting: List[str] = []  # extra charms that need the Rs 20 payment first
    if len(shot_ids) > 1 and not names:
        order = await _save_per_screenshot(msg, base, shot_ids)
    elif names:
        order = await _save_combo(msg, base, names, pre_id, waiting)
    else:
        order = await _save_one(msg, base, pre_id, waiting)
    await db().execute("DELETE FROM wa_conversations WHERE business_number_id = $1 AND customer_phone = $2", biz, customer)
    shown = await save_form_sets(biz, customer, order["order_id"], form, fields.get("product_name", ""), chat_charm)
    if shown:  # Owner (20 Dec 2026): a form for 2 or more sets: each set's own name and charm
        order = {**order, **{k: shown[k] for k in ("product_name", "charm", "quantity")}}
        if shown.get("one"):  # Owner (23 Dec 2026): one set as the form was filled, each item with its own colour
            order["colour"] = shown["colour"] or order.get("colour") or ""
            if shown["extra"]:
                waiting.append("form")
            order.update(_waiting=shown["waiting"], _note=shown["note"])
    else:  # different names in one box of pencils: the ones beyond the box's own name are Rs 20 each
        box = await settle_boxes(biz, customer, order["order_id"])
        waiting += [box["waiting"]] * bool(box["waiting"])
        order = {**order, "_waiting": box["waiting"], "_note": box["note"]}
        if not names:
            order["product_name"] = box["names"].get(order.get("id"), order["product_name"])
    await _confirm(msg, order, await _summary(msg, order, shown, waiting), waiting)
    return True


def with_saved(old: Dict[str, Any], data: Dict[str, Any], names_too: bool) -> Dict[str, Any]:
    """What the row of a waiting order holds already (staff's note, a gift wrap, names read earlier) is never wiped by the
    details that complete it: notes are added, a colour or caption stays when no new one came, and one name sent for a
    row with several goes next to them. `names_too`: False for a combo's item and for the form, which gives every name."""
    out = {**data, "colour": data.get("colour") or old.get("colour") or "", "caption": data.get("caption") or old.get("caption") or ""}
    new = {k: data[k] for k in ("product_name", "charm") if data.get(k)}
    if old.get("product_name") and not data.get("product_name"):
        out["product_name"] = old["product_name"]
    elif names_too and len(name_parts(old.get("product_name") or "")) > 1:
        next_to_saved({**old, "notes": ""}, new, ("product_name", "charm"))
        out.update(product_name=new.get("product_name") or old["product_name"], charm=new.get("charm") or old.get("charm") or "")
    given = [x.strip() for x in f"{data.get('notes') or ''}; {new.get('notes') or ''}".split(";") if x.strip()]
    before = [x.strip() for x in (old.get("notes") or "").split(";") if x.strip()]
    if data.get("charm"):
        before = [x for x in before if not x.startswith("Check charm:")]  # answered now
    if any(x.startswith("Item:") for x in given):
        before = [x for x in before if not x.startswith("Item:")]
    told = " ; ".join(given).casefold()
    out["notes"] = whole("; ".join([x for x in before if x.casefold() not in told] + list(dict.fromkeys(given))), KEEP_NOTES)
    return out


async def _save_row(data: Dict[str, Any], pre_id: Any = None, names_too: bool = False) -> Dict[str, Any]:
    """One piece of the order. `pre_id`: the order that was saved from its screenshot; it is filled in instead."""
    old = row_dict(await db().fetchrow(f"SELECT {ORDER_SELECT} FROM orders WHERE id=$1", pre_id)) if pre_id else None
    data = with_saved(old, data, names_too) if old else data
    data = {**data, "product_name": capitalize_engraving_name(data["product_name"])}
    data["charm"] = piece_charms(data["product_name"], data["charm"])
    if not pre_id:
        return await insert_order(data)
    row = await db().fetchrow(
        f"UPDATE orders SET product_name=$2, charm=$3, notes=$4, colour=$5, "
        f"quantity=CASE WHEN $6 <> '' THEN $6 ELSE quantity END, order_date=COALESCE($7, order_date), source='whatsapp', "
        f"caption=$8, extra_charms=$9 WHERE id=$1 RETURNING {ORDER_SELECT}",
        pre_id, data["product_name"], data["charm"], data["notes"], data["colour"], data["quantity"],
        parse_order_date(data.get("order_date")) if data.get("order_date") else None,
        data.get("caption", ""), data.get("extra_charms", ""))
    return row_dict(row)


async def _save_per_screenshot(msg: Message, base: Dict[str, Any], shot_ids: List[str]) -> Dict[str, Any]:
    """Several order screenshots in one go (3 keychains ordered separately): one order per Order ID. When the customer sent
    as many names as orders, each order gets its own name in that order; otherwise the names are noted on each order for
    staff to assign."""
    given = msg.fields.get("product_name", "")
    name_list = [x.strip() for x in re.split(r"\s*(?:\||\n|/|,|;)\s*", given) if x.strip()]
    paired = len(name_list) == len(shot_ids)
    lines, first = [], None
    for k, oid in enumerate(shot_ids):
        one = {**base, "order_id": oid, "product_name": capitalize_engraving_name(name_list[k]) if paired else "",
               "notes": base["notes"] if paired else "; ".join(filter(None, (
                   f"Names given for {len(shot_ids)} orders: {given}", base["notes"])))}
        pid = await db().fetchrow(
            f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
            "AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3 LIMIT 1",
            msg.biz, msg.customer, oid)
        if pid:
            one = with_saved(row_dict(pid), one, True)  # a name the order has already stays
            row = row_dict(await db().fetchrow(
                f"UPDATE orders SET product_name=$2, charm=$3, notes=$4, source='whatsapp' WHERE id=$1 RETURNING {ORDER_SELECT}",
                pid["id"], one["product_name"], one["charm"], one["notes"]))
        else:
            row = await insert_order(one)
        first = first or row
        lines.append(f"{row['order_id']}: {row['product_name'] or '(name to be confirmed)'}")
    return {**first, "order_id": ", ".join(o.split(":")[0] for o in lines), "product_name": "\n" + "\n".join(lines)}


async def _save_combo(msg: Message, base: Dict[str, Any], names: Dict[str, str], pre_id: Any, waiting: List[str]) -> Dict[str, Any]:
    """A combo: one row per item, same order ID, so each item's name (and charm) prints on the label."""
    items, item_charms = msg.fields["_items"].split(","), combo_charms(msg.fields)
    rows: List[Dict[str, Any]] = []
    for item in items:
        charm, extra = limit_charms(item_charms.get(item, "") if item_takes_charm(item) else "",
                                    item, order_names.caption_cover(base) and item == "passport cover")
        if extra:
            waiting.append(f"{item_label(item)}: {extra}")
        rows.append(await _save_row({
            **base, "product_name": names.get(item, ""), "charm": charm, "extra_charms": extra,
            "caption": base["caption"] if item == "passport cover" else "",
            "colour": base["colour"] if item in cat.COLOUR_CHANGE_OK else "",
            "notes": "; ".join(filter(None, (f"Item: {item_label(item)}", base["notes"]))),
        }, None if rows else pre_id))
    return {**rows[0], "notes": base["notes"],
            "product_name": " | ".join(f"{item_label(i)}: {r['product_name']}" for i, r in zip(items, rows)),
            "charm": " | ".join(f"{item_label(i)}: {r['charm']}" for i, r in zip(items, rows) if r.get("charm"))}


async def _save_one(msg: Message, base: Dict[str, Any], pre_id: Any, waiting: List[str]) -> Dict[str, Any]:
    items = cat.items_in(msg.fields.get("_product") or "")
    item, cover = items[0] if len(items) == 1 else "", order_names.caption_cover(base)
    each, people = piece_charms(base["product_name"], base["charm"]).split(" | "), name_parts(base["product_name"])
    if len(people) > 1 and len(each) == len(people):  # the free charms count for every piece, not for the order
        split = [limit_charms(x, item, cover) for x in each]
        charm, extra = " | ".join(x for x, _ in split), "; ".join(f"{who}: {x}" for who, (_, x) in zip(people, split) if x)
    else:
        charm, extra = limit_charms(base["charm"], item, cover)
    if extra:
        waiting.append(extra)
    notes = base["notes"]
    if item in ("metal pen", "glitter pen", "pen", "diary", "kada"):
        notes = "; ".join(filter(None, (f"Item: {item_label(item)}", notes)))
    from_form = any(line.strip() == "Order form" for line in msg.text.splitlines())
    return await _save_row({**base, "notes": notes, "charm": charm, "extra_charms": extra}, pre_id, names_too=not from_form and not msg.fields.get("_row"))


async def _summary(msg: Message, order: Dict[str, Any], shown: Optional[Dict[str, Any]], waiting: List[str]) -> str:
    """What the customer is told: the order as it was saved."""
    fields, language = msg.fields, msg.language
    sets = shown and not shown.get("one")  # 2 or more sets: each with its own name and charm
    template = bot_text("thank_you")
    if sets or fields.get("_no_charm") and not order.get("charm"):
        template = re.sub(r"\n[^\n]*\{charm\}[^\n]*", "", template)  # no "Charm: -" line: it makes customers ask
    template = template.replace("{extra}", "".join(
        f"\n{title}: {{{field}}}" for field, title in (("colour", "Colour"), ("quantity", "Quantity")) if order.get(field)))
    summary = fill_template(
        await localize_reply(template, language),
        {
            "shop_name": (SETTINGS.get("shop") or {}).get("shop_name", ""),
            "order_id": order["order_id"],
            "name": "\n" + sets_text(shown) if sets else box_names.told(order["product_name"] or "-", order.get("_waiting") or ""),
            "charm": charms_by_name(order["product_name"], order["charm"]) or "-",
            "notes": order["notes"] or "-",
            "colour": order.get("colour") or "-",
            "quantity": order.get("quantity") or "-",
        },
    )
    if shown and shown["check"]:
        summary += "\n" + shown["check"] + ". " + await localize_reply(OFF_CHART_REPLY, language)
    if order.get("_note"):
        summary += "\n\n" + await localize_reply(order["_note"], language)
    if order.get("caption"):
        summary += "\nCaption: " + order["caption"].replace("\n", " / ")
    if fields.get("_extra_pens") and order.get("id"):
        summary += "\n\n" + await save_extra_pens(order, fields["_extra_pens"], language)
    if waiting:  # Rule: extra charms are Rs 20 each, added after staff confirm the payment
        summary += "\n\n" + await localize_reply(EXTRA_CHARM_NOTE, language)
    if BOT_RULE.get("saved_text") and BOT_RULE["saved_text"] not in summary:  # Rule (BOT Rule sheet)
        summary += "\n\n" + await localize_reply(BOT_RULE["saved_text"], language)
    return msg.answer + "\n\n" + summary if msg.answer else summary


async def _confirm(msg: Message, order: Dict[str, Any], summary: str, waiting: List[str]) -> None:
    cfg, customer, language = msg.cfg, msg.customer, msg.language
    oid, name, charm = order["order_id"], order["product_name"] or "", order["charm"] or ""
    from_form = any(line.strip() == "Order form" for line in msg.text.splitlines())
    # Owner: a filled form is confirmed with an "Edit details" button on the same message (then the follow
    # buttons); anything else gets the summary as text. Never the example picture with the saved summary.
    if not (from_form and len(summary) <= 1000 and await send_order_form(cfg, customer, summary, oid, name, charm, edit=True)):
        await send_wa(cfg, customer, summary)
    # Rule (BOT Rule sheet): the form after every Order ID, with the saved details filled in to check or change
    # (not when the details just came from the form)
    if order_form_id(cfg) and not from_form and not await form_sent_for(msg.biz, customer, oid):
        await send_order_form(cfg, customer, await localize_reply(BOT_RULE.get("form_saved_text") or "", language)
                              or "Tap Fill details to check your details.", oid, name, charm)
    if waiting or order.get("extra_pens"):  # Owner (19 Dec 2026): the extras on their own, with the payment QR
        await ask_extra_payment(cfg, customer, oid, language)

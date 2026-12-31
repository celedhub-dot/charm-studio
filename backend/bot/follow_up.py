"""After an order is saved: changes, another piece, a new or bulk order, thanks."""
import re
from typing import Any, Dict, List

import asyncpg

import box_names
import catalogue as cat
import charms
import order_names
import order_form
from core import ORDER_SELECT, db
from order_ids import detect_ids
from ai import ai_ready
from whatsapp import send_wa
from pieces import (
    KEEP, KEEP_NOTES, NO_CHARM_REPLY, OFF_CHART_REPLY, capitalize_engraving_name, charms_by_name, clean_caption,
    item_label, keep_emojis, name_parts, off_chart, resolve_charm_text, whole,
)
from orders import insert_order, settle_boxes
from bot.words import BULK_REPLY, _follow_up_reply, fill_template
from bot.language import localize_reply
from bot.team import flag_staff_inquiry
from bot.charm import (
    CHARM_DOUBT_RE, charm_out_note, charms_out, out_in, send_charm_chart, without_out,
)
from bot.product import box_size, chat_product, product_context, professional_keychain
from bot.details import gives_details, pattern_details, send_order_form
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import FORM_PHOTOS_RE, save_form_sets, sets_text
from bot.ask_ai import ai_bot_turn
from bot.extra_pens import NO_EXTRA_PEN, pens_split, refused_pens, save_extra_pens, set_extra_pens, settle_pens, with_pen_names
from bot.payment import ask_extra_payment, nothing_to_pay
from bot.keep_names import (
    for_ai, join_charms, join_names, moved_charms, on_rows, pieces_of, row_items, which_one,
)


PREFIX_RE = re.compile(
    r"\b(?:add|put|with|use|lagao|laga do|likho)\b.{0,30}?\b(C\.?A\.?|Dr\.?|Adv\.?|Er\.?|Mr\.?|Mrs\.?|Ms\.?|CS|CMA)(?=\W|$).{0,25}?"
    r"\b(?:prefix|before|in front|aage|pehle|starting)", re.I)
_saved_reply = "Your order {order_id} is already saved."
BULK_TALK_RE = re.compile(
    r"\bbulk\b|\b(?:bada|bade|bigger|big|new|another|second|dusra|ek aur|aur ek)\s+order\b|"
    r"\b(\d{1,4})\s*(?:pieces?|pcs?|nos|units|sets|diar(?:y|ies)|wallets?|keychains?|pens?)\b", re.I)
SAVED_ORDER_RE = re.compile(
    r"\b(?:this|my|same|first|current|old|pehle|pehla|purana|mere|mera|is)\s+(?:wale\s+)?order\b|\bisme\b|\bismein\b", re.I)


def bulk_talk(said: str, history: List[Dict[str, Any]], order) -> bool:
    """The customer is talking about a new or bulk order (this message or their last few), not changing the saved one."""
    try:
        qty = int(str(order["quantity"] or "1").strip() or 1)
    except ValueError:
        qty = 1
    single = qty <= 1 and len(name_parts(order["product_name"] or "")) <= 1  # else the saved order IS the bulk order
    recent = [said] + [m["body"] or "" for m in history if m["direction"] == "in"][-8:]
    for text in recent:
        for m in BULK_TALK_RE.finditer(text or ""):
            if (not m.group(1) and single) or (m.group(1) and int(m.group(1)) > max(qty, len(name_parts(order["product_name"] or "")), 1)):
                return True
    return False


CHANGE_WORDS_RE = re.compile(r"\b(?:change|chang|correct|correction|instead|wrong|galat|badal|badlo|replace|update|not|nahi|nahin|mistake)\b", re.I)


def another_piece(current: Dict[str, str], changes: Dict[str, str], said: str) -> bool:
    """A saved order with one name gets a new name AND a different colour (each piece described by its colour) and the
    customer doesn't say "change" or "wrong": that's the next piece's details, not a correction. Never on a Qty 1 order."""
    names = name_parts(current["product_name"])
    new_name, new_colour = (changes.get("product_name") or "").strip(), (changes.get("colour") or "").strip()
    if len(names) != 1 or not new_name or "|" in new_name or not new_colour or not current["colour"].strip():
        return False
    if new_colour.casefold() == current["colour"].strip().casefold() or new_name.casefold() == names[0].casefold():
        return False
    return current["quantity"].strip() not in ("1", "01") and not CHANGE_WORDS_RE.search(said or "")


_FIELD_TITLES = {"product_name": "Name", "caption": "Caption", "charm": "Charm", "colour": "Colour", "quantity": "Quantity", "notes": "Notes"}


async def follow_up(cfg: Dict[str, Any], customer: str, order: asyncpg.Record, text: str,
                    history: List[Dict[str, Any]], language: str) -> None:
    """A message after the order is saved: update it, answer, or stay quiet. Never restart or ask for the ID."""
    said = "\n".join(ln for ln in text.splitlines() if not ln.startswith(SCREENSHOT_NOTE) and ln.strip() != "[photo]").strip()
    current = {k: str(order[k] or "") for k in _FIELD_TITLES}
    shown = await save_form_sets(order["channel"], customer, order["order_id"], said)
    if shown:  # Owner (20 Dec 2026): the form again, for 2 or more sets: every set is saved as the form says
        head = fill_template(await localize_reply(_follow_up_reply, language), {"order_id": order["order_id"]})
        check = shown["check"] and shown["check"] + ". " + await localize_reply(OFF_CHART_REPLY, language)
        note = shown.get("note") and "\n" + await localize_reply(shown["note"], language)
        msg = "\n".join(filter(None, (head, sets_text(shown), check, note)))
        if len(msg) > 1000 or not await send_order_form(cfg, customer, msg, order["order_id"], shown["product_name"], shown["charm"], edit=True):
            await send_wa(cfg, customer, msg)
        if shown.get("extra"):
            await ask_extra_payment(cfg, customer, order["order_id"], language)
        elif shown.get("fewer"):
            await nothing_to_pay(order["channel"], customer, order["order_id"], "name")
        rest = said  # what they typed next to the form ("Gift message: Happy Birthday") is read like any other message
        # the longest first: a form sent before can be the first part of this one ("Name: Asha" of "Name: Asha, Extra name: Ravi")
        forms = [FORM_PHOTOS_RE.sub("", m["body"]).strip() for m in history if m["direction"] == "in" and (m["body"] or "").startswith("Order form")]
        for form in sorted(forms, key=len, reverse=True):
            rest = rest.replace(form, "")
        rest = rest.strip()
        now = await db().fetchrow(f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 "
                                  "ORDER BY created_at, id LIMIT 1", order["channel"], customer, order["order_id"])
        if now and "Order form" not in rest and (gives_details(rest) or len(rest.split()) > 2):
            await follow_up(cfg, customer, now, rest, history, language)
        return
    if order_form.quantity(said) == 1 and current["quantity"].strip() not in ("", "0", "1", "01"):
        await db().execute("UPDATE orders SET quantity='' WHERE channel=$1 AND customer_phone=$2 AND order_id=$3",
                           order["channel"], customer, order["order_id"])  # back to one set: the label's quantity counts
        current["quantity"] = ""
    understood: Dict[str, str] = {}
    action, answer = "", ""
    rows = await db().fetch(f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id",
                            order["channel"], customer, order["order_id"])
    product = await chat_product(order["channel"], customer)
    if not product.get("_product") and not current["charm"]:  # "Dr. Priya" / "Adv. Sonu": doctor/advocate keychain
        guess = {"product_name": current["product_name"]}
        professional_keychain(guess, [said] + [m["body"] for m in history if m["direction"] == "in"])
        if guess.get("_product"):
            product = {k: v for k, v in guess.items() if k.startswith("_")}
    kinds = row_items(rows)  # a combo saved one row per item
    items = [] if kinds else [i for i in (product.get("_items") or "").split(",") if i]
    pieces = 0 if kinds or len(items) > 1 else pieces_of(order, await db().fetchval(
        "SELECT details_ask FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", order["channel"], customer))
    all_names = " | ".join(f"{item_label(k)}: {r['product_name'] or '-'}" for k, r in zip(kinds, rows)) if kinds else current["product_name"]
    if ai_ready():
        context = (f"This customer's order {order['order_id']} is ALREADY SAVED with the details collected so far. Read their "
                   "message as a change, an extra instruction, a question or chat. Never ask for the Order ID and never restart "
                   "the order. An extra instruction ('make it beautiful', 'other side: X', 'print on keychain') is notes. A request "
                   "to add a title/prefix to the name returns the full new product_name. Words naming the product type "
                   "('CA keychain', 'doctor keychain') are not a charm. 'Thank you', 'ok' and emojis: action silent.")
        context += for_ai(all_names, pieces)
        if product:
            context += " " + product_context(product)
        turn = await ai_bot_turn(text, None, {"order_id": order["order_id"], **current}, history, language, context)
        if turn:
            understood, action, answer = turn
    elif said:
        understood = pattern_details(said)
    understood.pop("order_id", None)
    understood.pop("order_date", None)
    holder = next((dict(r) for r in rows if r["extra_pens"]), dict(order))  # a combo has a row per item: one holds the pens
    pens, not_extra = settle_pens(" | ".join(pens_split(holder)[1]), understood.pop("extra_pens", ""), said, history)
    # names the AI took for extra pens: they are for the pens of this order
    names = with_pen_names(all_names, understood.get("product_name") or "", not_extra, len(kinds or items) > 1)
    if names:
        understood["product_name"] = names
    if pens is not None:
        if refused_pens(said):
            await set_extra_pens(holder, "")
            await nothing_to_pay(order["channel"], customer, order["order_id"])
            await send_wa(cfg, customer, await localize_reply(NO_EXTRA_PEN, language))
        else:  # Rule: an extra pen is Rs 40; it waits on the order (marked "(extra)" on the label) until staff confirm payment
            await send_wa(cfg, customer, await save_extra_pens(holder, pens, language, all_of_them=True))
        if not any(understood.get(k) for k in ("product_name", "charm", "colour", "quantity", "caption")):
            return
    if understood.get("product_name"):
        understood["product_name"] = box_names.tidy_all(keep_emojis(understood["product_name"], said), bool(box_size(product)))
    on_items: Dict[str, List[str]] = {}  # a combo's new names and charms, row by row
    unclear: Dict[str, str] = {}  # not clear which piece or item it is for: asked, and nothing is written over
    given = understood.get("product_name") or ""
    filled = any(ln.strip() == "Order form" for ln in said.splitlines())  # the form gives the whole order again
    if given and kinds:
        found = on_rows(kinds, [r["product_name"] or "" for r in rows], given, said)
        understood.pop("product_name")
        if found is None:
            unclear["product_name"] = given
        else:
            on_items["product_name"] = [capitalize_engraving_name(x) for x in found[0]]
            if found[1]:
                understood["notes"] = "; ".join(filter(None, (understood.get("notes"), found[1])))
    elif given and not filled:
        full = join_names(current["product_name"], given, said, pieces, items=items)
        if full is None:
            unclear["product_name"] = understood.pop("product_name")
        else:
            understood["product_name"] = full
    m = PREFIX_RE.search(said)
    if m and not (given and (kinds or len(name_parts(current["product_name"])) > 1)):
        prefix = m.group(1).strip()
        prefix = "CA" if prefix.replace(".", "").upper() == "CA" else prefix
        name = understood.get("product_name") or current["product_name"]
        if name and not name.lower().replace(".", "").startswith(prefix.lower().replace(".", "")):
            understood["product_name"] = f"{prefix} {name}"
    changes: Dict[str, str] = {}
    # Rule: a doubt about the charm gets the chart's name for their number, and how to change it
    if not understood.get("charm") and current["charm"] and CHARM_DOUBT_RE.search(said):
        m = re.match(r"(\d{1,2}) \((.+)\)$", current["charm"])
        if m:
            reply = await localize_reply(
                f"As per our charm chart, number {m.group(1)} is {m.group(2)}. If you'd like a different charm, "
                "please send its number from the chart.", language)
            if not await send_charm_chart(cfg, customer, reply):
                await send_wa(cfg, customer, reply)
            return
    if understood.get("charm") and product.get("_no_charm") and "logo" not in understood["charm"].lower():
        understood.pop("charm")  # Rule: this product takes no charm (a number they send is never saved as one)
        if not changes and not (understood.get("product_name") or understood.get("notes")):
            await send_wa(cfg, customer, await localize_reply(NO_CHARM_REPLY, language))
            return
    names_now = understood.get("product_name") or current["product_name"]
    charms_now = moved_charms(current["product_name"], current["charm"], names_now)  # each charm stays with its name
    if understood.get("charm") and kinds:
        takes = [k for k, i in enumerate(kinds) if cat.takes_charm(i) or "logo" in understood["charm"].lower()]
        found = on_rows([kinds[k] for k in takes], [rows[k]["charm"] or "" for k in takes], understood["charm"], said) if takes else None
        if found:
            on_items["charm"] = [found[0][takes.index(k)] if k in takes else rows[k]["charm"] or "" for k in range(len(kinds))]
        elif takes:
            unclear["charm"] = understood.pop("charm")
            if "product_name" not in unclear:  # only the items that take a charm
                all_names = " | ".join(f"{item_label(kinds[k])}: {rows[k]['product_name'] or '-'}" for k in takes)
    elif understood.get("charm"):  # a charm per name; "Vrushali 44" changes only hers
        full = join_charms(names_now, charms_now, understood["charm"], said, items)
        if full is None:
            unclear["charm"] = understood.pop("charm")
        else:
            understood["charm"] = full
    elif charms_now != current["charm"]:
        understood["charm"] = charms_now
    if understood.get("colour") and "|" in current["colour"] and not kinds:
        full = join_charms(names_now, current["colour"], understood["colour"], said, items, charm=False)
        if full is None:
            unclear["colour"] = understood.pop("colour")
        else:
            understood["colour"] = full
    ask = await which_one(all_names if kinds else names_now, unclear, language)
    if understood.get("charm") and off_chart(understood["charm"]):
        understood.pop("charm")
        ask = "\n\n".join(filter(None, (ask, await localize_reply(OFF_CHART_REPLY, language))))
    if understood.get("charm") and "|" not in understood["charm"]:
        picked, options = charms.resolve(understood["charm"])
        if picked:
            understood["charm"] = picked
        elif options and len([n for n in options if n not in charms_out()]) == 1:
            understood["charm"] = charms.label(next(n for n in options if n not in charms_out()))
        elif options:  # "change to crown": ask which number
            options = [n for n in options if n not in charms_out()] or options
            understood.pop("charm")
            ask = "\n\n".join(filter(None, (ask, f"Which one? Please send the charm number: {', '.join(map(str, options[:-1]))} or {options[-1]}.")))
    out_note = ""
    if out_in(understood.get("charm") or ""):  # Rule: an out-of-stock charm is never saved; ask for another
        nums, people, places = out_in(understood["charm"]), name_parts(names_now), []
        if len(people) > 1 and len(understood["charm"].split(" | ")) == len(people):
            understood["charm"], places = without_out(understood["charm"], current["charm"])
            if set(understood["charm"].split(" | ")) == {"-"}:
                understood.pop("charm")
        else:
            understood.pop("charm")
        out_note = await localize_reply(charm_out_note(nums, [people[i] for i in places]), language)
    for k in ("product_name", "charm", "colour", "quantity", "caption"):
        v = (understood.get(k) or "").strip()
        if k in on_items:
            continue
        if k == "product_name":
            v = capitalize_engraving_name(v)
        elif k == "caption":
            v = clean_caption(v)
        if v and v != current[k]:
            changes[k] = whole(v, KEEP[k])
    if another_piece(current, changes, said):
        # Rule: "Blue purse: 20, Ram" then "Lavender purse: 9, Aradhana" on a 2-piece order is the second piece's
        # details: they are added after the first, never written over them
        for k in ("product_name", "charm", "colour"):
            changes[k] = f"{current[k] or '-'} | {changes.get(k) or '-'}"
        if not current["quantity"].strip():
            changes["quantity"] = "2"
        names_now = changes["product_name"]
    note, added = (understood.get("notes") or "").strip(), []
    tags = re.findall(r"Item:\s*([^;]+)", note, re.I)
    if tags:  # "Passport cover is also there": another item of the combo gets its own row, never a note on this one
        note = "; ".join(x for x in (p.strip() for p in note.split(";")) if x and not re.match(r"Item:", x, re.I))
        have = [i for r in rows for i in order_names.items_of(dict(r))]
        for item in dict.fromkeys(i for t in tags for i in cat.items_in(t)):
            if any(order_names.same_item(item, h) for h in have):
                continue
            if len(rows) < 2:
                note = "; ".join(filter(None, (note, f"Also: {item_label(item)}")))
                continue
            charm = next((r["charm"] for r in rows if r["charm"]), "") if cat.takes_charm(item) else ""
            await insert_order({"order_id": order["order_id"], "product_name": current["product_name"], "charm": charm, "colour": order["colour"],
                                "notes": f"Item: {item_label(item)}", "source": "whatsapp", "channel": order["channel"], "customer_phone": customer,
                                "order_date": order["order_date"].isoformat() if order["order_date"] else None})
            have.append(item)
            added.append(f"{item_label(item)}: {current['product_name'] or '-'}" + (f", charm {charm}" if charm else ""))
    on_rows_now: Dict[str, Dict[str, str]] = {}  # each row's own new name and charm
    for col, values in on_items.items():
        for k, value in enumerate(values):
            if col == "charm" and value and "|" not in value:
                got = resolve_charm_text(value)
                value = got[0] if got and not got[1] else rows[k][col] or ""
                value = rows[k][col] or "" if out_in(value) else value
            if value and value != (rows[k][col] or ""):
                on_rows_now.setdefault(rows[k]["id"], {})[col] = whole(value, KEEP[col])
    if (changes or added or on_rows_now or unclear) and bulk_talk(said, history, order) and not SAVED_ORDER_RE.search(said):
        # Rule: talk about a NEW or bulk order ("27 piece hai", "mix colours kar dena") never changes the saved order;
        # the team answers it (price, names, colours of the new pieces).
        await flag_staff_inquiry(order["channel"], customer, "additional_quantity", said, order["order_id"])
        reply = await localize_reply(BULK_REPLY, language)
        await send_wa(cfg, customer, fill_template(reply, {"order_id": order["order_id"]}))
        return
    if changes.get("quantity") and len(rows) > 1 and changes["quantity"].strip() == str(len(rows) + len(added)):
        changes.pop("quantity")  # "4 items" in a 4-in-1 combo counts its items, not how many of this one
    if note and note.lower() not in current["notes"].lower():
        changes["notes"] = whole(f"{current['notes']}; {note}" if current["notes"] else note, KEEP_NOTES)
    out_note = "\n\n".join(filter(None, (out_note, ask)))
    if on_rows_now:
        for row_id, new in on_rows_now.items():
            await db().execute(f"UPDATE orders SET {', '.join(f'{c} = ${i + 2}' for i, c in enumerate(new))} WHERE id = $1", row_id, *new.values())
        for col in ("charm", "product_name"):
            told = " | ".join(f"{item_label(k)}: {on_rows_now[r['id']][col]}" for k, r in zip(kinds, rows) if col in on_rows_now.get(r["id"], {}))
            added = [f"{_FIELD_TITLES[col]}: {told}"] * bool(told) + added
    if added and not changes:
        head = fill_template(await localize_reply(_follow_up_reply, language), {"order_id": order["order_id"]})
        await send_wa(cfg, customer, "\n\n".join(filter(None, (answer, head + "\n" + "\n".join(added), out_note))))
        return
    if changes:
        cols = list(changes)
        await db().execute(f"UPDATE orders SET {', '.join(f'{c} = ${i + 2}' for i, c in enumerate(cols))} WHERE id = $1",
                           order["id"], *[changes[c] for c in cols])
        box = await settle_boxes(order["channel"], customer, order["order_id"], {r["id"]: r["product_name"] for r in rows}) \
            if "product_name" in changes else {"names": {}, "waiting": "", "note": ""}
        if order["id"] in box["names"]:  # different names in one box of pencils
            changes["product_name"] = box["names"][order["id"]]
        out_note = "\n\n".join(filter(None, (out_note, box["note"] and await localize_reply(box["note"], language))))
        told = {**changes, "product_name": box_names.told(changes.get("product_name", ""), box["waiting"])}
        head = fill_template(await localize_reply(_follow_up_reply, language), {"order_id": order["order_id"]})
        lines = "\n".join(f"{_FIELD_TITLES[c]}: {charms_by_name(names_now, changes[c]) if c == 'charm' else told[c]}" for c in cols)
        lines = "\n".join([lines, *added])
        msg = "\n\n".join(filter(None, (answer, f"{head}\n{lines}", out_note)))
        # Owner: a change made in the form is confirmed with the "Edit details" button again
        if not (any(ln.strip() == "Order form" for ln in said.splitlines()) and len(msg) <= 1000 and await send_order_form(
                cfg, customer, msg, order["order_id"], changes.get("product_name", current["product_name"]),
                changes.get("charm", current["charm"]), edit=True)):
            await send_wa(cfg, customer, msg)
        if box["waiting"]:
            await ask_extra_payment(cfg, customer, order["order_id"], language)
        return
    if out_note:
        await send_wa(cfg, customer, "\n\n".join(filter(None, (answer, out_note))))
        return
    if action == "answer" and answer:
        await send_wa(cfg, customer, answer)
        return
    if detect_ids(text):  # they sent the same Order ID again
        await send_wa(cfg, customer, fill_template(await localize_reply(_saved_reply, language), {"order_id": order["order_id"]}))

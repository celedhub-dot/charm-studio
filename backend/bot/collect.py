"""Collecting an order's details, over one message or several: which order it is, its Order ID, the set, the name and the charm.
Each step gets the message and says whether it answered it."""
import re
from typing import Dict

import box_names
import catalogue as cat
import order_form
from core import PARTIAL_SOURCES, db, row_dict
from order_ids import bad_od_id, detect_ids, ids_match, norm_id
from ai import ai_ready
from whatsapp import send_wa
from pieces import KEEP, capitalize_engraving_name, combo_names, keep_emojis, name_parts, piece_charms, whole
from orders import settle_boxes
from bot.words import (
    CHANGE_RE, FEWER_FOLLOWUPS, SKIP_WORDS, STEP_KEYS, S_CODE_REPLY, WHICH_ORDER, fill_template,
)
from bot.language import _updated_order_reply, localize_reply
from bot.charm import apply_charm, charm_out_note
from bot.extra_pens import save_extra_pens, settle_pens, with_pen_names
from bot.product import (
    FULL_ID_RE, ONLY_ITEMS_RE, PRODUCT_NOTE_RE, SET_ONLY_RE, apply_item_answers, apply_product, chat_product, choose_set,
    box_size, item_answer_text, item_answers, not_a_charm, pick_set, product_context, professional_keychain, set_from_words,
)
from bot.details import (
    DETAIL_KEYS, UPSERT_CONV_SQL, all_given, fill_late_details, missing_questions, next_step, numbered_reply, pattern_details,
    prompt_for_details, step_filled,
)
from bot.screenshots import SCREENSHOT_NOTE, save_extracted_order
from bot.form import form_set_rows, save_form_sets, sets_text, shop_menu
from bot.which_order import (
    OLDER_ORDER_RE, ORDER_ID_CHANGED_RE, S_CODE_RE, misread_pair, move_to_new_id, open_orders, settle_order_id,
    too_short_for_id,
)
from bot.reading import schedule_read
from bot.ask_ai import ai_bot_turn
from bot.payment import ask_extra_payment
from bot.follow_up import follow_up
from bot.message import Message
from bot.keep_names import for_ai, join_charms, join_names, moved_charms, which_one

NEW_ORDER_RE = re.compile(r"\b(?:new|another|second|2nd|one more|ek aur|dusra)\s+order\b", re.I)


async def saved_order(msg: Message) -> bool:
    """Rule: once this customer's order is saved, later messages are changes, extra instructions, questions or chat. The bot
    never restarts the order or asks for the Order ID again (unless they send a different ID / a new order)."""
    cfg, biz, customer, conv, known, last = msg.cfg, msg.biz, msg.customer, msg.conv, msg.known, msg.last_outbound
    msg.conv_id = (conv["fields"] or {}).get("order_id") if conv else ""
    if known and last and last["source"] == "bot" and detect_ids(msg.cleaned) and not msg.conv_id:
        asked_about = {norm_id(i) for i in detect_ids(last["body"])}
        if len(asked_about) > 1 and norm_id(known["order_id"]) in asked_about and not re.sub(r"[\W\d_]|OD", "", msg.cleaned, flags=re.I):
            # their answer to "Which order is this for?": read it together with the change they asked for
            asked = next((m["body"] for m in reversed(msg.history) if m["direction"] == "in" and CHANGE_RE.search(m["body"] or "")), "")
            msg.cleaned = f"{asked}\n{msg.cleaned}" if asked else msg.cleaned
    cleaned = msg.cleaned
    other_ids = [i for i in detect_ids(cleaned) if not bad_od_id(i) and (not known or norm_id(i) != norm_id(known["order_id"]))]
    msg.waiting_orders = [] if msg.conv_id or other_ids else await open_orders(biz, customer, known)
    if not known:
        return False
    if OLDER_ORDER_RE.search(cleaned) or detect_ids(cleaned):
        msg.waiting_orders = []  # they named the saved order
    if len(msg.waiting_orders) == 1 and known["product_name"] and CHANGE_RE.search(cleaned):
        # Rule: a change while a second order is open: ask which order, never guess
        ask = await localize_reply(WHICH_ORDER, msg.language)
        await send_wa(cfg, customer, f"{ask}\n{msg.waiting_orders[0]['order_id']}\n{known['order_id']}")
        return True
    if len(other_ids) == 1 and ORDER_ID_CHANGED_RE.search(cleaned) and not msg.conv_id:
        await move_to_new_id(cfg, customer, known, other_ids[0], msg.language)
        return True
    if not other_ids and not msg.conv_id and not msg.s_code and not msg.waiting_orders and not NEW_ORDER_RE.search(cleaned):
        if conv:  # a half-started intake after the order was saved: drop it
            await db().execute("DELETE FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2", biz, customer)
        await follow_up(cfg, customer, known, cleaned, msg.history, msg.language)
        return True
    return False


async def start_details(msg: Message) -> bool:
    biz, customer, cleaned = msg.biz, msg.customer, msg.cleaned
    is_new = msg.conv is None
    fields: Dict[str, str] = dict(msg.conv["fields"] or {}) if msg.conv else {}
    if len(msg.waiting_orders) == 1 and not fields.get("order_id"):
        # Rule: their order is already here (its screenshot or ID came earlier): the name and charm go on it
        row = msg.waiting_orders[0]
        is_new = False
        if not any(fields.get(k) for k in ("_product", "_no_charm", "_items")):
            fields = {**await chat_product(biz, customer), **fields}
        fields["order_id"] = row["order_id"]
        for k in ("product_name", "charm", "colour", "quantity"):
            if row[k] and not fields.get(k):
                fields[k] = row[k]
    typed = list(dict.fromkeys(i for i in detect_ids("\n".join(
        ln for ln in cleaned.splitlines() if not ln.startswith(SCREENSHOT_NOTE))) if not bad_od_id(i)))
    if (msg.conv_id and fields.get("product_name") and len(typed) == 1 and len(detect_ids(cleaned)) == 1
            and not ids_match(typed[0], msg.conv_id) and not misread_pair(typed[0], msg.conv_id)
            and not ORDER_ID_CHANGED_RE.search(cleaned)):
        # Rule: another Order ID starts another order. The first one is already in Orders with what they gave for it,
        # and its name never moves to the new one.
        await save_draft(biz, customer, fields)
        fields = {"_guide_sent": "yes"} if fields.get("_guide_sent") else {}
    for m in PRODUCT_NOTE_RE.finditer(cleaned):  # read from an order screenshot
        apply_product(fields, m.group(1).strip(), seen=m.group(2) or "")
    msg.is_new, msg.fields = is_new, fields
    return False


async def photo(msg: Message) -> bool:
    fields, logo_now = msg.fields, False
    if any(line.strip() == "[photo]" for line in msg.cleaned.splitlines()) and fields.get("order_id") \
            and fields.get("_logo_ok") and not fields.get("charm"):
        fields["charm"] = "logo: sent as image"  # a keychain logo sent as a photo (alone or with other messages)
        logo_now = True
    if msg.photo_only:
        if logo_now:
            await db().execute(UPSERT_CONV_SQL, msg.biz, msg.customer, next_step(fields), fields)
            return not all_given(fields)
        return not msg.s_code  # a photo that isn't an order screenshot: nothing to answer
    return False


async def find_order_id(msg: Message) -> bool:
    fields = msg.fields
    ids = detect_ids(msg.cleaned)  # order IDs by pattern (also from a screenshot note): works with or without an AI key
    bad_ids = [i for i in ids if bad_od_id(i)]  # Rule: OD + a wrong digit count (misread / mistyped) is never saved
    msg.ids = ids = [i for i in ids if not bad_od_id(i)]  # a correct ID typed in the same messages wins
    if bad_ids and not ids and not fields.get("order_id"):
        fields["_bad_id"] = "yes"
    if order_form.quantity(msg.cleaned):  # a form for 2 or more sets: its sets are kept until the order is saved
        fields["_sets"] = msg.cleaned
        msg.cleaned = order_form.first_set(msg.cleaned)
    # the customer's own words: a screenshot note gives the order ID and product only, never the name or charm
    msg.said = "\n".join(ln for ln in msg.cleaned.splitlines()
                         if not ln.startswith(SCREENSHOT_NOTE) and ln.strip() != "[photo]").strip()
    # Rule: an Order ID your staff typed in this chat counts (they read it from the customer's screenshot)
    partial = fields.get("order_id") and not FULL_ID_RE.fullmatch(fields["order_id"].replace(" ", ""))
    if (not fields.get("order_id") or partial) and not ids:  # a partial ID (from older chats) is replaced too
        for m in reversed(msg.history):
            staff_ids = [i for i in detect_ids(m["body"]) if FULL_ID_RE.fullmatch(i)] if m["direction"] == "out" \
                and m.get("source") in ("staff", "phone_app") else []
            if partial:
                staff_ids = [i for i in staff_ids if norm_id(fields["order_id"]) in norm_id(i)]
            if staff_ids:  # only a complete ID (staff sometimes type part of it first)
                fields["order_id"] = staff_ids[0]
                break
    return False


async def choose_from_sets(msg: Message) -> bool:
    fields, said = msg.fields, msg.said
    # Rule: a cut-off screenshot title that fits several sets: the customer's reply picks one ("2", "wallet and pen")
    if fields.get("_set_choices") and said:
        picked = pick_set(said, fields) or set_from_words(said, fields)
        if picked:
            choose_set(fields, picked)
            if SET_ONLY_RE.fullmatch(said):  # the whole message was the choice: never read "2" as a charm or name
                step = next_step(fields)
                if missing_questions(fields).strip() if FEWER_FOLLOWUPS else step < len(STEP_KEYS):
                    await db().execute(UPSERT_CONV_SQL, msg.biz, msg.customer, step, fields)
                    await prompt_for_details(msg.cfg, msg.customer, fields, step, msg.language)
                    return True
                # Rule: the name and charm came before the set was known: nothing left to ask, save the order now
                msg.choice_only, said = True, ""
    # Rule: item-wise answers ("Wallet pr 47", "Purse pr 100NU SAINI") pick the set and fill each item's name and charm
    answers = item_answers(said) if said and not msg.choice_only and (fields.get("_set_choices") or fields.get("_items")) else []
    if answers:
        apply_item_answers(fields, answers)
        said = item_answer_text(said)
        msg.cleaned = item_answer_text(msg.cleaned) or msg.cleaned
        msg.choice_only = msg.choice_only or not said  # nothing else in the message: never re-read it as a name or charm
    msg.said = said
    return False


async def product_from_words(msg: Message) -> bool:
    fields, said = msg.fields, msg.said
    # Rule: the product can also come from the customer's own words ("CA keychain", "wallet")
    if not fields.get("_product"):
        for txt in [said] + [m["body"] for m in reversed(msg.history) if m["direction"] == "in"]:
            words = cat.own_words(txt or "")
            if txt is said and fields.get("product_name") and re.fullmatch(r"\W*rakhis?\W*", said, re.I):
                words = said  # the name is there already: their answer to "Which product did you order?"
            if words and len(words) < 300 and not words.startswith(SCREENSHOT_NOTE) and cat.items_in(words):
                apply_product(fields, words, from_words=True)
                break
    # Rule: "I ordered only key chain" corrects the item list (the bot never keeps asking for an item they didn't buy)
    said_items = cat.items_in(cat.own_words(said)) if said and len(said) < 300 else []
    if said_items and fields.get("_items") and ONLY_ITEMS_RE.search(said):
        kept = [i for i in fields["_items"].split(",") if i in said_items
                or (i.endswith("keychain") and any(s.endswith("keychain") for s in said_items))]
        if kept and len(kept) < len(fields["_items"].split(",")):
            names = combo_names(fields)
            apply_product(fields, said, from_words=True)
            kept_name = next((names[i] for i in kept if names.get(i)), "")
            if kept_name:
                fields["product_name"] = kept_name  # the name they already gave for the item they did buy
    return False


async def read_details(msg: Message) -> bool:
    fields, said, cleaned = msg.fields, msg.said, msg.cleaned
    step = next_step(fields)
    asked = STEP_KEYS[step] if step < len(STEP_KEYS) else ""  # nothing left to ask: every detail is there already
    # labelled details ("name AARAV", "charm no 5") and replies laid out like the shop's numbered list (no AI needed)
    labelled = {**pattern_details(said), **numbered_reply(said, shop_menu(msg.history))} if said else {}
    if not msg.is_new and asked == "notes" and set(labelled) == {"notes"} and not re.search(r"\bnotes?\b", said, re.I):
        labelled = {}  # answering "Any notes?": keep the whole reply ("gift wrap please"), not just the keyword
    # With an AI key, the AI reads every message in context (any wording, language, several details or a
    # correction). Without one, or if it finds nothing, fall back to patterns and the step-by-step answer.
    reads = ai_ready() and not msg.choice_only
    turn = await ai_bot_turn(cleaned, None if msg.is_new else asked or None, fields, msg.history, msg.language,
                             product_context(fields) + for_ai(fields.get("product_name", ""), _pieces(fields))) if reads else None
    if reads and not turn:
        await schedule_read(msg.biz, msg.customer)  # the AI didn't answer: the chat is read again, so no detail is lost
    understood, action, msg.answer = turn if turn else (None, "", "")
    msg.labelled, msg.understood = labelled, understood
    # A reference ID in a status question identifies the subject; it isn't a new intake.
    if action == "answer" and not (set(understood) - {"order_id"}):
        await send_wa(msg.cfg, msg.customer, msg.answer)
        return True
    # an order ID (typed or read from a screenshot) is never ignored, and neither is a message that completes the order
    # (e.g. "Kada" naming the product: nothing else is needed, so it's saved even if the AI chose to stay quiet)
    if ((action == "silent" and not msg.ids) or (msg.courtesy and not understood)) \
            and not (all_given(fields) and fields.get("order_id")):
        return True
    return not turn and msg.has_outbound and not msg.ids and not labelled and ("?" in cleaned or msg.is_new)


async def take_details(msg: Message) -> bool:
    fields, said, ids, understood, labelled = msg.fields, msg.said, msg.ids, msg.understood, msg.labelled
    step = next_step(fields)
    # extra pens (Rs 40 each) are kept with the order being collected and saved on it with the details
    pens, not_extra = settle_pens(fields.get("_extra_pens", ""), understood.pop("extra_pens", "") if understood else "", said, msg.history)
    # names the AI took for extra pens: they are for the pens of this order
    several = len([i for i in (fields.get("_items") or "").split(",") if i]) > 1
    names = with_pen_names(fields.get("product_name") or "", (understood or {}).get("product_name") or "", not_extra, several)
    if names:
        understood["product_name"] = names
    if pens is not None:
        fields["_extra_pens"] = pens
    if understood is not None and not understood and not ids:
        # The AI found no order details (off-topic, a question, "thanks"...): save nothing; the bot simply
        # asks its current question again below, so it never strays from taking the order.
        pass
    elif understood:
        await _take_understood(msg)
    elif len(said.split()) >= 6:
        _fill_in(msg, labelled)
        if not labelled and not ids and not msg.is_new and STEP_KEYS[step:step + 1] == ["notes"]:
            fields["notes"] = whole(said, KEEP["notes"])  # a long answer to "Any notes?" (never a whole sentence as an ID/name/charm)
    elif any(not step_filled(fields, k) for k in labelled):
        _fill_in(msg, labelled)  # a short message with labelled details still missing, e.g. "name AARAV, heart charm"
    elif msg.is_new and not re.search(r"\d", msg.cleaned):
        pass  # first contact with a short non-ID message: just greet below
    else:
        _take_plain_answers(msg)
    return False


def _fill_in(msg: Message, found: Dict[str, str]) -> None:
    """Details that are still missing; what was given before stays."""
    fields = msg.fields
    for k, v in found.items():
        if k in DETAIL_KEYS and not fields.get(k) and (v or k == "notes"):
            fields[k] = v
    if msg.ids and not fields.get("order_id"):
        fields["order_id"] = msg.ids[0]


def _pieces(fields: Dict[str, str]) -> int:
    """How many pieces the order being collected has (0: not known, or a combo, whose quantity may count its items)."""
    qty = (fields.get("quantity") or "").strip()
    return int(qty) if qty.isdigit() and "," not in (fields.get("_items") or "") else 0


async def _take_names(msg: Message) -> None:
    """Names, charms and notes next to the ones given before: a later message adds to them or corrects one, it never
    takes the place of all of them. A filled form gives the whole order again."""
    fields, new, said = msg.fields, msg.understood, msg.said
    if any(ln.strip() == "Order form" for ln in said.splitlines()):
        return
    items = [i for i in (fields.get("_items") or "").split(",") if i]
    names, charm = fields.get("product_name") or "", fields.get("charm") or ""
    unclear: Dict[str, str] = {}  # not clear which piece it is for: asked, and nothing is written over
    if names and new.get("product_name"):
        full = join_names(names, new["product_name"], said, _pieces({**fields, **new}), more=True, items=items)
        if full is None:
            unclear["product_name"] = new.pop("product_name")
        else:
            new["product_name"] = full
            charm = moved_charms(names, charm, full)
            names = full
    if charm and new.get("charm"):
        full = join_charms(names, charm, new["charm"], said, items)
        if full is None:
            unclear["charm"] = new.pop("charm")
        else:
            new["charm"] = full
    elif charm != (fields.get("charm") or ""):
        new["charm"] = charm
    if fields.get("colour") and new.get("colour") and len(name_parts(names)) > 1:
        full = join_charms(names, fields["colour"], new["colour"], said, items, charm=False)
        if full is None:
            unclear["colour"] = new.pop("colour")
        else:
            new["colour"] = full
    old, note = fields.get("notes") or "", new.get("notes") or ""
    if old not in ("", "-") and note and old.casefold() not in note.casefold():  # "-": no notes
        new["notes"] = old if note == "-" or note.casefold() in old.casefold() else whole(f"{old}; {note}", KEEP["notes"])
    msg.answer = "\n\n".join(filter(None, (msg.answer, await which_one(names, unclear, msg.language))))


async def _take_understood(msg: Message) -> None:
    fields, understood = msg.fields, msg.understood
    # (a colour the customer states is kept for any product, e.g. a silver kada; the bot only never asks for one)
    if understood.get("product_name"):
        understood["product_name"] = box_names.tidy_all(keep_emojis(understood["product_name"], msg.said), bool(box_size(fields)))
    if fields.get("_no_charm") and "logo" not in (understood.get("charm") or "").lower():
        understood.pop("charm", None)  # Rule: no charm on keychains, pens, bracelets... ("CA" there is part of the name)
    if understood.get("charm") and not_a_charm(understood["charm"]):
        understood.pop("charm")  # "Keychain", "N/A", "Doctor keychain": a product or "none", never a charm
        if not fields.get("_product"):
            fields["_no_charm"] = "yes"
    if S_CODE_RE.fullmatch(understood.get("order_id", "") or "x"):
        understood.pop("order_id")
    await _take_names(msg)
    for k, v in understood.items():
        fields[k] = v  # the AI only returns what this message says, so a new value is a correction
    if msg.ids and not fields.get("order_id"):
        fields["order_id"] = msg.ids[0]


def _take_plain_answers(msg: Message) -> None:
    """Plain answers. Several lines (or several quick messages read together) answer the next questions in turn."""
    fields = msg.fields
    if not msg.said:
        _fill_in(msg, {})  # only a screenshot: take its order ID
    for line in [ln.strip() for ln in msg.said.splitlines() if ln.strip()]:
        step = next_step(fields)
        if step >= len(STEP_KEYS):
            break
        current = STEP_KEYS[step]
        line_ids = detect_ids(line)
        if current == "order_id":
            if line_ids:
                fields["order_id"] = line_ids[0]
            elif re.fullmatch(r"(?=[\w-]*\d)[A-Za-z0-9_-]{8,}", line):
                fields["order_id"] = line  # an ID in a format we don't know: take it as typed
            else:
                break  # e.g. "ok": the bot simply asks for the Order ID again
        elif current == "notes" and line.lower().strip(" !.") in SKIP_WORDS:
            fields["notes"] = ""
        elif current in ("product_name", "charm") and (len(line.split()) > 5 or "?" in line):
            break  # a sentence or question isn't a name/charm: ask again instead of saving it
        elif current == "product_name" and fields.get(current):  # one name of a combo or a list is still missing
            fields[current] = join_names(fields[current], line, line, _pieces(fields), more=True,
                                         items=[i for i in (fields.get("_items") or "").split(",") if i]) or fields[current]
        else:
            fields[current] = line


async def check_order_id(msg: Message) -> bool:
    fields = msg.fields
    if fields.get("order_id") and too_short_for_id(fields["order_id"]):
        fields.pop("order_id")  # Rule: a phone number ("AB9000012345") is never an Order ID; the bot asks for it again
    if fields.get("order_id") and bad_od_id(fields["order_id"]):
        fields.pop("order_id")  # Rule: OD + 17/19 digits never matches a label: use a correct ID from the messages, or ask
        if msg.ids:
            fields["order_id"] = msg.ids[0]
        else:
            fields["_bad_id"] = "yes"
    if fields.get("order_id"):
        fields.pop("_bad_id", None)
        fields["order_id"] = await settle_order_id(msg.biz, msg.customer, fields["order_id"])
    return False


async def late_details(msg: Message) -> bool:
    """Details for an order that is already saved."""
    cfg, biz, customer, conv, fields, language = msg.cfg, msg.biz, msg.customer, msg.conv, msg.fields, msg.language
    if fields.get("_set_choices") or fields.get("_set_staff") or (fields.get("_items") and not step_filled(fields, "product_name")):
        return False  # Rule: never "details updated" while the set is unanswered or an item has no name: the bot asks instead
    if not msg.ids and re.search(r"\b(?:new|another|second)\s+order\b", msg.cleaned, re.I):
        return False
    if conv and not fields.get("order_id") and any((conv["fields"] or {}).get(k) for k in DETAIL_KEYS):
        return False
    late, out_note = dict(fields), ""
    apply_charm(late)
    if late.get("_charm_out"):  # an out-of-stock charm is never saved: the other details are, and we ask for another
        out_note = await localize_reply(charm_out_note([int(n) for n in late["_charm_out"].split(",")],
                                                       [n for n in (late.get("_charm_out_for") or "").split(" | ") if n]), language)
        if late.get("_charm_keep") and set(late["_charm_keep"].split(" | ")) != {"-"} and len(name_parts(late.get("product_name") or "")) > 1:
            late["charm"] = late["_charm_keep"]
    else:
        late = fields
    before = {r["id"]: r["product_name"] for r in await db().fetch(
        "SELECT id, product_name FROM orders WHERE channel=$1 AND customer_phone=$2 AND product_name LIKE '% pencil%'", biz, customer)} if box_names.PIECES else {}
    updated = await fill_late_details(biz, customer, late, corrections=(msg.understood or msg.labelled) if msg.ids else ())
    if not updated:
        return False
    shown = await save_form_sets(biz, customer, updated["order_id"], fields.get("_sets") or "")
    if shown:
        out_note = "\n\n".join(filter(None, (sets_text(shown), shown["check"], out_note)))
    box = {"waiting": "", "note": shown.get("note", "")} if shown else await settle_boxes(biz, customer, updated["order_id"], before)
    if box["note"]:
        out_note = "\n\n".join(filter(None, (out_note, await localize_reply(box["note"], language))))
    if conv:
        await db().execute("DELETE FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2", biz, customer)
    template = await localize_reply(_updated_order_reply, language)
    confirmation = fill_template(template, {"order_id": updated["order_id"]})
    if fields.get("_extra_pens"):
        out_note = "\n\n".join(filter(None, (out_note, await save_extra_pens(row_dict(updated), fields["_extra_pens"], language))))
    await send_wa(cfg, customer, "\n\n".join(filter(None, (msg.answer, confirmation, out_note))))
    if shown and shown.get("extra") or box["waiting"]:
        await ask_extra_payment(cfg, customer, updated["order_id"], language)
    return True


async def names_on_the_order(msg: Message) -> bool:
    """The waiting order can hold names the bot was not told in this talk (read while staff were in the chat). What the
    customer sends now goes next to them, by the same rules as any later message; it never takes their place."""
    fields, oid = msg.fields, msg.fields.get("order_id") or ""
    if not oid or not fields.get("product_name") or fields.get("_row") == oid:
        return False
    fields["_row"] = oid  # from here on the bot knows them, so it can also take one away when the customer says so
    if fields.get("_sets") or any(ln.strip() == "Order form" for ln in msg.said.splitlines()):
        return False  # the form gives every name
    row = await db().fetchrow(
        "SELECT product_name, charm FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
        "AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3 ORDER BY created_at LIMIT 1",
        msg.biz, msg.customer, norm_id(oid))
    if not row or len(name_parts(row["product_name"] or "")) < 2 or row["product_name"] == fields["product_name"]:
        return False
    before, msg.understood = msg.understood, {k: fields[k] for k in ("product_name", "charm") if fields.get(k)}
    fields.update(product_name=row["product_name"], charm=row["charm"] or "")
    await _take_names(msg)
    fields.update(msg.understood)
    msg.understood = before
    fields.pop("_charm_ok", None)
    if not fields["charm"]:
        fields.pop("charm")
    return False


async def finish_details(msg: Message) -> bool:
    fields, said = msg.fields, msg.said
    if fields.get("_charm_pick") and not fields.get("charm") and said:
        picked = [int(x) for x in re.findall(r"\b\d{1,2}\b", said) if x in fields["_charm_pick"].split(",")]
        if picked:  # "3" after "Which crown? 2, 3 or 4"
            fields["charm"] = str(picked[0])
    professional_keychain(fields, [said] + [m["body"] for m in msg.history if m["direction"] == "in"])
    if fields.get("order_id"):
        fields["order_id"] = re.sub(r"^\s*OD(?=\d{8})", "", fields["order_id"], flags=re.I)  # numbers only, like the saved orders
    apply_charm(fields)  # chart charm -> "52 (Om)"; "crown" -> ask 2, 3 or 4
    return False


async def ask_what_is_missing(msg: Message) -> bool:
    biz, customer, fields = msg.biz, msg.customer, msg.fields
    step = next_step(fields)
    if msg.s_code and not fields.get("order_id"):
        msg.answer = "\n\n".join(filter(None, (msg.answer, await localize_reply(S_CODE_REPLY, msg.language))))
        fields.pop("_guide_sent", None)  # show the Order ID picture again
    await db().execute(UPSERT_CONV_SQL, biz, customer, step, fields)
    # Rule: once the Order ID is known it's in Orders straight away ("in progress"), so staff and Label Studio see
    # it even if the customer stops replying; the bot fills in the rest when it arrives.
    # Each detail is saved as it comes: a name is never kept waiting for the charm.
    await save_draft(biz, customer, fields)
    if not fields.get("order_id") and fields.get("product_name") and await open_orders(biz, customer):
        await schedule_read(biz, customer)  # several orders are open: the whole chat tells which one the name is for
    await prompt_for_details(msg.cfg, customer, fields, step, msg.language, msg.answer)
    return True


async def save_draft(label: str, customer: str, fields: Dict[str, str]) -> None:
    """Put what the bot has so far on the order ("in progress"). A correction replaces the earlier draft value;
    an order that is already complete is never touched."""
    oid = fields.get("order_id") or ""
    if not oid or oid.startswith("wa-") or S_CODE_RE.fullmatch(oid) or bad_od_id(oid):
        return
    got = {k: whole(fields.get(k), KEEP[k]) for k in ("product_name", "charm", "colour", "quantity") if fields.get(k)}
    if fields.get("_charm_pick"):
        got.pop("charm", None)  # "crown" fits several numbers: not a charm yet
    sets = form_set_rows(fields["_sets"], []) if fields.get("_sets") else []
    if len(sets) == 1 and sets[0]["product_name"]:  # a form for several sets: every name, not only Set 1's
        got.update({k: sets[0][k] for k in ("product_name", "charm") if sets[0][k]}, quantity=str(order_form.quantity(fields["_sets"])))
    row = await save_extracted_order(label, customer, {"order_id": oid, "source": "pending", **got})
    if row and row.get("source") in PARTIAL_SOURCES:
        if got.get("product_name"):
            got["product_name"] = capitalize_engraving_name(got["product_name"])
        if got.get("charm"):
            got["charm"] = piece_charms(got.get("product_name") or row.get("product_name") or "", got["charm"])
        changed = {k: v for k, v in got.items() if v != (row.get(k) or "")}
        if changed:
            sets = ", ".join(f"{k}=${i}" for i, k in enumerate(changed, 2))
            await db().execute(f"UPDATE orders SET {sets} WHERE id=$1", row["id"], *changed.values())

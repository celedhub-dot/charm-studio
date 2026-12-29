"""The details of an order in a chat: what is still missing, asking for it, the order form, and reading a typed answer without AI."""
import re
from typing import Any, Dict, List

from fastapi import HTTPException

from core import BOT_RULE, ORDER_SELECT, chat_platform, chat_rule_mode, db, log
from order_ids import detect_ids, parse_order_date
from whatsapp import _cache_media, send_payload, send_wa, wa_upload
from pieces import KEEP, KEEP_NOTES, capitalize_engraving_name, combo_names, item_label, name_parts, piece_charms, whole
from form_sync import form_data, order_form_id
from bot.keep_names import fill_charms, grown_list, join_charms, join_names, moved_charms, pieces_of
from bot.words import (
    BAD_ID_QUESTION, BAD_ID_QUESTION_MEESHO, COMBO_NAME_QUESTION, FEWER_FOLLOWUPS, GUIDE_NOTE, ID_GUIDE_NOTE,
    ORDER_ID_GUIDE, ORDER_ID_GUIDE_MEESHO, PIECE_CHARM_QUESTION, PRODUCT_QUESTION, SET_STAFF_REPLY, SKIP_WORDS,
    STEP_KEYS, TEAM_HANDOFF, bot_question, bot_text, screenshot_again,
)
from bot.language import localize_reply
from bot.team import flag_staff_inquiry
from bot.charm import charm_out_note, send_charm_chart


def missing_questions(fields: Dict[str, str]) -> str:
    lines = []
    for key in STEP_KEYS:
        if key == "notes" or step_filled(fields, key):
            continue
        if key == "order_id" and fields.get("_bad_id"):
            lines.append(BAD_ID_QUESTION_MEESHO if chat_platform.get() == "Meesho" else BAD_ID_QUESTION)
        elif key == "product_name" and fields.get("_set_staff"):
            continue  # staff confirm the set (the bot already told the customer)
        elif key == "product_name" and fields.get("_items"):
            names = combo_names(fields)
            missing = [i for i in fields["_items"].split(",") if not names.get(i)]
            lines.append(COMBO_NAME_QUESTION + "\n" + "\n".join(f"{item_label(i)} -" for i in missing))
        elif key == "charm" and not fields.get("_product") and not fields.get("charm"):
            # product unknown: a kada, pen or metal keychain takes no charm, so find the product first.
            # While the Order ID is missing, the first question already asks for the order screenshot (it shows the product).
            if not step_filled(fields, "order_id"):
                continue
            lines.append(screenshot_again() if not fields.get("_shot_asked") and not chat_rule_mode.get() else PRODUCT_QUESTION)
        elif key == "charm" and fields.get("_charm_out"):
            lines.append(charm_out_note([int(n) for n in fields["_charm_out"].split(",")],
                                        [n for n in (fields.get("_charm_out_for") or "").split(" | ") if n]))
        elif key == "charm" and fields.get("_charm_pick"):
            nums = fields["_charm_pick"].split(",")
            lines.append(f"Which one? Please send the charm number: {', '.join(nums[:-1])} or {nums[-1]} (see the charm chart).")
        elif key == "charm" and not fields.get("_items") and len(name_parts(fields.get("product_name") or "")) > 1:
            lines.append(PIECE_CHARM_QUESTION + "\n" + "\n".join(f"{n} -" for n in name_parts(fields["product_name"])))
        else:
            lines.append(bot_text(f"ask_{key}"))
    return "\n".join(lines)


async def send_order_guide(cfg, customer, caption, note=GUIDE_NOTE):
    caption = "\n\n".join(filter(None, (note, caption)))  # so customers don't take the sample product for their own order
    guide = ORDER_ID_GUIDE_MEESHO if chat_platform.get() == "Meesho" and ORDER_ID_GUIDE_MEESHO.is_file() else ORDER_ID_GUIDE
    if len(caption) > 1024 or not guide.is_file():
        return False
    try:
        data = guide.read_bytes()
        media_id = await wa_upload(cfg, data, "image/jpeg", guide.name)
        _cache_media(media_id, data, "image/jpeg")
        response = await send_payload(
            cfg, customer, {"messaging_product": "whatsapp", "to": customer, "type": "image",
                            "image": {"id": media_id, "caption": caption}},
            kind="image", text=caption, source="bot",
            media={"media_id": media_id, "media_mime": "image/jpeg", "media_name": guide.name},
        )
        if response.is_success:
            await db().execute("UPDATE wa_contacts SET guide_sent_at = now() WHERE number_label=$1 AND customer_phone=$2",
                               cfg["logical_id"], customer)
        return response.is_success
    except (OSError, HTTPException) as exc:
        log.warning("Could not prepare Order ID guide: %s", type(exc).__name__)
    return False


async def prompt_for_details(cfg, customer, fields, step, language="", answer=""):
    question = missing_questions(fields) if FEWER_FOLLOWUPS else bot_question(step)
    question = await localize_reply(question, language)
    if question.strip() and await asked_twice(cfg, customer, question.strip(), fields, language):
        return
    if answer:
        question = answer + "\n\n" + question
    if fields.get("_set_staff") and not fields.get("_set_flagged"):
        # Rule: the set can't be told from the picture or the items named: staff confirm it, the bot says so once
        await flag_staff_inquiry(cfg["logical_id"], customer, "order_problem",
                                 f"Which set was ordered? {fields['_set_staff']}; no listing set fits. "
                                 f"Details so far: {fields.get('product_name') or '-'}; charm {fields.get('charm') or '-'}",
                                 fields.get("order_id", ""))
        fields["_set_flagged"] = "yes"
        await db().execute(UPSERT_CONV_SQL, cfg["logical_id"], customer, step, fields)
        question = "\n\n".join(filter(None, (await localize_reply(SET_STAFF_REPLY, language), question)))
    if not question.strip():
        return  # Rule: nothing to ask, never send an empty message (WhatsApp refuses it)
    last = await db().fetchrow(
        "SELECT body, direction FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND (body<>'' OR direction='in') "
        "ORDER BY created_at DESC, id DESC LIMIT 1", cfg["logical_id"], customer)
    if last and last["direction"] == "out" and question.strip() in (last["body"] or ""):
        return  # Rule: the same question is never sent twice in a row with no customer message in between
    # the Order ID example picture: only while the Order ID is missing, and at most once per customer
    shown_before = fields.get("_guide_sent") or await db().fetchval(
        "SELECT guide_sent_at IS NOT NULL FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", cfg["logical_id"], customer)
    # Owner (23 Dec 2026): under the BOT Rule the Order ID example goes with every Order ID ask
    if not step_filled(fields, "order_id") and (chat_rule_mode.get() or not shown_before) \
            and await send_order_guide(cfg, customer, question, ID_GUIDE_NOTE if chat_rule_mode.get() else GUIDE_NOTE):
        fields["_guide_sent"] = "yes"
        await db().execute(UPSERT_CONV_SQL, cfg["logical_id"], customer, step, fields)
        return
    # Rule (BOT Rule sheet): once the Order ID is in, the order form (Single / Combo, item, name and charm), once
    # a filled form never gets the form back: only what is still missing is asked (e.g. a charm that isn't a number)
    from_form = (fields.get("_product") or "").lstrip().startswith("Order form")
    if step_filled(fields, "order_id") and fields.get("_form_sent") != fields.get("order_id") and order_form_id(cfg) \
            and not from_form and not await form_sent_for(cfg["logical_id"], customer, fields.get("order_id", "")) and await send_order_form(
                cfg, customer, await localize_reply(BOT_RULE.get("form_text") or question, language), fields.get("order_id", ""),
                fields.get("product_name", ""), fields.get("charm", "")):
        fields["_form_sent"] = fields.get("order_id", "")
        await db().execute(UPSERT_CONV_SQL, cfg["logical_id"], customer, step, fields)
        return
    # the charm chart: with the charm question (products that take a charm), once per customer
    if step_filled(fields, "order_id") and not step_filled(fields, "charm") and fields.get("_product"):
        chart_before = await db().fetchval(
            "SELECT charm_chart_sent_at IS NOT NULL FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", cfg["logical_id"], customer)
        if not chart_before and await send_charm_chart(cfg, customer, question):
            return
    await send_wa(cfg, customer, question)
    if not fields.get("_shot_asked") and screenshot_again() in (missing_questions(fields) if FEWER_FOLLOWUPS else ""):
        fields["_shot_asked"] = "yes"  # asked once; next time it asks which product
        await db().execute(UPSERT_CONV_SQL, cfg["logical_id"], customer, step, fields)


async def asked_twice(cfg, customer, question: str, fields: Dict[str, str], language: str) -> bool:
    """Owner (19 Dec 2026): the bot never asks the same question a 3rd time while the customer says something else
    ("Kaunsa charm chahiye?" after "name change karwana hai"): the chat goes to the team instead, said once."""
    biz = cfg["logical_id"]
    rows = await db().fetch(
        "SELECT body FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' AND body<>'' "
        "AND status<>'failed' AND created_at > now() - interval '6 hours' ORDER BY created_at DESC, id DESC LIMIT 2",
        biz, customer)
    handoff = await localize_reply(TEAM_HANDOFF, language)
    if rows and handoff.strip() in (rows[0]["body"] or ""):
        return True  # already handed to the team: wait for them
    if len(rows) < 2 or not all(question in (r["body"] or "") for r in rows):
        return False
    await flag_staff_inquiry(biz, customer, "human_request",
                             f"The bot asked twice and the customer said something else: {question[:300]}",
                             fields.get("order_id", ""))
    await send_wa(cfg, customer, handoff)
    return True


# Reading the details without AI (the AI, when a key is set, understands any wording; these are the backup).
# Only labelled details are taken ("name AARAV", "heart charm", "charm no 5", "colour black", "qty 2"),
# or a reply laid out like the shop's own numbered list, so a plain answer to the bot's question is never misread.
_DETAIL_STOP = re.compile(
    r"\s*(?:[,;.|/\n]|\b(?:and|with|aur|charms?|notes?|note|order|id|colou?r|qty|quantity|plz|please|thanks?|thank\s+you)\b|\d{5,}).*$",
    re.I | re.S,
)
_PRINT_RE = re.compile(r"\b(?:print|likhna|likho|emboss)\s*(?:the\s+name\s*)?[:=\-]?\s*(?P<v>[^\n,;]+)", re.I)
_NAME_RE = re.compile(
    r"(?<!my\s)(?<!mera\s)\b(?:embossed\s+name|name\s+to\s+be\s+embossed|name|naam)"
    r"(?:\s+(?:is|hai|to\s+print|on\s+(?:the\s+)?(?:product|charm|keychain|bracelet|wallet|item)))?\s*[:=\-]?\s*(?P<v>[^\n,;]+)",
    re.I,
)
_CHARM_LABEL_RE = re.compile(r"\bcharms?\b\s*(?:is\b|hai\b|[:=-])?\s*(?P<v>[^\s,;.|/][^\n,;|/]*)", re.I)
_CHARM_BEFORE_RE = re.compile(r"\b(?:(?P<adj>red|pink|blue|gold|golden|silver|black|white|green|purple|rose|small|big|mini)\s+)?(?P<v>[A-Za-z]+)\s+charms?\b", re.I)
_NOTES_RE = re.compile(r"\bnotes?\s*(?:is|are|hai|:|=|-)?\s*(?P<v>[^\n]*)", re.I)
_COLOURS = ("black|brown|tan|blue|navy|red|maroon|green|pink|grey|gray|white|beige|purple|yellow|orange|gold|golden|silver|"
            "cream|peach|wine|olive|teal|coffee|camel|multicolou?r")
_COLOUR_LABEL_RE = re.compile(r"\b(?:colou?r|rang)\s*(?:is\b|hai\b|[:=-])?\s*(?P<v>[A-Za-z][A-Za-z ]{0,24})", re.I)
_COLOUR_BEFORE_RE = re.compile(rf"\b(?P<v>{_COLOURS})\s+(?:colou?r|rang)\b", re.I)
_QTY_RE = re.compile(r"\b(?:qty|quantity|qnty)\s*(?:is\b|hai\b|[:=.-])?\s*(?P<v>\d{1,3})\b|\b(?P<v2>\d{1,3})\s*(?:pcs|pieces?|qty|quantity)\b", re.I)
_NOT_A_CHARM = {"a", "an", "the", "my", "any", "which", "what", "one", "this", "that", "your", "with", "and", "want", "need",
                "of", "for", "same", "other", "wala", "konsa", "kaunsa", "name", "would", "should", "do", "kaun", "chahiye", "select"}
_NOT_A_NAME = {"", "should", "what", "is", "please", "plz", "of", "on", "to", "be", "embossed"}
DETAIL_KEYS = ["order_id", "product_name", "colour", "charm", "quantity", "notes", "caption"]


def _clean_value(v: str) -> str:
    return _DETAIL_STOP.sub("", v).strip(" :-'\"*")


def gives_details(text: str) -> bool:
    """The message holds a name or a charm besides whatever else it says: "Name Asha", a numbered list, a line "5"."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return bool({"product_name", "charm"} & set(pattern_details(text or ""))) or len(lines) > 1 and any(
        re.fullmatch(r"(?:charm\s*)?(?:no\.?\s*)?\d{1,2}|\d{1,2}\s*[.):\-]\s*[^\W\d].*", x, re.I) for x in lines)


def pattern_details(text: str) -> Dict[str, str]:
    """Details the customer labelled in their message (works without an AI key)."""
    found: Dict[str, str] = {}
    charm = ""
    m = _CHARM_LABEL_RE.search(text)
    if m:
        raw = re.sub(r"^(?:no\.?|number|num|#|nu?mber)\s*[:=-]?\s*", "", m.group("v").strip(), flags=re.I)
        charm = raw.split()[0] if raw[:1].isdigit() else _clean_value(raw)  # "charm no 5" -> 5 (kept as sent)
        if charm.split()[:1] and charm.split()[0].lower() in _NOT_A_CHARM:
            charm = ""  # "charm would you like", "charm name ..." aren't charm names
    if not charm:
        for m in _CHARM_BEFORE_RE.finditer(text):
            if m.group("v").lower() not in _NOT_A_CHARM | {"no", "number"}:
                charm = " ".join(x for x in (m.group("adj"), m.group("v")) if x)
                break
    if charm:
        found["charm"] = charm[:40]

    m = _COLOUR_LABEL_RE.search(text) or _COLOUR_BEFORE_RE.search(text)
    if m:
        colour = _clean_value(m.group("v"))
        if colour and colour.split()[0].lower() not in {"select", "which", "konsa", "kaunsa", "any", "what"}:
            found["colour"] = colour[:30]

    m = _QTY_RE.search(text)
    if m:
        found["quantity"] = m.group("v") or m.group("v2")

    m = _PRINT_RE.search(text) or _NAME_RE.search(text)
    if m:
        name = _clean_value(m.group("v"))
        for other in (charm, found.get("colour", "")):
            if other and name.lower().endswith(" " + other.lower()):
                name = name[: -len(other) - 1].strip()  # "name AARAV heart charm" -> AARAV
        if name.lower() not in _NOT_A_NAME and len(name) <= 40:
            found["product_name"] = name

    m = _NOTES_RE.search(text)
    if m:
        note = m.group("v").strip(" :-'\"")
        found["notes"] = "" if note.lower().strip(" .!") in SKIP_WORDS else whole(note, KEEP["notes"])
    elif re.search(r"\bgift[\s-]?wrap", text, re.I):
        found["notes"] = "gift wrap"
    return found


_MENU_LINE_RE = re.compile(r"^\s*(\d{1,2})\s*[-.):]\s*(.+)$")


def menu_from_shop_message(body: str) -> List[str]:
    """The fields a shop message asks for, in its numbered order ("1 - ORDER ID / 2 - Name on wallet / 3 - Colour")."""
    keys: List[str] = []
    for line in body.splitlines():
        m = _MENU_LINE_RE.match(line)
        if not m:
            continue
        label = m.group(2).lower()
        key = ("order_id" if re.search(r"order\s*id", label) else "product_name" if re.search(r"name|emboss", label)
               else "colour" if re.search(r"colou?r", label) else "charm" if "charm" in label
               else "quantity" if re.search(r"qty|quantity", label) else "")
        if key and key not in keys:
            keys.append(key)
        if len(keys) >= 6:
            break
    return keys if len(keys) >= 2 else []


def numbered_reply(text: str, menu: List[str]) -> Dict[str, str]:
    """A reply laid out like the shop's numbered list: "1 - 1234_1 / 2 - AARAV / 3 - 5"; or the same values one per
    line with no numbers, when there's one line per field and the first is an order ID."""
    if not menu:
        return {}
    out: Dict[str, str] = {}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    numbered = [(int(m.group(1)), m.group(2).strip()) for m in map(_MENU_LINE_RE.match, lines) if m]
    if len(numbered) >= 2:
        for n, value in numbered:
            if 1 <= n <= len(menu):
                value = re.sub(r"^(?:order\s*id|name|colou?r|charm(?:\s*(?:no\.?|number))?|qty|quantity)\s*[:=-]?\s*", "", value, flags=re.I)
                if value:
                    out[menu[n - 1]] = whole(value, KEEP[menu[n - 1]])
    elif len(lines) == len(menu) and detect_ids(lines[0]) and menu[0] == "order_id":
        for key, value in zip(menu, lines):
            out[key] = detect_ids(value)[0] if key == "order_id" and detect_ids(value) else whole(value, KEEP[key])
    if "order_id" in out and detect_ids(out["order_id"]):
        out["order_id"] = detect_ids(out["order_id"])[0]
    return out


def step_filled(fields: Dict[str, str], key: str) -> bool:
    if key == "product_name" and fields.get("_set_staff"):
        return False  # staff confirm the set before the order is saved
    if key == "charm" and fields.get("_no_charm"):
        return True  # pens, bracelets, rakhis, chains, metal keychains: no charm number
    if key == "product_name" and fields.get("_no_name"):
        return True  # belts: nothing to personalise
    if key == "product_name" and fields.get("_items"):
        names = combo_names(fields)
        return all(names.get(i) for i in fields["_items"].split(","))  # combos: a name for every item
    if key not in fields:
        return False
    return key == "notes" or bool(fields[key])  # notes may be answered as empty


def next_step(fields: Dict[str, str]) -> int:
    for i, k in enumerate(STEP_KEYS):
        if not step_filled(fields, k):
            return i
    return len(STEP_KEYS)


def all_given(fields: Dict[str, str]) -> bool:
    """Nothing is left to ask (the notes are only asked with follow-ups on)."""
    step = next_step(fields)
    return step >= len(STEP_KEYS) or (FEWER_FOLLOWUPS and STEP_KEYS[step] == "notes")


FORM_MARK = "\U0001F4CB Order form sent (Fill details)"
EDIT_MARK = "\U0001F4CB Order form sent (Edit details)"  # Owner: the saved order's confirmation, with a button to edit it
NEW_CHAT_HOURS = 12  # Rule (BOT Rule sheet): no message in the chat for this long: the next one starts a new chat


async def form_sent_for(biz: str, customer: str, order_id: str) -> bool:
    """Rule (BOT Rule sheet): the form goes once per order (Chats shows each one with its Order ID)."""
    if not order_id:
        return False
    return bool(await db().fetchval(
        "SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' AND status<>'failed' "
        "AND position($3 in body) > 0 AND position($4 in body) > 0 LIMIT 1", biz, customer, FORM_MARK, order_id))


async def send_order_form(cfg: Dict[str, Any], to: str, question: str, order_id: str, product_name: str = "",
                          charm: str = "", edit: bool = False) -> bool:
    """The order form with the bot's question as its text, the Order ID and anything already typed filled in
    (the customer checks or changes it in the form). Chats shows the message with a mark that the form went."""
    flow_id = order_form_id(cfg)
    if not flow_id:
        return False
    if not order_id and not edit:  # Owner (23 Dec 2026): the form opens on the Order ID: show where to find it
        await send_order_guide(cfg, to, "", ID_GUIDE_NOTE)
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "interactive",
            "interactive": {"type": "flow", "body": {"text": question[:1000]},
                            "action": {"name": "flow", "parameters": {
                                "flow_message_version": "3", "flow_token": "order-form", "flow_id": flow_id,
                                "flow_cta": "Edit details" if edit else "Fill details", "flow_action": "navigate",
                                "flow_action_payload": {"screen": "ORDER", "data": form_data(cfg, order_id, product_name, charm)}}}}}
    mark = (EDIT_MARK if edit else FORM_MARK) + (f" \u00b7 Order ID {order_id}" if order_id else "")
    resp = await send_payload(cfg, to, body, kind="text", text=f"{question}\n\n{mark}", source="bot")
    return resp.status_code < 300


UPSERT_CONV_SQL = """
INSERT INTO wa_conversations (business_number_id, customer_phone, step, fields, started_at, updated_at)
VALUES ($1, $2, $3, $4, now(), now())
ON CONFLICT (business_number_id, customer_phone)
DO UPDATE SET step = EXCLUDED.step, fields = EXCLUDED.fields, updated_at = now()
"""


def _next_to_saved(order: Any, new: Dict[str, Any], corrections: Any) -> List[str]:
    """New names, charms and notes for an order that has some already. Changes `new` to what is saved: a correction of one
    name changes that one, a longer list takes the place of a shorter one, a note is added; what can't be placed goes in
    the notes for staff, never lost. Returns the details that may be written over the saved ones."""
    names, charm, unclear, grown = order["product_name"] or "", order["charm"] or "", [], []
    given_names, given_charm, full = new.get("product_name") or "", new.get("charm") or "", ""
    if names and given_names:
        full = join_names(names, given_names, "", pieces_of(order)) if "product_name" in corrections else \
            grown_list(order, given_names, new.get("quantity"))
        if full is None:
            unclear.append(f"Check name: {new.pop('product_name')}")
        elif full != names:
            new["product_name"] = full
            grown.append("product_name")
        elif "product_name" in corrections:
            new.pop("product_name")  # all of them are saved already
    now = new["product_name"] if "product_name" in grown or not names and given_names else names
    moved = moved_charms(names, charm, now)
    if charm and (given_charm or moved != charm):
        full = moved if not given_charm else join_charms(now, moved, given_charm) if "charm" in corrections else \
            fill_charms(now, moved, given_names, given_charm)
        if full is None:
            unclear.append(f"Check charm: {new.pop('charm')}")
        elif full != charm:
            new["charm"] = full
            grown.append("charm")
    old, note = order["notes"] or "", "; ".join(filter(None, (new.get("notes") if "notes" in corrections else "", *unclear)))
    if note:
        new["notes"] = old if note.casefold() in old.casefold() else whole("; ".join(filter(None, (old, note))), KEEP_NOTES)
        grown.append("notes")
    return grown


async def fill_late_details(label, customer, fields, *, corrections=()):
    """Fill blanks on a uniquely identified order; without an ID conflicting details need clarification."""
    oid = re.sub(r"^OD(?=\d{8})", "", (fields.get("order_id") or "").strip(), flags=re.I)  # compared without Flipkart's OD
    columns = ("product_name", "charm", "colour", "quantity", "notes", "order_date", "caption")
    supplied = {k: fields[k] for k in columns if fields.get(k)}
    if "product_name" in supplied:
        supplied["product_name"] = capitalize_engraving_name(supplied["product_name"])
    if not supplied:
        return None
    if "order_date" in supplied:
        supplied["order_date"] = parse_order_date(supplied["order_date"])
        if not supplied["order_date"]:
            del supplied["order_date"]
    async with db().acquire() as conn, conn.transaction():
        rows = await conn.fetch(
            f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND source NOT IN ('screenshot','pending') "
            "AND ($3='' OR regexp_replace(upper(replace(trim(order_id),'-','_')),'^OD(?=[0-9])','')=upper(replace($3,'-','_'))) "  # OD or not
            "ORDER BY id LIMIT 2 FOR UPDATE", label, customer, oid)
        if len(rows) != 1:
            return None
        order = rows[0]
        grown = _next_to_saved(order, supplied, corrections if oid else ())
        if not oid and any(k not in grown and order[k] and str(order[k]).strip().casefold() != str(v).strip().casefold()
                           for k,v in supplied.items()):
            return None
        changes = {k: v for k, v in supplied.items() if v != order[k] and (not order[k] or k in grown or oid and k in corrections)}
        if not changes:
            return order if oid else None
        if "charm" in changes or "product_name" in changes:
            charm = changes.get("charm", order["charm"])
            tidy = piece_charms(changes.get("product_name", order["product_name"]), charm, order["charm"])
            if tidy != charm:
                changes["charm"] = tidy
        assignments = ", ".join(f"{k}=${i}" for i,k in enumerate(changes,2))
        return await conn.fetchrow(f"UPDATE orders SET {assignments} WHERE id=$1 RETURNING {ORDER_SELECT}",
                                   order["id"], *changes.values())

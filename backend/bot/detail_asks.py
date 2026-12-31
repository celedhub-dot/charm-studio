"""Asking for a detail that is missing when the label is made, and taking the customer's answer."""
import re
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import box_names
import catalogue as cat
import charms
import order_names
from core import ORDER_COLUMNS, ORDER_SELECT, active_numbers, db, log, now_utc, one_line, row_dict
from whatsapp import bot_stays_out, is_group_chat, send_wa
from labels import label_details
from orders import settle_boxes
from pieces import KEEP, KEEP_PIECE, item_label, whole
from bot.words import fill_template
from bot.language import chat_language, localize_reply
from bot.names_list import LABELLED_RE, NAME_PART_RE, OK_RE, OTHER_PART_RE, SAMPLE_NAME_RE, SIDED_RE, TALK_RE, read_list, shared_side, sides_of, with_sides
from bot.details import send_order_form
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import form_saved
from bot.reading import schedule_read
from bot.payment import ask_extra_payment


DETAILS_ASK_DAYS = 4  # a request for missing details is answered within this many days
_NO_CHARM_RE = re.compile(r"\b(?:no|without|bina)\s+charms?\b|\bcharms?\s+(?:nahi|nahin|nhi|not\s+needed|mat)\b|\bkoi\s+charm\s+nahi\b", re.I)
SAMPLE_LINES = 5  # how many lines of a long answer the check message writes out as an example


def details_ask_text(order_id: str, entries: List[Dict[str, Any]]) -> str:
    """The items of the customer's SKU with what we have, and what is still needed (one message)."""
    lines = [f"Hi! We are preparing your order {order_id}. Please check the details for each item:"]
    for k, e in enumerate(entries, 1):
        bits = ([f"Name: {e['name']}"] if e["name"] else []) + ([f"Charm: {e['charm']}"] if e["charm"] else [])
        bits += ["Name: ?" if n == "name" else "Charm number: ?" for n in e["need"]]
        many = f" ({e['pieces']} pieces)" if e.get("pieces", 1) > 1 else ""
        lines.append(f"{k}. {e['label']}{many} - " + (", ".join(bits) or "nothing to print") + ("" if e["need"] else " ✅"))
    waiting = [k for k, e in enumerate(entries) if e["need"]]
    if waiting:
        first = entries[waiting[0]]
        sample = " , ".join("your name" if n == "name" else "charm number" for n in first["need"])
        lines.append("")
        if len(waiting) > 1 and any(order_names.same_item(first["item"], entries[k]["item"]) for k in waiting[1:]):
            # several pieces of the same item: only the number says which one a name is for
            lines.append(f"{len(waiting)} names are missing. Please send them with their numbers, like this:")
            lines += [f"{k + 1} - {sample}" for k in waiting[:SAMPLE_LINES]]
            if len(waiting) > SAMPLE_LINES:
                lines.append(f"(and so on, up to {waiting[-1] + 1})")
        else:
            lines.append("Please send the missing details like this:")
            lines.append(f"{first['label']} - {sample}")
            if first.get("pieces", 1) > 1:
                lines.append(f"You can send one name for all {first['pieces']} pieces, or {first['pieces']} names, one on each line.")
        lines.append("You can send letters, numbers or a photo / logo. If anything above is wrong, send the correct details.")
    # Rule (Master Prompt): names / charms beyond what the set includes are Rs 20 each
    extra = [(e["label"], f"name {x}") for e in entries for x in e.get("extra_names", [])] + \
            [(e["label"], f"charm {x}") for e in entries for x in e.get("extra_charms", [])]
    asked: Dict[str, List[str]] = {}
    for label, what in extra:  # one name for the diary and the pen of a set is one extra name
        label = re.sub(r" \((?:Set )?\d+\)$", "", label)
        if label not in asked.setdefault(what, []):
            asked[what].append(label)
    extra = [(" + ".join(labels), what) for what, labels in asked.items()]
    if extra:
        lines.append("")
        lines.append("You sent more than your set includes:")
        lines += [f"- {label}: extra {what}" for label, what in extra]
        if any(e.get("not_caption") for e in entries):
            lines.append("Your product is not a Caption passport cover: each cover includes 1 name and 2 charms.")
        lines.append(f"Each extra name or charm is ₹20 (total ₹{20 * len(extra)}). To add them, please pay with the QR code we "
                     "send next and share the payment screenshot here. To change your details instead, please edit the form. "
                     "Without the payment, your order is made with the included ones.")
    return "\n".join(lines)


def _masked(entries: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """The entries with {v1}, {v2}... for every name and charm, and what they stand for: a reply is translated without the
    customer's own words, so they stay letter by letter as they wrote them."""
    kept: Dict[str, str] = {}
    entries = [{**e, "name": e.get("in_box") or e["name"]} for e in entries]  # a box of pencils: each name with its number

    def keep(value: str) -> str:
        if value and value not in kept.values():
            kept[f"v{len(kept) + 1}"] = value
        return next(("{" + k + "}" for k, v in kept.items() if v == value), value)

    return [{**e, "name": keep(e["name"]), "charm": keep(e["charm"]), "extra_names": [keep(x) for x in e.get("extra_names") or []],
             "extra_charms": [keep(x) for x in e.get("extra_charms") or []]} for e in entries], kept


async def ask_in_language(order_id: str, entries: List[Dict[str, Any]], language: str) -> str:
    masked, kept = _masked(entries)
    return fill_template(await localize_reply(details_ask_text(order_id, masked), language), kept)


async def saved_in_language(order_id: str, entries: List[Dict[str, Any]], language: str) -> str:
    """The thanks once every detail is there, with all of them for the customer to check."""
    masked, kept = _masked(entries)
    several = len({e["label"] for e in entries}) < len(entries)
    lines = [(f"{k}. " if several else "") + f"{e['label']} - " + ", ".join(x for x in (e["name"], f"Charm: {e['charm']}" if e["charm"] else "") if x)
             for k, e in enumerate(masked, 1) if e["name"] or e["charm"]]
    text = f"Thank you! Your details for order {order_id} are saved:\n" + "\n".join(lines)
    return fill_template(await localize_reply(text, language), kept)


async def send_detail_asks(asks: List[Dict[str, Any]]) -> int:
    """Rule: at label download, an order (matched by its Order ID) whose SKU items lack a name / charm gets one message
    listing every item with the details we have and asking for the rest. Only in the 24-hour reply window, where the
    bot works (not paused, not a group or saved contact), and once a day per order."""
    sent = 0
    for a in asks:
        try:
            cfg = next((c for c in active_numbers() if c["logical_id"] == a["channel"]), None)
            if not cfg or (cfg.get("bot_mode") or "ask") != "ask" or is_group_chat(a["phone"]) or await bot_stays_out(a["phone"]):
                continue
            c = await db().fetchrow(
                "SELECT bot_paused_at, window_inbound_at, details_ask, details_ask_at FROM wa_contacts "
                "WHERE number_label=$1 AND customer_phone=$2", a["channel"], a["phone"])
            if not c or c["bot_paused_at"] or not c["window_inbound_at"] or c["window_inbound_at"] < now_utc() - timedelta(hours=23, minutes=50):
                continue
            old = c["details_ask"] if isinstance(c["details_ask"], dict) else {}
            if old.get("order_id") == a["order_id"] and c["details_ask_at"] and c["details_ask_at"] > now_utc() - timedelta(days=1):
                continue  # asked today already
            await db().execute("UPDATE wa_contacts SET details_ask=$3, details_ask_at=now() WHERE number_label=$1 AND customer_phone=$2",
                               a["channel"], a["phone"], {"order_id": a["order_id"], "entries": a["entries"],
                                                          **({"label": a["label"]} if a.get("label") else {})})
            language = await chat_language(a["channel"], a["phone"], "")
            text = await ask_in_language(a["order_id"], a["entries"], language)
            extras = any(e.get("extra_names") or e.get("extra_charms") for e in a["entries"])
            # Owner (24 Dec 2026): more than the SKU takes: pay for the extras (QR) or edit the form
            if not (extras and len(text) <= 1000 and await send_order_form(
                    cfg, a["phone"], text, a["order_id"], *await form_saved(a["channel"], a["phone"], a["order_id"]), edit=True)):
                await send_wa(cfg, a["phone"], text)
            sent += 1
            if extras:
                await ask_extra_payment(cfg, a["phone"], a["order_id"], language)
        except Exception:  # noqa: BLE001
            log.exception("Asking for missing details failed for order %s", a.get("order_id"))
    return sent


def _charm_value(v: str) -> str:
    v = re.sub(r"^\s*(?:(?:charm|logo)\b\s*)?(?:(?:no|number|num)\b\.?|#)?[\s:=\-–.]*", "", v or "", flags=re.I).strip(" ,.")
    m = re.fullmatch(r"(\d{1,2})(?:\s*\(.*\))?", v)
    if m:
        try:
            return charms.label(int(m.group(1)))
        except Exception:  # noqa: BLE001
            return m.group(1)
    return charms.resolve(v)[0] or v  # "advocate charm" -> 55 (Advocate)


# "Charm No - 3", "Charm number: 53", "Charm :- advocate charm", "logo 9": a charm, never a name ("Charm 48: Daksh" isn't one)
_CHARM_PART_RE = re.compile(
    r"(?:^|[,;|\s]+)(?:charm|logo)\s*(?:(?:no|number|num)\b\.?|#)?\s*(?:"
    r"[:=\-–.]*\s*(?P<n>\d{1,2}(?:\s*\(.*\))?)[^\w\s]*(?:\s+[^\w\s]+)*|[:=\-–]+\s*(?P<w>[^\d\s?][^?]{0,39}|\?))\s*$", re.I)


def parse_detail_reply(said: str, entries: List[Dict[str, Any]]) -> Dict[int, Dict[str, str]]:
    """The customer's answers to the item list: "Metal Keychain - Asha", "2. Asha", "Pen pe Ravi", "Wallet - Asha, charm 5",
    the list itself sent back filled in, or a plain answer when only one item is missing. Names are kept as written
    (letters, numbers, a vehicle number), without the words "Name:" / "Charm No:" around them. For an order of several
    pieces the message is read as a list of names (bot/names_list.py)."""
    pending = [k for k, e in enumerate(entries) if e["need"]]
    got: Dict[int, Dict[str, str]] = {}
    if len(pending) == 1 and box_names.pieces_in(entries[pending[0]]["item"]):  # "Asha 5 pencils, Ravi 5 pencils" for one box
        names = box_names.names_in(box_names.tidy_all(" | ".join(ln for ln in said.splitlines() if ln.strip()), True))
        if names and all(box_names.split(x)[1] for x in names[1:]) and box_names.counted(names):
            return {pending[0]: {"name": whole(" | ".join(names), KEEP["product_name"])}}
    labelled: set = set()  # items whose name came with "Name:"

    def find(left: str) -> Optional[int]:
        left = left.strip().lower()
        if re.fullmatch(r"\d{1,2}", left) and 1 <= int(left) <= len(entries):
            return int(left) - 1
        items = cat.items_in(left)
        hits = [k for k, e in enumerate(entries) if (items and any(order_names.same_item(i, e["item"]) for i in items))
                or (len(left) >= 3 and (left in e["label"].lower() or e["label"].lower() in left))]
        waiting = [k for k in hits if entries[k]["need"]]
        return hits[0] if len(hits) == 1 else waiting[0] if len(waiting) == 1 else None

    def put(k: int, v: str, out: Dict[str, str]) -> None:
        e, v = entries[k], re.sub(r"[\s✅]+$", "", v).strip().strip("\"'")
        head = re.match(r"(.{1,40}?)\s*[:=\-–]\s*(.+)$", v)
        if head and not LABELLED_RE.match(v) and e["label"].lower() == head.group(1).strip().lower():
            v = head.group(2)  # "1. MK Wallet - Name: Asha": the item's own label isn't part of the name
        if not v:
            return
        if _NO_CHARM_RE.search(v):
            out["charm"] = "-"
            v = _NO_CHARM_RE.sub("", v).strip(" ,.-")
        m = _CHARM_PART_RE.search(v)
        if m:
            value = (m.group("n") or m.group("w")).strip()
            only = not v[:m.start()].strip(" ,")
            if value != "?" and not SAMPLE_NAME_RE.fullmatch(value) and not (only and "charm" not in e["need"] and not e["charm"]):
                out["charm"] = _charm_value(value)  # (an item that takes no charm: the bot answers as usual)
            v = v[:m.start()].strip(" ,")
        v = re.sub(r"\s*,\s*charm\s*(?:no|number)\.?\s*$", "", v, flags=re.I)  # our example's "charm number", left unfilled
        named = bool(NAME_PART_RE.match(v))
        v = NAME_PART_RE.sub("", v).strip(" ,")
        if not v or SAMPLE_NAME_RE.fullmatch(v) or OTHER_PART_RE.match(v):
            return
        if not named and "charm" in e["need"] and "name" not in e["need"]:
            out.setdefault("charm", _charm_value(v))
        elif not named and "charm" in e["need"] and "charm" not in out and re.fullmatch(r"\d{1,2}", v):
            out["charm"] = _charm_value(v)  # a bare 1-2 digit number while the charm is missing: the charm
        elif named or k not in labelled:  # "Name - Asha", then "Todays order": the labelled name stays
            out["name"] = whole(v, KEEP_PIECE)
            if named:
                labelled.add(k)

    listed = read_list(said, entries)
    for k, names in (listed or {}).items():
        each: List[Dict[str, str]] = []
        for g in names:
            one: Dict[str, str] = {}
            for part in ("text", "front", "back"):
                if g[part]:
                    labelled.discard(k)
                    put(k, g[part], one)
                    g[part] = one.pop("name", "")
            if any(g[part] for part in ("text", "front", "back")):
                name = with_sides(g, entries[k]["name"], shared_side(entries, entries[k]["item"]))
                if name is None:
                    return {}  # which side of the piece it is for isn't clear: never guessed
                one["name"] = name
            each.append(one)
        joined = {}
        if any(x.get("name") for x in each):
            joined["name"] = whole(" | ".join(x.get("name") or "-" for x in each), KEEP["product_name"])
        given = [x.get("charm", "-") for x in each]
        if any(x.get("charm") for x in each):
            joined["charm"] = given[0] if len(set(given)) == 1 else " | ".join(given)
        got[k] = joined

    last: Optional[int] = None
    for line in [ln.strip() for ln in (said or "").splitlines() if ln.strip()] if listed is None else []:
        if OTHER_PART_RE.match(line):
            continue
        half, under = SIDED_RE.match(line), last if last is not None else pending[0] if len(pending) == 1 else None
        if half and under is not None:  # "Keychain - Front: Asha", then "Back: Ravi" on the next line: one piece's two sides
            put(under, half.group(2), got.setdefault(under, {}).setdefault(half.group(1).lower(), {}))
            last = under
            continue
        m = None if LABELLED_RE.match(line) else \
            re.match(r"(\d{1,2})\s*[.)]\s*(.+)$", line) or \
            re.match(r"(.{1,40}?)\s*(?:[:=\-–]|\s(?:pe|pr|par|per|on|ke\s+liye)\s)\s*(.+)$", line, re.I)
        k = find(m.group(1)) if m else None
        if k is not None:
            put(k, m.group(2), got.setdefault(k, {}))
            last = k
        elif last is not None and LABELLED_RE.match(line):
            put(last, line, got.setdefault(last, {}))  # "Diary: Asha", then "Charm number: 53" on the next line: the same item
        elif len(pending) == 1 and not OK_RE.fullmatch(line) and "?" not in line and len(line) <= 80 \
                and (LABELLED_RE.match(line) or not TALK_RE.search(line)):
            put(pending[0], line, got.setdefault(pending[0], {}))
    for k, vals in got.items():  # what we already have, sent back to us, isn't a change
        e = entries[k]
        halves = {x: vals.pop(x, {}).get("name", "") for x in ("front", "back")}
        g = sides_of(vals.get("name", ""))
        g.update({x: v for x, v in halves.items() if v})
        if listed is None and any(halves.values()) and g["text"]:  # "Asha", then "Back: Ravi"
            g["back" if halves["front"] else "front"], g["text"] = g["text"], ""
        if listed is None and any(g.values()) and (g["front"] or g["back"] or order_names.front_back(e["name"])):
            vals["name"] = with_sides(g, e["name"], ("", "")) or vals.get("name") or f"Back: {g['back']}"
        if vals.get("name") == e["name"]:
            vals.pop("name", None)
        if vals.get("charm") and e["charm"] and _charm_value(e["charm"]) == vals["charm"]:
            vals.pop("charm")
    return {k: v for k, v in got.items() if v}


def add_piece(names_value: str, charm_value: str, old: str, name: str, charm: str, at: Optional[int] = None,
              of: int = 0) -> Tuple[str, str]:
    """(names, charms) of a row holding one name per set, after the customer gives one piece's name and / or charm:
    a piece that had a name is changed in its place, a missing one is added after the others. at, of: it is the row's
    piece number `at` (from 0) of `of`: the pieces still without a name keep their place as "-" ("Asha | - | Ravi")."""
    names = order_names.piece_names({"product_name": names_value})
    each = [x.strip() for x in charm_value.split("|")]
    here = [i for i, x in enumerate(names) if old and old in (one_line(order_names._WHOSE_RX.sub("", x) or x), box_names.split(x)[0])]
    place = at if at in here else here[0] if here else None
    if place is None and not name:
        return names_value, charm_value  # a charm for a piece without a name: nothing to put it on yet
    if len(each) != len(names):
        each = [charm_value.strip() or "-"] * len(names)
    if place is None:
        free = charm or (each[0] if each and len(set(each)) == 1 else "-")
        blank = [i for i, x in enumerate(names) if x == "-"]
        place = at if at in blank or (at is not None and at >= len(names)) else blank[0] if blank else len(names)
        while len(names) < max(place + 1, of):
            names.append("-")
            each.append("-" if charm else free)
        names[place], each[place] = name, free
    else:
        names[place], each[place] = box_names.keep_number(names[place], name) or names[place], charm or each[place]
    return " | ".join(names), ("" if each[0] == "-" else each[0]) if len(set(each)) == 1 else " | ".join(each)


def add_labelled(value: str, item: str, new: str, at: int = 0) -> str:
    """A row whose names say their item ("Diary: Asha | Pen: Ravi") after the customer gives the item's name number `at`:
    changed in its place, or added ("Diary: -" keeps the place of one that isn't given yet)."""
    parts = [x.strip() for x in value.split("|") if x.strip()]
    mine = [i for i, x in enumerate(parts) for kinds, _ in order_names.item_names([x]) if any(order_names.same_item(k, item) for k in kinds)]
    while len(mine) <= at:
        mine.append(len(parts))
        parts.append(f"{item_label(item)}: -")
    parts[mine[at]] = f"{item_label(item)}: {new}"
    return " | ".join(parts)


async def _entries_now(ask: Dict[str, Any], channel: str, customer: str) -> List[Dict[str, Any]]:
    """The question's entries with what the order holds now: a name saved since (by staff, in the form or from the chat) isn't
    asked for again, and an answer never writes over it by mistake."""
    entries, label = ask.get("entries") or [], ask.get("label")
    if not label:
        return entries  # an order on several labels: only the label's own share is asked for
    used = label.get("rows") or {}
    rows = await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE id = ANY($1::text[]) OR (channel=$2 AND customer_phone=$3 AND order_id=$4) "
        "ORDER BY created_at DESC", list(used), channel, customer, ask["order_id"])
    rows = [{**row_dict(r), "quantity": used.get(r["id"], r["quantity"])} for r in rows]
    return label_details(rows, label["title"], label["qty"], label.get("listing"))


async def _save_answer(e: Dict[str, Any], name: str, charm: str, combo: bool) -> None:
    """One answer goes on its own item: its row, its place in a row shared by the set, or a new row with the same Order ID."""
    if e["mode"] == "new":  # a new row for this item, copied from the order's row
        new_id = str(uuid.uuid4())
        cols = [x for x in ORDER_COLUMNS.replace(" ", "").split(",") if x and x not in ("id", "product_name", "charm", "notes", "colour")]
        await db().execute(
            f"INSERT INTO orders (id, product_name, charm, notes, colour, {', '.join(cols)}) "
            f"SELECT $2, $3, $4, $5, '', {', '.join(cols)} FROM orders WHERE id = $1",
            e["row"], new_id, name, charm, f"Item: {item_label(e['item'])}")
        e["row"], e["mode"], e["tagged"] = new_id, "row", True
        return
    row = await db().fetchrow("SELECT product_name, charm, notes FROM orders WHERE id=$1", e["row"])
    if not row:
        return
    names, each, notes = row["product_name"] or "", row["charm"] or "", row["notes"] or ""
    size, given = box_names.pieces_in(e["item"]), box_names.names_in(name)
    if e["mode"] != "append" and size and names and box_names.counted(given):  # the names of one box, each with its pencils
        old = box_names.names_in(names)
        in_boxes = [box_names.together(b, given) if e["name"] and box_names.split(b[0])[0] == e["name"] else b
                    for b in box_names.grouped(old, max(1, len(old)), size)]
        names = " | ".join([x for b in in_boxes for x in b] + ([] if e["name"] else given))
    elif e["mode"] == "append":
        if each and charm and not re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", each):
            first = re.match(r"\s*([A-Za-z][A-Za-z ]{1,20}):", names)
            each = f"{first.group(1).strip()}: {each}" if first else each
        for k, x in enumerate(name.split(" | ") if name else []):
            names = add_labelled(names, e["item"], x, e.get("at", 0) + k)
        for k, x in enumerate(charm.split(" | ") if charm else []):
            each = add_labelled(each, e["item"], x, e.get("at", 0) + k)
    elif e["mode"] == "add" or (e["name"] and len(order_names.piece_names({"product_name": names})) > 1):
        names, each = add_piece(names, each, e["name"], name, charm, e.get("at"), e.get("of", 0))
    else:
        names, each = name or names, charm or each
        if combo and not e.get("tagged"):
            notes = "; ".join(filter(None, (f"Item: {item_label(e['item'])}", notes)))
            e["tagged"] = True
    await db().execute("UPDATE orders SET product_name=$2, charm=$3, notes=$4 WHERE id=$1", e["row"], names, each, notes)


async def answer_details_ask(cfg: Dict[str, Any], customer: str, text: str, quiet: bool = False) -> bool:
    """A reply to the item list sent at label download: each answer is saved against its own item of the SKU
    (its row, the set's shared row, or a new row with the same Order ID). True when the message was handled.
    quiet: staff are in the chat: the answer is saved and nothing is sent."""
    label = cfg["logical_id"]
    c = await db().fetchrow("SELECT details_ask, details_ask_at FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                            label, customer)
    ask = c["details_ask"] if c and isinstance(c["details_ask"], dict) else None
    if not ask or not c["details_ask_at"] or c["details_ask_at"] < now_utc() - timedelta(days=DETAILS_ASK_DAYS):
        return False
    sent = ask.get("entries") or []
    if not any(e.get("need") for e in sent):
        return False
    entries = await _entries_now(ask, label, customer)

    async def remember(now: Optional[List[Dict[str, Any]]]) -> None:
        await db().execute("UPDATE wa_contacts SET details_ask=$3 WHERE number_label=$1 AND customer_phone=$2", label, customer,
                           {**ask, "entries": now} if now else None)

    if not any(e["need"] for e in entries):  # given in the meantime: nothing is asked any more
        await remember([{**e, "need": []} for e in sent] if any(e.get("extra_names") or e.get("extra_charms") for e in sent) else None)
        return False
    if [e["label"] for e in entries] != [e["label"] for e in sent]:
        return False  # another list than the one we sent: its numbers say nothing, so the bot reads the message as usual
    said = "\n".join(ln for ln in text.splitlines() if not ln.startswith(SCREENSHOT_NOTE) and ln.strip() != "[photo]").strip()
    photo = any(ln.strip() == "[photo]" for ln in text.splitlines())
    got = parse_detail_reply(said, entries)
    if photo and not any("name" in v for v in got.values()):
        waiting = [k for k, e in enumerate(entries) if "name" in e["need"]]
        if len(waiting) == 1:  # a photo / logo for the one item still waiting for its design
            got.setdefault(waiting[0], {})["name"] = "Photo / logo sent on WhatsApp (see chat)"
    if quiet and not got:
        return False
    language = "" if quiet else await chat_language(label, customer, said)
    if not got:
        if said and not OK_RE.fullmatch(said) and not said.lower().startswith("hi! we are preparing your order"):
            return False  # a question or something else: the bot handles it as usual
        await send_wa(cfg, customer, await ask_in_language(ask["order_id"], entries, language))
        return True
    if len(said.splitlines()) > 1:
        await schedule_read(label, customer)  # a colour or quantity in the same message is read from the chat (blanks only)
    combo = len({e["item"] for e in entries}) > 1
    before = {r["id"]: r["product_name"] for r in await db().fetch(
        "SELECT id, product_name FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3", label, customer, ask["order_id"])}
    for k, vals in got.items():
        e = entries[k]
        name, charm = vals.get("name", ""), vals.get("charm", "")
        await _save_answer(e, name, charm, combo)
        if name:
            e["name"] = name
        if charm:
            e["charm"] = "" if charm == "-" else charm
        e["need"] = [n for n in e["need"] if not (n == "name" and name) and not (n == "charm" and (charm or name))]
    box = await settle_boxes(label, customer, ask["order_id"], before)  # more than one name in a box of pencils: Rs 20 each
    entries = await _entries_now({**ask, "entries": entries}, label, customer)
    left = any(e["need"] for e in entries)
    await remember(entries if left else None)
    if quiet:
        return True
    said_back = await (ask_in_language if left else saved_in_language)(ask["order_id"], entries, language)
    await send_wa(cfg, customer, "\n\n".join(filter(None, (said_back, box["note"] and await localize_reply(box["note"], language)))))
    if box["waiting"]:
        await ask_extra_payment(cfg, customer, ask["order_id"], language)
    return True

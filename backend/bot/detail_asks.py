"""Asking for a detail that is missing when the label is made, and taking the customer's answer."""
import re
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import catalogue as cat
import charms
import engraving
from core import ORDER_COLUMNS, active_numbers, db, log, now_utc, one_line
from whatsapp import bot_stays_out, is_group_chat, send_wa
from pieces import item_label
from bot.language import chat_language, localize_reply
from bot.details import send_order_form
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import form_saved
from bot.reading import schedule_read
from bot.payment import ask_extra_payment


DETAILS_ASK_DAYS = 4  # a request for missing details is answered within this many days
_NO_CHARM_RE = re.compile(r"\b(?:no|without|bina)\s+charms?\b|\bcharms?\s+(?:nahi|nahin|nhi|not\s+needed|mat)\b|\bkoi\s+charm\s+nahi\b", re.I)
_OK_RE = re.compile(r"\s*(?:ok+|okay|yes|ha+n?|haa+|ji|done|correct|right|thanks?|thank\s*you|👍)[\s.!🙏👍]*", re.I)


def details_ask_text(order_id: str, entries: List[Dict[str, Any]]) -> str:
    """The items of the customer's SKU with what we have, and what is still needed (one message)."""
    lines = [f"Hi! We are preparing your order {order_id}. Please check the details for each item:"]
    for k, e in enumerate(entries, 1):
        bits = ([f"Name: {e['name']}"] if e["name"] else []) + ([f"Charm: {e['charm']}"] if e["charm"] else [])
        bits += ["Name: ?" if n == "name" else "Charm number: ?" for n in e["need"]]
        lines.append(f"{k}. {e['label']} - " + (", ".join(bits) or "nothing to print") + ("" if e["need"] else " ✅"))
    first = next((e for e in entries if e["need"]), None)
    if first:
        lines.append("")
        lines.append("Please send the missing details like this:")
        lines.append(f"{first['label']} - " + " , ".join("your name" if n == "name" else "charm number" for n in first["need"]))
        lines.append("You can send letters, numbers or a photo / logo. If anything above is wrong, send the correct details.")
    # Rule (Master Prompt): names / charms beyond what the set includes are Rs 20 each
    extra = [(e["label"], f"name {x}") for e in entries for x in e.get("extra_names", [])] + \
            [(e["label"], f"charm {x}") for e in entries for x in e.get("extra_charms", [])]
    asked: Dict[str, List[str]] = {}
    for label, what in extra:  # one name for the diary and the pen of a set is one extra name
        label = re.sub(r" \(Set \d+\)$", "", label)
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
                               a["channel"], a["phone"], {"order_id": a["order_id"], "entries": a["entries"]})
            language = await chat_language(a["channel"], a["phone"], "")
            text = await localize_reply(details_ask_text(a["order_id"], a["entries"]), language)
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
_NAME_PART_RE = re.compile(r"^\s*(?:(?:customer|print|printed)\s+)?(?:name|naam)\s*(?:(?:to|for)\s+print\s*)?(?:[:=\-–]+\s*|is\s+)", re.I)
_LABELLED_RE = re.compile(r"\s*(?:charm|logo|name|naam)\s*(?:(?:no|number|num)\b\.?|#)?\s*(?:[:=\-–]|\d)", re.I)
# Other details, and lines of our own message sent back: never a name
_OTHER_PART_RE = re.compile(r"\s*(?:(?:colou?r|rang|qty|quantity|order\s*(?:id|no|number)|product|platform)\s*[:=\-–.]"
                            r"|hi! we are preparing your order|please send the missing details|you can send letters"
                            r"|you sent more than your set|thank you! your (?:order )?details)", re.I)
_SAMPLE_NAME_RE = re.compile(r"(?:your\s+name|name|charm(?:\s*(?:no|number))?\.?|[\s,?|&-]|and)+", re.I)


def parse_detail_reply(said: str, entries: List[Dict[str, Any]]) -> Dict[int, Dict[str, str]]:
    """The customer's answers to the item list: "Metal Keychain - Asha", "2. Asha", "Pen pe Ravi", "Wallet - Asha, charm 5",
    the list itself sent back filled in, or a plain answer when only one item is missing. Names are kept as written
    (letters, numbers, a vehicle number), without the words "Name:" / "Charm No:" around them."""
    pending = [k for k, e in enumerate(entries) if e["need"]]
    got: Dict[int, Dict[str, str]] = {}
    labelled: set = set()  # items whose name came with "Name:"

    def find(left: str) -> Optional[int]:
        left = left.strip().lower()
        if re.fullmatch(r"\d{1,2}", left) and 1 <= int(left) <= len(entries):
            return int(left) - 1
        items = cat.items_in(left)
        hits = [k for k, e in enumerate(entries) if (items and any(engraving.same_item(i, e["item"]) for i in items))
                or (len(left) >= 3 and (left in e["label"].lower() or e["label"].lower() in left))]
        waiting = [k for k in hits if entries[k]["need"]]
        return hits[0] if len(hits) == 1 else waiting[0] if len(waiting) == 1 else None

    def put(k: int, v: str) -> None:
        e, v = entries[k], re.sub(r"[\s✅]+$", "", v).strip().strip("\"'")
        head = re.match(r"(.{1,40}?)\s*[:=\-–]\s*(.+)$", v)
        if head and not _LABELLED_RE.match(v) and e["label"].lower() == head.group(1).strip().lower():
            v = head.group(2)  # "1. MK Wallet - Name: Asha": the item's own label isn't part of the name
        if not v:
            return
        out = got.setdefault(k, {})
        if _NO_CHARM_RE.search(v):
            out["charm"] = "-"
            v = _NO_CHARM_RE.sub("", v).strip(" ,.-")
        m = _CHARM_PART_RE.search(v)
        if m:
            value = (m.group("n") or m.group("w")).strip()
            only = not v[:m.start()].strip(" ,")
            if value != "?" and not _SAMPLE_NAME_RE.fullmatch(value) and not (only and "charm" not in e["need"] and not e["charm"]):
                out["charm"] = _charm_value(value)  # (an item that takes no charm: the bot answers as usual)
            v = v[:m.start()].strip(" ,")
        v = re.sub(r"\s*,\s*charm\s*(?:no|number)\.?\s*$", "", v, flags=re.I)  # our example's "charm number", left unfilled
        named = bool(_NAME_PART_RE.match(v))
        v = _NAME_PART_RE.sub("", v).strip(" ,")
        if not v or _SAMPLE_NAME_RE.fullmatch(v) or _OTHER_PART_RE.match(v):
            return
        if not named and "charm" in e["need"] and "name" not in e["need"]:
            out.setdefault("charm", _charm_value(v))
        elif not named and "charm" in e["need"] and "charm" not in out and re.fullmatch(r"\d{1,2}", v):
            out["charm"] = _charm_value(v)  # a bare 1-2 digit number while the charm is missing: the charm
        elif named or k not in labelled:  # "Name - Asha", then "Todays order": the labelled name stays
            out["name"] = v[:80]
            if named:
                labelled.add(k)

    last: Optional[int] = None
    for line in [ln.strip() for ln in (said or "").splitlines() if ln.strip()]:
        if _OTHER_PART_RE.match(line):
            continue
        m = None if _LABELLED_RE.match(line) else \
            re.match(r"(\d{1,2})\s*[.)]\s*(.+)$", line) or \
            re.match(r"(.{1,40}?)\s*(?:[:=\-–]|\s(?:pe|pr|par|per|on|ke\s+liye)\s)\s*(.+)$", line, re.I)
        k = find(m.group(1)) if m else None
        if k is not None:
            put(k, m.group(2))
            last = k
        elif last is not None and _LABELLED_RE.match(line):
            put(last, line)  # "Diary: Asha", then "Charm number: 53" on the next line: the same item
        elif len(pending) == 1 and not _OK_RE.fullmatch(line) and "?" not in line and len(line) <= 80:
            put(pending[0], line)
    for k, vals in got.items():  # what we already have, sent back to us, isn't a change
        e = entries[k]
        if vals.get("name") == e["name"]:
            vals.pop("name", None)
        if vals.get("charm") and e["charm"] and _charm_value(e["charm"]) == vals["charm"]:
            vals.pop("charm")
    return {k: v for k, v in got.items() if v}


def add_piece(names_value: str, charm_value: str, old: str, name: str, charm: str) -> Tuple[str, str]:
    """(names, charms) of a row holding one name per set, after the customer gives one piece's name and / or charm:
    a piece that had a name is changed in its place, a missing one is added after the others."""
    names = engraving.piece_names({"product_name": names_value})
    each = [x.strip() for x in charm_value.split("|")]
    at = next((i for i, x in enumerate(names) if old and one_line(engraving._WHOSE_RX.sub("", x) or x) == old), None)
    if at is None and not name:
        return names_value, charm_value  # a charm for a piece without a name: nothing to put it on yet
    if len(each) != len(names):
        each = [charm_value.strip() or "-"] * len(names)
    if at is None:
        names.append(name)
        each.append(charm or (each[0] if len(set(each)) == 1 else "-"))
    else:
        names[at], each[at] = name or names[at], charm or each[at]
    return " | ".join(names), ("" if each[0] == "-" else each[0]) if len(set(each)) == 1 else " | ".join(each)


async def answer_details_ask(cfg: Dict[str, Any], customer: str, text: str) -> bool:
    """A reply to the item list sent at label download: each answer is saved against its own item of the SKU
    (its row, the set's shared row, or a new row with the same Order ID). True when the message was handled."""
    label = cfg["logical_id"]
    c = await db().fetchrow("SELECT details_ask, details_ask_at FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                            label, customer)
    ask = c["details_ask"] if c and isinstance(c["details_ask"], dict) else None
    if not ask or not c["details_ask_at"] or c["details_ask_at"] < now_utc() - timedelta(days=DETAILS_ASK_DAYS):
        return False
    entries = ask.get("entries") or []
    if not any(e.get("need") for e in entries):
        return False
    said = "\n".join(ln for ln in text.splitlines() if not ln.startswith(SCREENSHOT_NOTE) and ln.strip() != "[photo]").strip()
    photo = any(ln.strip() == "[photo]" for ln in text.splitlines())
    got = parse_detail_reply(said, entries)
    if photo and not any("name" in v for v in got.values()):
        waiting = [k for k, e in enumerate(entries) if "name" in e["need"]]
        if len(waiting) == 1:  # a photo / logo for the one item still waiting for its design
            got.setdefault(waiting[0], {})["name"] = "Photo / logo sent on WhatsApp (see chat)"
    language = await chat_language(label, customer, said)
    if not got:
        if said and not _OK_RE.fullmatch(said) and not said.lower().startswith("hi! we are preparing your order"):
            return False  # a question or something else: the bot handles it as usual
        await send_wa(cfg, customer, await localize_reply(details_ask_text(ask["order_id"], entries), language))
        return True
    if len(said.splitlines()) > 1:
        await schedule_read(label, customer)  # a colour or quantity in the same message is read from the chat (blanks only)
    combo = len(entries) > 1
    for k, vals in got.items():
        e = entries[k]
        name, charm = vals.get("name", ""), vals.get("charm", "")
        if e["mode"] == "row":
            tag = combo and not e.get("tagged")
            await db().execute(
                "UPDATE orders SET product_name = CASE WHEN $2 <> '' THEN $2 ELSE product_name END, "
                "charm = CASE WHEN $3 <> '' THEN $3 ELSE charm END, "
                "notes = CASE WHEN $4 THEN 'Item: ' || $5 || CASE WHEN notes <> '' THEN '; ' || notes ELSE '' END ELSE notes END "
                "WHERE id = $1", e["row"], name, charm, tag, item_label(e["item"]))
            e["tagged"] = e.get("tagged") or tag
        elif e["mode"] == "add":
            row = await db().fetchrow("SELECT product_name, charm FROM orders WHERE id=$1", e["row"])
            if row:
                pn, ch = add_piece(row["product_name"] or "", row["charm"] or "", e["name"], name, charm)
                await db().execute("UPDATE orders SET product_name=$2, charm=$3 WHERE id=$1", e["row"], pn, ch)
        elif e["mode"] == "append":
            row = await db().fetchrow("SELECT product_name, charm FROM orders WHERE id=$1", e["row"])
            if row:
                pn, ch = row["product_name"] or "", row["charm"] or ""
                if ch and charm and not re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", ch):
                    first = re.match(r"\s*([A-Za-z][A-Za-z ]{1,20}):", pn)
                    ch = f"{first.group(1).strip()}: {ch}" if first else ch
                pn = " | ".join(x for x in (pn, f"{item_label(e['item'])}: {name}" if name else "") if x)
                ch = " | ".join(x for x in (ch, f"{item_label(e['item'])}: {charm}" if charm else "") if x)
                await db().execute("UPDATE orders SET product_name=$2, charm=$3 WHERE id=$1", e["row"], pn, ch)
        else:  # a new row for this item, copied from the order's row
            new_id = str(uuid.uuid4())
            cols = [x for x in ORDER_COLUMNS.replace(" ", "").split(",") if x and x not in ("id", "product_name", "charm", "notes", "colour")]
            await db().execute(
                f"INSERT INTO orders (id, product_name, charm, notes, colour, {', '.join(cols)}) "
                f"SELECT $2, $3, $4, $5, '', {', '.join(cols)} FROM orders WHERE id = $1",
                e["row"], new_id, name, charm, f"Item: {item_label(e['item'])}")
            e["row"], e["mode"], e["tagged"] = new_id, "row", True
        if name:
            e["name"] = name
        if charm:
            e["charm"] = "" if charm == "-" else charm
        e["need"] = [n for n in e["need"] if not (n == "name" and name) and not (n == "charm" and (charm or name))]
    left = [e for e in entries if e["need"]]
    await db().execute("UPDATE wa_contacts SET details_ask=$3 WHERE number_label=$1 AND customer_phone=$2", label, customer,
                       {**ask, "entries": entries} if left else None)
    if left:
        await send_wa(cfg, customer, await localize_reply(details_ask_text(ask["order_id"], entries), language))
    else:
        summary = "\n".join(f"{e['label']} - " + ", ".join(x for x in (e["name"], f"Charm: {e['charm']}" if e["charm"] else "") if x)
                            for e in entries if e["name"] or e["charm"])
        await send_wa(cfg, customer, await localize_reply(
            f"Thank you! Your details for order {ask['order_id']} are saved:\n{summary}", language))
    return True

"""A filled order form: turning its answers into saved orders, one row per item."""
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import box_names
import catalogue as cat
import label_fit
import order_names
import order_form
import query_form
from core import BOT_RULE, ORDER_SELECT, db, log, row_dict
from order_ids import detect_ids, norm_id
from pieces import (
    capitalize_engraving_name, drop_names, item_label, limit_charms, off_chart, resolve_charm_text, split_charms,
)
from orders import insert_order
from bot.charm import out_in
from bot.details import menu_from_shop_message
from bot.extra_pens import pens_kept
from bot.form_charm import fill, open_boxes
from bot.screenshots import SCREENSHOT_NOTE, read_new_screenshots, without_buyer


FORM_PHOTO_NOTE = "Photo sent with the order form"
FORM_PHOTOS_RE = re.compile(r"^Photos: \d+$", re.M)  # the order form's last line; for staff and the label, not a detail


def newest_forms(parts: List[str]) -> List[str]:
    """The same form sent twice in one pause (a spelling corrected): only the last one counts, else its names would be two
    pieces. A form for another order or another item stays."""
    def about(p: str) -> Optional[tuple]:
        m = re.search(r"^Order ID: (.+)$", p, re.M)
        return (norm_id(m.group(1)) if m else "", set(re.findall(r"^(?:Set \d+: )?(.+?) - ", p, re.M))) if p.startswith("Order form") else None

    forms = [about(p) for p in parts]
    return [p for k, (p, f) in enumerate(zip(parts, forms))
            if f is None or not any(g is not None and g[0] == f[0] and f[1] <= g[1] for g in forms[k + 1:])]


async def bot_input(cfg: Dict[str, Any], label: str, customer: str, since: datetime) -> str:
    """The customer's messages since `since`, with what was read from their order screenshots."""
    await read_new_screenshots(cfg, label, customer, since)
    rows = await db().fetch(
        "SELECT kind, body, ai_note FROM wa_messages WHERE number_label = $1 AND customer_phone = $2 AND direction = 'in' "
        "AND kind IN ('text','image','video','document') AND created_at >= $3 ORDER BY created_at, seq",
        label, customer, since)
    parts = []
    for r in rows:
        if r["ai_note"] == FORM_PHOTO_NOTE:
            continue
        body = (r["body"] or "").strip()
        if body.startswith("Order form"):
            body = FORM_PHOTOS_RE.sub("", body).strip()
        note = without_buyer(r["ai_note"]) if (r["ai_note"] or "").startswith(SCREENSHOT_NOTE) else ""
        if r["kind"] == "image" and not body and not note:
            body = "[photo]"
        parts.append("\n".join(x for x in (body, note) if x))
    return "\n".join(x for x in newest_forms(parts) if x)


def query_photos(msg: Dict[str, Any]) -> List[Dict[str, str]]:
    i = (msg.get("interactive") or {}) if msg.get("type") == "interactive" else {}
    q = query_form.parse((i.get("nfm_reply") or {}).get("response_json", "")) if i.get("type") == "nfm_reply" else None
    return (q or {}).get("photos") or []


def order_form_photos(msg: Dict[str, Any]) -> List[Dict[str, str]]:
    i = (msg.get("interactive") or {}) if msg.get("type") == "interactive" else {}
    answer = (i.get("nfm_reply") or {}).get("response_json", "") if i.get("type") == "nfm_reply" else ""
    return [] if not answer or query_form.parse(answer) else order_form.photos(answer)


def message_content(msg: Dict[str, Any]) -> tuple:
    """(kind, readable text) for any incoming/echoed WhatsApp message."""
    t = msg.get("type") or "other"
    if t == "text":
        return "text", (msg.get("text") or {}).get("body", "")
    if t in ("image", "video", "document", "audio", "sticker"):
        media = msg.get(t) or {}
        return t, media.get("caption") or media.get("filename") or ""
    if t == "button":
        return "text", (msg.get("button") or {}).get("text", "")
    if t == "interactive":
        i = msg.get("interactive") or {}
        if i.get("type") == "nfm_reply":  # the customer's answer from the order form (or the Query form)
            q = query_form.parse((i.get("nfm_reply") or {}).get("response_json", ""))
            if q:
                return "text", query_form.reply_text(q)
            return "text", order_form.reply_text((i.get("nfm_reply") or {}).get("response_json", ""), BOT_RULE["categories"]) or "Order form sent"
        reply = i.get("button_reply") or i.get("list_reply") or {}
        return "text", reply.get("title", "")
    if t == "location":
        loc = msg.get("location") or {}
        return "location", " ".join(str(x) for x in (loc.get("name"), loc.get("address"), loc.get("latitude"), loc.get("longitude")) if x)
    if t == "reaction":
        return "reaction", (msg.get("reaction") or {}).get("emoji", "")
    if t == "contacts":
        names = [((c.get("name") or {}).get("formatted_name") or "") for c in msg.get("contacts") or []]
        return "contacts", ", ".join(n for n in names if n)
    return t, ""


def shop_menu(history: List[Dict[str, Any]]) -> List[str]:
    """The numbered list in the shop's latest message that has one (e.g. its greeting), as field keys."""
    for m in reversed(history):
        if m["direction"] == "out":
            menu = menu_from_shop_message(m["body"])
            if menu:
                return menu
    return []


def set_charm(value: str) -> Tuple[str, str]:
    """(the charm to save for one set, what is wrong with it): "12" -> ("12 (Love)", ""); off the chart or out of stock -> ("-", "99")."""
    out = []
    for part in split_charms(value):
        if part in ("0", "-") or part.lower() in ("no", "none", "no charm"):
            continue
        got = resolve_charm_text(part)
        one = got[0] if got and not got[1] else part
        if off_chart(one) or out_in(one):
            return "-", value
        out.append(one)
    return ", ".join(out) or "-", ""


def _notes_kept(saved: Any, names: Any) -> List[str]:
    """A row's notes without the checks that the form answers: its charms, and its names when it gives them."""
    answered = ("Check charm:", "Check name:") if names else ("Check charm:",)
    return [x for x in (p.strip() for p in (saved or "").split(";")) if x and not x.startswith(answered)]


def form_set_rows(text: str, saved: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Owner (20 Dec 2026): a form filled for 2 or more sets, as order rows: one per item, its names and charms "Set 1 |
    Set 2 | ..." in order (a blank box is Set 1's; a longer name saved before is kept). The label still takes only what
    its SKU and quantity need. [] for one set."""
    rows: List[Dict[str, Any]] = []
    for item in order_form.parse_sets(text):
        kind = (cat.items_in(item["title"]) or [""])[0]
        mine = [r for r in saved if not order_names.items_of(r) or any(order_names.same_item(kind, i) for i in order_names.items_of(r))]
        old = [clean for x in (order_names.piece_names(mine[0]) if mine else [])
               for clean in ([y for _, y in order_names.item_names([x])] or [x])]
        if box_names.size_for(old):  # a box of pencils with several names: the form shows each box's own name
            old = [box_names.split(b[0])[0] for b in box_names.grouped(old, len(old), box_names.size_for(old))]
        given = item["names"]
        blank = lambda n: n in ("", order_form.SAME)  # noqa: E731
        # a box the customer saw empty because the saved name didn't fit in it, isn't known yet ("-") or has no box of its
        # own (above 10 sets) keeps what is saved
        big = len(given) > order_form.MAX_SETS
        kept = lambda i, n: blank(n) and i < len(old) and (n == "" or i and big or old[i] == "-" or len(old[i]) > order_form.NAME_CHARS)  # noqa: E731
        names = [old[i] if kept(i, n) else n for i, n in enumerate(given)]
        names = [names[0] if n == order_form.SAME else n for n in names]
        had = [x.strip() for x in ((mine[0]["charm"] if mine else "") or "").split("|")]
        had = had if len(had) == len(old) > 1 else had * len(given) if len(had) == 1 and ":" not in had[0] else []
        charm_list = [had[i] if blank(c) and i < len(had) and had[i] not in ("", "-") and (c == "" or i and big or len(had[i]) > 20) else c
                      for i, c in enumerate(item["charms"])]
        charm_list = [charm_list[0] if c == order_form.SAME else c for c in charm_list]
        done = [set_charm(c) for c in charm_list]
        wrong = [f"Set {i} - {bad}" for i, (_, bad) in enumerate(done, 1) if bad]
        rows.append({
            "item": kind, "title": item["title"], "colour": "" if "|" in item["colour"] else item["colour"],
            # a set without a name is left out with its charm: the label leaves it blank and the bot asks
            "product_name": " | ".join(capitalize_engraving_name(n.replace("|", "/")) for n in names if n),
            "charm": " | ".join(c for n, (c, _) in zip(names, done) if n or not any(names)) if any(c != "-" for c, _ in done) else "",
            "sets": [(capitalize_engraving_name(n.replace("|", "/")), c) for n, (c, _) in zip(names, done)],
            "check": f"Check charm: {', '.join(wrong)}" if wrong else ""})
    return rows


def own_names(o: Dict[str, Any]) -> str:
    """A row's names without the extra ones (Rs 20 each), e.g. to fill the form in again. The names of a box of pencils stay
    with their numbers: the form has boxes for them."""
    parts = [x for x in re.split(r"\s*\|\s*", o.get("product_name") or "") if x.strip()]
    if box_names.size_for(parts):
        return " | ".join(parts)
    for x in [e.strip() for e in (o.get("extra_names") or "").split("|") if e.strip()]:
        if len(parts) > 1 and x in parts[1:]:
            parts.pop(len(parts) - 1 - parts[::-1].index(x))
    return " | ".join(parts)


def _with_other_side(name: str, side: str, saved: str) -> str:
    """The name from the form next to the saved one: a box left empty keeps the saved name, and one side of a keychain keeps
    the other side when the form had no room to show it."""
    both = order_names.front_back(saved)
    if not name or not side or not saved or "|" in saved and not both:
        return name or saved
    if both and max(map(len, both)) <= order_form.NAME_CHARS or not both and side == "Front":
        return name  # the customer saw both sides in the form
    front, back = both or (saved, "")
    return f"Front: {name if side == 'Front' else front}, Back: {name if side == 'Back' else back}"


async def form_saved(channel: str, customer: str, order_id: str) -> Tuple[str, str]:
    """The saved order's names and charms to fill the form in again: a combo's items each on their own."""
    rows = [row_dict(r) for r in await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id",
        channel, customer, order_id)]
    if not rows:
        return "", ""
    items = [(order_names.items_of(r) or [""])[0] for r in rows]
    if len(rows) > 1 and all(items):  # set by set: "Wallet: Asha | Pen: Asha | Wallet: Ravi | Pen: Ravi"
        names = [order_names.piece_names({"product_name": own_names(r)}) or ["-"] for r in rows]
        names = [[box_names.NAMES_EACH.join(b) for b in box_names.grouped(x, box_names.boxes_for(x, size), size)]
                 if (size := box_names.size_for(x)) else x for x in names]
        given = [[x.strip() for x in (r["charm"] or "").split("|")] for r in rows]
        given = [c if len(c) == len(n) else [r["charm"] or "-"] for r, c, n in zip(rows, given, names)]
        each = lambda lists: " | ".join(f"{item_label(i)}: {(v[k] if k < len(v) else '') or '-'}"  # noqa: E731
                                        for k in range(max(map(len, names))) for i, v in zip(items, lists))
        return each(names), each(given)
    return own_names(rows[-1]), rows[-1]["charm"] or ""


def one_row_each(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Owner (24 Dec 2026): two of the same item in a combo (2 passport covers) are pieces of one row, set by set:
    "Asha | Ravi", each with its own charm and colour; never one more row, which the label would print again."""
    out: List[Dict[str, Any]] = []
    for r in rows:
        first = next((x for x in out if r["item"] and order_names.same_item(x["item"], r["item"])), None)
        if first is None:
            out.append({**r, "pieces": [list(r["sets"])], "colours": [r["colour"]], "checks": [r["check"]]})
        else:
            first["pieces"].append(list(r["sets"])); first["colours"].append(r["colour"]); first["checks"].append(r["check"])
    for r in out:
        if len(r["pieces"]) < 2:
            continue
        each = [(name, charm, c) for one_set in zip(*r["pieces"]) for (name, charm), c in zip(one_set, r["colours"]) if name]
        r["product_name"] = " | ".join(n for n, _, _ in each)
        r["charm"] = " | ".join(c or "-" for _, c, _ in each) if any(c not in ("", "-") for _, c, _ in each) else ""
        r["colour"] = " | ".join(c or "-" for _, _, c in each) if any(c for _, _, c in each) else ""
        r["check"] = "; ".join(x for x in r["checks"] if x)
    return out


async def drop_old_rows(left: List[Dict[str, Any]], kinds: List[str]) -> None:
    """A combo form gives all of its items: rows of the same items left from an earlier form are replaced by it."""
    for r in left:
        own = order_names.items_of(r)
        if own and r["source"] == "whatsapp" and not r["extra_paid"] and all(any(order_names.same_item(i, k) for k in kinds if k) for i in own):
            await db().execute("DELETE FROM orders WHERE id=$1", r["id"])
            log.info("Order form: an earlier form's row was replaced (order row %s)", r["id"])


async def save_twins(channel: str, customer: str, order_id: str, kind: str, items: List[Dict[str, str]],
                     target: Optional[Dict[str, Any]], first: Dict[str, Any], tagged: bool) -> Dict[str, Any]:
    """Save a combo form's items of one kind (2 passport covers) on one order row, a piece each."""
    done, x_names, x_charms, checks = [], [], [], []
    for it in items:
        name = capitalize_engraving_name(it["name"].replace("|", "/"))
        charm, bad = set_charm(it["charm"]) if it["charm"] else ("-", "")
        charm, over = limit_charms("" if charm == "-" else charm, kind, it["caption"] == "yes")
        x_charm, x_bad = set_charm(it["xcharm"]) if it["xcharm"] else ("-", "")
        problems = [f"{label} {v}" for label, v in (("charm", bad), ("extra charm", x_bad)) if v]
        if not name:
            continue  # a box left blank: the label leaves it blank and the bot asks
        x_names += [capitalize_engraving_name(x) for x in it["xname"].split(" | ") if x]
        more = ", ".join(x for x in (over, "" if x_charm == "-" else x_charm) if x)
        x_charms += [f"{name}: {more}"] if more else []
        checks += problems
        done.append((it["title"], name, charm, it["colour"], problems))
    if not done:
        return {"done": [], "extra": False}
    base = target or first
    notes = [x for x in _notes_kept(base["notes"], any(d[1] for d in done)) if not x.startswith("Item:")]
    notes = ([f"Item: {item_label(kind)}"] if tagged else []) + notes + ([f"Check charm: {', '.join(checks)}"] if checks else [])
    joined = lambda k: " | ".join(d[k] or "-" for d in done) if any(d[k] for d in done) else ""  # noqa: E731
    names, colour = " | ".join([d[1] for d in done] + x_names), joined(3)
    old = target or {}
    new_names, new_charms = " | ".join(x_names) or old.get("extra_names") or "", "; ".join(x_charms) or old.get("extra_charms") or ""
    changed = new_names != (old.get("extra_names") or "") or new_charms != (old.get("extra_charms") or "")
    if target:
        await db().execute(
            "UPDATE orders SET product_name=$2, charm=$3, notes=$4, colour=CASE WHEN $5 <> '' THEN $5 ELSE colour END, "
            "extra_names=$6, extra_charms=$7, extra_pens=$9, extra_paid=CASE WHEN $8 THEN false ELSE extra_paid END WHERE id=$1",
            target["id"], names, joined(2), "; ".join(notes), colour, new_names, new_charms, changed, pens_kept(old, changed))
    else:
        row = await insert_order({"order_id": order_id, "product_name": names, "charm": joined(2), "colour": colour,
                                  "notes": "; ".join(notes), "extra_charms": new_charms, "source": "whatsapp",
                                  "channel": channel, "customer_phone": customer})
        await db().execute("UPDATE orders SET extra_names=$2 WHERE id=$1", row["id"], new_names)
    return {"done": done, "extra": bool(new_names or new_charms)}


def names_of_box(it: Dict[str, str], old: List[str]) -> List[str]:
    """The names of one box of pencils as the form gives them: its own name first, on the pencils that are left. A saved
    name that was too long for its box in the form stays."""
    names = [box_names.split(it["name"].replace("|", "/"))[0]]
    for k, x in enumerate([x for x in it["xname"].split(" | ") if x.strip()], 1):
        name, n = box_names.split(x)
        was = box_names.split(old[k])[0] if k < len(old) else ""
        name = was if not name.strip(" -") and len(was) > order_form.NAME_CHARS else name
        names += [box_names.write(name, n)] if name.strip(" -") else []
    if not names[0].strip(" -") and old:
        names[0] = box_names.split(old[0])[0]  # a longer saved name, or its box left blank
    return [capitalize_engraving_name(x) for x in names if x.strip(" -")]


async def save_form_items(channel: str, customer: str, order_id: str, text: str) -> Optional[Dict[str, Any]]:
    """Owner (23 Dec 2026): a form for one set, saved as it was filled: each item of a combo gets its own name, charm and
    colour, and an extra name or charm (Rs 20 each) waits on the order for the payment. None when the form is one item
    without extras (the bot's normal reading saves it; only its colour is set here)."""
    items = order_form.parse_items(text)
    saved = [row_dict(r) for r in await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id",
        channel, customer, order_id)] if items else []
    if not saved:
        return None
    combo = len(items) > 1
    kinds = [(cat.items_in(it["title"]) or [""])[0] for it in items]
    if not combo and not any(items[0][k] for k in ("xname", "xcharm")) and not any(r["extra_names"] for r in saved) \
            and not (box_names.pieces_in(kinds[0]) and any(box_names.counted(order_names.piece_names(r)) for r in saved)):
        if items[0]["colour"] and len(saved) == 1:
            await db().execute("UPDATE orders SET colour=$2 WHERE id=$1", saved[0]["id"], items[0]["colour"])
        return None
    left, done, extra, note, waiting, fewer = list(saved), [], False, "", [], False
    alike = lambda k: [it for it, x in zip(items, kinds) if k and order_names.same_item(x, k)]  # noqa: E731
    for it, kind in zip(items, kinds):
        twins, size = alike(kind), box_names.pieces_in(kind)
        if size and it is not twins[0]:
            continue  # two boxes of pencils in a combo: one row, box by box
        if len(twins) > 1 and not size:  # two of the same item: one row, "Asha | Ravi", each with its own charm and colour
            if it is not twins[0]:
                continue
            same = [r for r in left if any(order_names.same_item(kind, i) for i in order_names.items_of(r))] or \
                [r for r in left if not order_names.items_of(r)]
            got = await save_twins(channel, customer, order_id, kind, twins, same[0] if same else None, saved[0],
                                   len(twins) < len(items))
            if same:
                left.remove(same[0])
            done += got["done"]
            extra = extra or got["extra"]
            continue
        same = [r for r in left if any(order_names.same_item(kind, i) for i in order_names.items_of(r))] if kind else []
        target = (same or [r for r in left if not order_names.items_of(r)] or ([] if combo else left) or [None])[0]
        if not target and not (it["name"] or it["charm"] or it["colour"]):
            continue
        old = target or {}
        name = _with_other_side(capitalize_engraving_name(it["name"].replace("|", "/")), it["side"], own_names(old))
        charm, bad = set_charm(it["charm"]) if it["charm"] else ("-", "")
        charm, over = limit_charms("" if charm == "-" else charm, kind, it["caption"] == "yes")
        if not charm and (bad or not combo):  # not possible (another was asked for) or one item left blank: what is saved stays
            charm = old.get("charm") or ""
        x_charm, x_bad = set_charm(it["xcharm"]) if it["xcharm"] else ("-", "")
        x_charms = ", ".join(x for x in (over, "" if x_charm == "-" else x_charm) if x)
        x_names = " | ".join(capitalize_engraving_name(x) for x in it["xname"].split(" | "))
        # the form doesn't show extras given before: a blank box keeps them (paid ones are already on the order)
        kept_names, kept_charms = old.get("extra_names") or "", old.get("extra_charms") or ""
        new = bool(x_names and x_names != kept_names or x_charms and x_charms != kept_charms)
        in_box = []
        if size and any(t["name"] or t["xname"] for t in twins):  # the form shows every name of the box, also the extra ones
            before = order_names.piece_names(old)
            each = [names_of_box(t, before if len(twins) == 1 else []) for t in twins]
            in_box, owed, fits = box_names.settle([x for b in each for x in b], len(twins), size, before, bool(old.get("extra_paid")))
            fewer = fewer or bool(kept_names and not owed)
            x_names, kept_names, new, waiting = " | ".join(owed), "", bool(owed), waiting + owed
            note = note or ("" if fits else box_names.numbers_note(size))
            name = box_names.NAMES_EACH.join(in_box) if combo else " | ".join(in_box)
        x_names, x_charms = x_names or kept_names, x_charms or kept_charms
        extra = extra or bool(x_names or x_charms)
        problems = [f"{label} {v}" for label, v in (("charm", "" if old.get("charm") else bad), ("extra charm", x_bad)) if v]
        notes = _notes_kept(old.get("notes"), it["name"])
        if combo and kind:
            notes = [f"Item: {item_label(kind)}"] + [x for x in notes if not x.startswith("Item:")]
        if problems:
            notes.append(f"Check charm: {', '.join(problems)}")
        full = " | ".join(in_box) or " | ".join(x for x in (name, x_names) if x)
        if target:
            left.remove(target)
            await db().execute(
                "UPDATE orders SET product_name=$2, charm=$3, notes=$4, colour=CASE WHEN $5 <> '' THEN $5 ELSE colour END, "
                "extra_names=$6, extra_charms=$7, extra_pens=$9, extra_paid=CASE WHEN $8 THEN false ELSE extra_paid END WHERE id=$1",
                target["id"], full, charm, "; ".join(notes), it["colour"], x_names, x_charms, new, pens_kept(old, new))
        else:
            row = await insert_order({"order_id": order_id, "product_name": full, "charm": charm, "colour": it["colour"],
                                      "notes": "; ".join(notes), "extra_charms": x_charms, "source": "whatsapp",
                                      "channel": channel, "customer_phone": customer})
            await db().execute("UPDATE orders SET extra_names=$2 WHERE id=$1", row["id"], x_names)
        done.append((it["title"], name, charm, it["colour"] or old.get("colour") or "", problems))
    if combo:
        await drop_old_rows(left, kinds)
    tag = lambda k: " | ".join(f"{d[0]}: {d[k] or '-'}" if combo else d[k] for d in done)  # noqa: E731
    return {"product_name": tag(1), "charm": tag(2) if any(d[2] for d in done) else "", "one": True, "extra": extra, "note": note,
            "waiting": " | ".join(waiting), "fewer": fewer,  # fewer: the extra names that waited for their payment are gone
            "colour": tag(3) if any(d[3] for d in done) else "", "quantity": "",
            "check": "; ".join(f"Check {', '.join(d[4])}" for d in done if d[4])}


async def drop_unpaid(channel: str, customer: str, order_id: str, text: str) -> None:
    """Owner (24 Dec 2026): asked at label time to pay for the extras or edit the form, the customer edited the form: the
    unpaid extras asked for go (the form's own extras are saved after this), and so does the waiting payment, unless a
    payment screenshot came."""
    if not re.search(r"^Order form$", text or "", re.M):
        return
    c = await db().fetchrow("SELECT details_ask, inquiry_status, inquiry_topic, inquiry_option, inquiry_order_id, inquiry_photos "
                            "FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", channel, customer)
    ask = c["details_ask"] if c and isinstance(c["details_ask"], dict) else {}
    if ask.get("order_id") != order_id or not any(e.get("extra_names") or e.get("extra_charms") for e in ask.get("entries") or []):
        return
    waiting = c["inquiry_status"] in ("open", "in_progress") and c["inquiry_topic"] == "payment" and c["inquiry_option"] == "extra" \
        and c["inquiry_order_id"] == order_id
    if waiting and c["inquiry_photos"]:
        return  # paid, waiting for the team's check
    for r in await db().fetch("SELECT id, product_name, charm, notes, extra_names FROM orders WHERE channel=$1 AND customer_phone=$2 "
                              "AND order_id=$3 AND NOT extra_paid", channel, customer, order_id):
        drop = [x.strip() for x in (r["extra_names"] or "").split("|") if x.strip()]
        name, charm = drop_names(r["product_name"] or "", r["charm"] or "", drop)
        if size := box_names.size_for(parts := order_names.piece_names(dict(r))):
            name = " | ".join(box_names.dropped(parts, drop, size))
        if not name:  # the extra name is now the only one
            name, charm = r["product_name"] or "", r["charm"] or ""
        notes = r["notes"] or ""
        if "Caption passport cover: yes" not in text:
            notes = "; ".join(x for x in (t.strip(" ;") for t in label_fit._CAPTION_NOTE.sub(";", notes).split(";")) if x)
        await db().execute("UPDATE orders SET product_name=$2, charm=$3, notes=$4, extra_names='', extra_charms='' WHERE id=$1",
                           r["id"], name, charm, notes)
    await db().execute("UPDATE wa_contacts SET details_ask=NULL, inquiry_status=CASE WHEN $3 THEN 'resolved' ELSE inquiry_status END "
                       "WHERE number_label=$1 AND customer_phone=$2", channel, customer, waiting)


async def save_form_sets(channel: str, customer: str, order_id: str, text: str, names: str = "", charm: str = "") -> Optional[Dict[str, Any]]:
    """Save a form's sets on the order (one row per item when there are several). Returns what to show the customer:
    {"product_name", "charm", "quantity", "check"}; None when nothing more than the bot's own reading is needed.
    names, charm: what the customer wrote in the chat; its charm goes into the form's empty charm boxes (31 Dec 2026)."""
    await drop_unpaid(channel, customer, order_id, text)
    given, asked = [(names, charm, [])], ""
    if not charm and open_boxes(text):
        rows = await db().fetch(
            "SELECT product_name, charm, notes FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id",
            channel, customer, order_id)
        # still not clear: the team's note stays until a charm is given
        asked = next((m.group(1).strip() for r in rows for m in [re.search(r"Check charm: ([^;]+)", r["notes"] or "")] if m), "")
        if order_form.quantity(text) < 2:
            # no charm in the form at all: one that is on the order already came from the chat, and an empty box never takes it away
            given = [(r["product_name"] or "", r["charm"] or "", order_names.items_of(dict(r))) for r in rows]
    text, unclear = fill(text, given)
    if asked and not unclear and open_boxes(text):
        unclear = asked
    shown = await _save_sets(channel, customer, order_id, text)
    if shown and unclear:
        await db().execute(
            "UPDATE orders SET notes=CASE WHEN coalesce(notes,'')='' THEN $4 ELSE notes || '; ' || $4 END WHERE id=(SELECT id FROM orders "
            "WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id LIMIT 1)",
            channel, customer, order_id, f"Check charm: {unclear}")
    return shown


async def _save_sets(channel: str, customer: str, order_id: str, text: str) -> Optional[Dict[str, Any]]:
    qty = order_form.quantity(text)
    if qty < 2:
        return await save_form_items(channel, customer, order_id, text)
    saved = [row_dict(r) for r in await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 ORDER BY created_at, id",
        channel, customer, order_id)]
    rows = form_set_rows(text, saved) if saved else []
    if not rows:
        return None
    left, first = list(saved), saved[0]
    merged = one_row_each(rows)
    for row in merged:
        same = [r for r in left if any(order_names.same_item(row["item"], i) for i in order_names.items_of(r))] if row["item"] else []
        target = (same or [r for r in left if not order_names.items_of(r)] or (left if len(merged) == 1 else []) or [None])[0]
        base = target or first
        # a check from an earlier form is replaced; a combo's rows say which item they are
        notes = _notes_kept(base["notes"], row["product_name"])
        if len(rows) > 1 and row["item"]:
            notes = [f"Item: {item_label(row['item'])}"] * (len(merged) > 1) + [x for x in notes if not x.startswith("Item:")]
        notes_text = "; ".join(notes + ([row["check"]] if row["check"] else []))
        if target:
            left.remove(target)
            await db().execute(
                "UPDATE orders SET product_name=CASE WHEN $2 <> '' THEN $2 ELSE product_name END, charm=$3, quantity=$4, notes=$5, "
                "colour=CASE WHEN $6 <> '' THEN $6 ELSE colour END, extra_names=CASE WHEN $7 THEN '' ELSE extra_names END WHERE id=$1",
                target["id"], row["product_name"], row["charm"], str(qty), notes_text, row["colour"],
                bool(row["product_name"] and box_names.counted(order_names.piece_names(target))))  # 2 or more boxes: a name each
        else:
            await insert_order({"order_id": order_id, "product_name": row["product_name"], "charm": row["charm"], "colour": row["colour"],
                                "quantity": str(qty), "notes": notes_text, "source": "whatsapp", "channel": channel, "customer_phone": customer})
    if len(rows) > 1:
        await drop_old_rows(left, [r["item"] for r in merged])
    one = len(rows) == 1
    tag = lambda r, v: v if one else f"{r['title']}: {v}"  # noqa: E731
    cells = lambda k: " | ".join(tag(r, r["sets"][n][k] or "-") for n in range(qty) for r in rows)  # noqa: E731  set by set
    return {"product_name": cells(0), "charm": cells(1) if any(r["charm"] for r in rows) else "",
            "quantity": str(qty), "check": "; ".join(f"{r['title']}: {r['check']}" for r in rows if r["check"])}


async def save_form_quietly(channel: str, customer: str, text: str) -> None:
    """A form that comes while staff are in the chat is saved like any other; the bot only says nothing."""
    order_id = next((i for i in detect_ids(text)), "")
    saved = await db().fetch(f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND "
                             "regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3",
                             channel, customer, norm_id(order_id)) if order_id else []
    if not saved or await save_form_sets(channel, customer, saved[0]["order_id"], text):
        return
    items = order_form.parse_items(text)
    if len(items) == 1 and len(saved) == 1:  # one item: its name and charm (the bot's own reading does this otherwise)
        name = _with_other_side(capitalize_engraving_name(items[0]["name"].replace("|", "/")), items[0]["side"], own_names(row_dict(saved[0])))
        charm, bad = set_charm(items[0]["charm"]) if items[0]["charm"] else ("-", "")
        await db().execute("UPDATE orders SET product_name=$2, charm=$3 WHERE id=$1", saved[0]["id"], name,
                           (saved[0]["charm"] or "") if bad or charm == "-" else charm)


def sets_text(shown: Dict[str, Any]) -> str:
    """The saved sets for the customer: "Set 1: Wallet: Asha, charm 12 (Love)", one line per item of each set."""
    if shown.get("one"):
        shown = {**shown, "product_name": box_names.told(shown["product_name"], shown.get("waiting", ""))}
        return "\n".join(f"{t}: {shown[k]}" for k, t in (("product_name", "Name"), ("charm", "Charm"), ("colour", "Colour")) if shown.get(k))
    names, charm_list, qty = shown["product_name"].split(" | "), shown["charm"].split(" | "), int(shown["quantity"])
    per = max(1, len(names) // qty)
    return "\n".join(f"Set {i // per + 1}: {n}" + (
        f", charm {c.split(': ', 1)[-1]}" if len(charm_list) == len(names) and (c := charm_list[i]).split(": ", 1)[-1] != "-" else "")
        for i, n in enumerate(names))

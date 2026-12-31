"""Label Studio's work: reading the pages of a label PDF, matching each label to its order, and what is printed on it.
The drawing itself is in label_pdf.py."""
import re
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz
from fastapi import HTTPException

import bot_rule
import box_names
import catalogue as cat
import label_fit
import label_text
import order_names
import query_form
from label_pdf import Alert, Big, GREEN, RED, truncate
from core import BOT_RULE, COLOURS_OUT, LABEL_GROUPS, db, one_line
from order_ids import MIN_ID_DIGITS, id_digits, norm_id, shared_digits
from products import product_table
from pieces import (
    GIFT_NOTE, _PAID, charm_spot, clean_buyer_name, free_charms, name_parts, pen_names, per_item, piece_charms,
    split_charms,
)


def match_orders(detected: List[str], orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Keep every digit and the sub-order boundary; accept the two printed separators.
    def key(value: str) -> str:
        return value.strip().upper().replace("-", "_")

    keys = {key(value) for value in detected if value.strip()}
    exact = [order for order in orders if key(order.get("order_id") or "") in keys]
    if exact:
        return exact
    # Meesho customers often send the purchase-order number without the "_1" sub-order ending that the label
    # prints. Accept a saved order whose ID is exactly that number (every digit equal; no fuzzy matching).
    bases = {k.rsplit("_", 1)[0] for k in keys if re.fullmatch(r"\d{12,}_\d+", k)}
    based = [order for order in orders if key(order.get("order_id") or "") in bases]
    if based:
        return based
    # The same digits saved with other characters ("Order#3571..."): an exact match too.
    digit_keys = {id_digits(k) for k in keys} | {id_digits(re.sub(r"_\d+$", "", k)) for k in keys}
    digit_keys = {d for d in digit_keys if len(d) >= 12}
    same = [o for o in orders if id_digits(o.get("order_id") or "") in digit_keys]
    if same:
        return same
    # Rule: a short match counts only for a saved ID that was cut off (screenshots show "Order #3581446382401..."):
    # the label's ID must start with ALL of its digits, 8 or more. Two different complete IDs never match, however
    # many digits they share. The longest one wins; different orders tied on it come back together (needs review).
    # Meesho labels only: a Flipkart label (OD...) needs the order's complete ID.
    labels = {id_digits(re.sub(r"_\d+$", "", k)) for k in keys if not k.startswith("OD")}
    best, found = 0, []
    for order in orders:
        saved = id_digits(re.sub(r"[_-]\d{1,2}$", "", (order.get("order_id") or "").strip()))
        n = len(saved)
        if n < MIN_ID_DIGITS or n < best or not any(len(d) > n and d.startswith(saved) for d in labels):
            continue
        if n > best:
            best, found = n, []
        found.append(order)
    return found


def partial_digits(detected: List[str], matches: List[Dict[str, Any]]) -> int:
    """How many leading digits a first-8-digits match shares (0 when the IDs are the same)."""
    if not matches or not detected:
        return 0
    saved = id_digits(matches[0].get("order_id") or "")
    for d in detected:
        label = id_digits(d)
        if saved in (label, id_digits(re.sub(r"[_-]\d+$", "", d.strip()))):
            return 0
    return max(shared_digits(d, matches[0].get("order_id") or "") for d in detected)


def label_status(detected, matches):
    if not detected:
        return "no_id"
    if not matches:
        return "not_found"
    same_order = len({(m.get("order_id") or "").upper().replace("-", "_") for m in matches}) == 1
    if (len(matches) != 1 and not same_order) or len({v.upper().replace("-", "_") for v in detected}) != 1:
        return "needs_review"
    return "matched"  # several rows with one order ID are a combo's items


def label_buyer(text: str) -> str:
    """The customer's name printed with the delivery address on a Meesho or Flipkart label."""
    m = re.search(r"(?im)^\s*(?:shipping\s*/\s*)?customer address\s*:?[ \t]*(?:\n\s*)+([^\n]+)", text or "")
    return clean_buyer_name(m.group(1)) if m else ""


def sub_order(detected: List[str]) -> tuple:
    """("3593...", 4) for a Meesho label 3593..._4, else ("", 0)."""
    m = re.fullmatch(r"(\d{12,})[_-](\d{1,2})", detected[0].strip()) if len(detected) == 1 else None
    return (m.group(1), int(m.group(2))) if m else ("", 0)


def same_purchase(order_id: str, base: str) -> bool:
    """A saved ID is the label's purchase order: every digit, or a cut-off one (8+ digits) the label's ID starts with,
    as match_orders accepts it."""
    saved = id_digits(re.sub(r"(?<=\d{8})[_-]\d{1,2}$", "", (order_id or "").strip()))
    return saved == base or id_digits(order_id) == base or (len(saved) >= MIN_ID_DIGITS and base.startswith(saved))


def plan_labels(pages: List[tuple], orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Match every label of a PDF: [(detected IDs, quantity printed, product)] -> [{matches, status, piece, pieces, qty,
    check, share}]. share "2,2,4": this label's names are 2 of the 4, after the first 2 (packs of 2, labels for 2+).
    Meesho prints a bulk order as one label per piece (_1, _2 ... _7) while the customer's names are saved together in
    one order. Rule: one name per label, in order. When the number of names and labels differ, every label shows all
    the names and needs a review (check=True)."""
    plan, groups = [], {}
    takes = [label_fit.label_takes(p[2] if len(p) > 2 else "", p[1]) for p in pages]
    for i, (detected, qty) in enumerate(p[:2] for p in pages):
        found = match_orders(detected, orders) if detected else []
        plan.append({"matches": found, "status": label_status(detected, found), "piece": 0, "pieces": 0, "qty": qty, "check": False, "share": ""})
        base, n = sub_order(detected)
        if base:
            groups.setdefault(base, []).append((i, n))
    for members in groups.values():
        rows = {m["id"]: m for i, _ in members for m in plan[i]["matches"]}
        nums = {n for _, n in members}
        if len(rows) > 1:  # each label has its own saved order, or it's a combo: then each label is one of its sets
            same = all(len(plan[i]["matches"]) == len(rows) for i, _ in members) and len({m["order_id"] for m in rows.values()}) == 1
            if same and len(nums) > 1 and nums == set(range(1, len(nums) + 1)):
                for i, n in members:
                    plan[i].update(piece=n, pieces=len(nums))
            continue
        whole = nums == set(range(1, len(nums) + 1))  # _1 to _N are all in this PDF
        row = next(iter(rows.values()), None)
        names = name_parts(row.get("product_name") or "") if row else []
        if len(nums) == 1 and whole:  # a single label
            saved_qty = str((row or {}).get("quantity") or "").strip()
            i = members[0][0]
            if len(names) > 1 and saved_qty == str(len(names)) and takes[i] < len(names):
                plan[i].update(check=True, status="needs_review")  # the other pieces' labels aren't in this PDF
            continue
        per = {n: takes[i] for i, n in members}  # how many names each label takes
        share = whole and len(names) in (len(nums), sum(per.values()))
        for i, n in members:
            if share and len(names) == sum(per.values()) != len(nums):
                plan[i]["share"] = f"{sum(v for k, v in per.items() if k < n)},{per[n]},{len(names)}"
            if share:
                plan[i].update(matches=[row], status="matched")
            if not row or plan[i]["matches"]:
                plan[i].update(piece=n, pieces=len(nums) if whole else 0)
            if plan[i]["matches"] and len(names) > 1 and not share:
                plan[i].update(check=True, status="needs_review")
    return plan


def label_order(order: Dict[str, Any], detected: List[str], piece: int, pieces: int, qty: int, share: str = "") -> Dict[str, Any]:
    """The order as printed on one label of a bulk order: this piece's name (and charm) and the label's own quantity."""
    base, _ = sub_order(detected)
    if not piece or not base or not same_purchase(order.get("order_id") or "", base):
        return order
    out = {**order, "quantity": str(qty)}
    if piece > 1:
        out["extra_pens"] = ""  # an order's extra pens are printed once, on its first label
    aligned = piece_charms(order.get("product_name") or "", order.get("charm") or "")
    for key in ("product_name", "charm"):
        value = aligned if key == "charm" else order.get(key) or ""
        parts = name_parts(value if key == "product_name" or "|" in value or "\n" in value else "")
        start, count, total = (int(x) for x in share.split(",")) if share else (piece - 1, 1, pieces)
        if pieces > 1 and len(parts) == total:
            mine = parts[start:start + count]
            out[key] = "" if key == "product_name" and set(mine) == {"-"} else " | ".join(mine)  # "-": its name isn't given yet
    return out


def open_pdf(data: bytes) -> fitz.Document:
    try:
        return fitz.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Could not open PDF: {e}")


def caption_lines(order: Dict[str, Any]) -> List[str]:
    return [f"  {ln.strip()}" for ln in (order.get("caption") or "").splitlines() if ln.strip()][:4]


LABEL_NOTE = 400  # letters of a note on the label: a longer one would make the names too small to read


def label_note(notes: Any) -> str:
    """The note as the label prints it. A very long one is shortened and says where the rest is; what staff must check
    ("Check charm: 88") always stays."""
    note = one_line(notes)
    if len(note) <= LABEL_NOTE:
        return note
    checks = [x for x in note.split("; ") if x.startswith("Check")]
    told = "; ".join(x for x in note.split("; ") if not x.startswith("Check"))
    told = told if len(told) <= LABEL_NOTE else told[:LABEL_NOTE].rsplit(" ", 1)[0] + " ... (READ THE FULL NOTE ON THE ORDERS PAGE)"
    return "; ".join([told, *checks])


def order_stamp(order: Dict[str, Any], check: bool = False) -> tuple:
    """The customisation box for one order: the name (large), its caption lines (passport covers), charm, notes.
    check: a bulk order whose names and labels don't add up, so all names are shown for the packer to check."""
    names = order_names.piece_names(order)
    each = [x.strip() for x in (order.get("charm") or "").split("|")]
    if 1 < len(names) <= 10:  # several pieces under one label: a line for each, with its own charm
        big = [Big(f"{i}. {one_line(x)}" + (f"  ·  {one_line(each[i - 1])}" if len(each) == len(names) and each[i - 1] not in ("", "-") else ""))
               for i, x in enumerate(names, 1)]
    else:
        big = [Big(one_line(order.get("product_name")) or "-")]
    pens, due = extra_pen_lines([order])
    return (
        f"{'CHECK: ALL NAMES OF THIS ORDER' if check else 'CUSTOMISATION'}\tQty: {one_line(order.get('quantity')) or '1'}",
        [PANEL_NOTE] + ([Alert(EXTRA_NOTE)] if due else []) + big
        + caption_lines(order) + pens
        + [
            f"Charm: {one_line(order.get('charm')) or '-'}" + (f" · Colour: {one_line(order['colour'])}" if order.get("colour") else ""),
            f"Notes: {label_note(order.get('notes')) or '-'}",
        ],
        RED if check else GREEN,
    )


def combo_stamp(items: List[Dict[str, Any]]) -> tuple:
    """A combo's box: each item with its own name (large), charm(s) and caption lines."""
    lines: List[str] = [PANEL_NOTE]
    for o in items:
        what = " + ".join(dict.fromkeys(t.strip() for t in re.findall(r"Item: ([^;]+)", o.get("notes") or "")))
        lines.append(Big(f"{what or 'Item'}: {one_line(o.get('product_name')) or '-'}"))
        lines += caption_lines(o)
        if o.get("charm") or o.get("colour"):
            lines.append(" · ".join(x for x in (f"Charm: {one_line(o['charm'])}" if o.get("charm") else "",
                                                 f"Colour: {one_line(o['colour'])}" if o.get("colour") else "") if x))
    pens, due = extra_pen_lines(items)
    lines += pens
    if due:
        lines.insert(1, Alert(EXTRA_NOTE))
    notes = next((n for n in (re.sub(r"(?:^|;\s*)Item:[^;]*", "", o.get("notes") or "").strip("; ") for o in items) if n), "")
    if notes:
        lines.append(f"Notes: {label_note(notes)}")
    return ("CUSTOMISATION", lines, GREEN)


async def query_alerts(rows: List[Dict[str, Any]]) -> List[str]:
    """Owner (19 Dec 2026): what open queries for these orders tell the packer (Team Inquiry Chat; Clear removes
    them), and gift wrap from the order's notes. 'QUERY: ...' lines are printed as notes, the rest in red."""
    out: List[str] = []
    if any("GIFT WRAP" in (r.get("notes") or "").upper() for r in rows):
        out.append(GIFT_NOTE)
    ids = [r["order_id"] for r in rows if r.get("order_id")]
    chats = [(r.get("channel") or "", r.get("customer_phone") or "") for r in rows if r.get("customer_phone")]
    if not ids and not chats:
        return out
    found = await db().fetch(
        """SELECT * FROM (SELECT inquiry_topic, inquiry_reason, inquiry_option, inquiry_need_by, inquiry_photos, inquiry_details,
                  inquiry_message, unanswered,
                  coalesce(inquiry_status, '') IN ('open','in_progress') AND (inquiry_order_id = ANY($1::text[])
                    OR (inquiry_order_id = '' AND number_label = ANY($2::text[]) AND customer_phone = ANY($3::text[]))) AS asked,
                  unanswered <> '' AND number_label = ANY($2::text[]) AND customer_phone = ANY($3::text[]) AS left_open
                FROM wa_contacts) c WHERE asked OR left_open""",
        ids, [c[0] for c in chats], [c[1] for c in chats])
    wanted = {norm_id(i) for i in ids}
    if chats and any(wanted & {norm_id(i) for i in re.findall(r"^Order ID: (.+)$", b["body"], re.M)} for b in await db().fetch(
            "SELECT body FROM wa_messages WHERE number_label = ANY($1::text[]) AND customer_phone = ANY($2::text[]) "
            "AND direction='in' AND body LIKE 'Order form%' AND body ~ '\\nPhotos: [1-9]'",
            [c[0] for c in chats], [c[1] for c in chats])):
        out.append("CUSTOMER PHOTO IN CHAT, CHECK THE CHAT")  # sent with the order form
    for f in found:
        if f["left_open"]:  # Owner (31 Dec 2026): a photo, voice note or link that the bot left for the team
            out.append(f"QUERY: {' '.join(f['unanswered'].split())[:80]}")
        if not f["asked"]:
            continue
        topic = f["inquiry_topic"] or query_form.topic_of_reason(f["inquiry_reason"])
        if f["inquiry_reason"] == "unanswered" and not f["inquiry_message"]:
            continue  # only such a note, in progress: printed above
        if topic == "gift" and f["inquiry_option"] == "wrap":
            continue  # printed from the order's notes
        for line in query_form.label_alerts(topic, f["inquiry_option"], f["inquiry_need_by"], f["inquiry_photos"],
                                            f["inquiry_details"] or f["inquiry_message"]):
            if line not in out:
                out.append(line)
    return out


def add_alerts(stamp: tuple, alerts: List[str]) -> tuple:
    if not alerts or not stamp:
        return stamp
    head, lines, colour = stamp
    lines = list(lines)
    at = 1 if lines and lines[0] == PANEL_NOTE else 0
    red = [Alert(a) for a in alerts if not a.startswith("QUERY:")]
    lines[at:at] = red
    lines += [a for a in alerts if a.startswith("QUERY:")]
    return (head, lines, colour)


NEW_SKU_NOTE = "NEW SKUS FOUND"


def new_label_sku(text: str, hit: Optional[Dict[str, Any]], title: str) -> Optional[Dict[str, str]]:
    """The label's SKU when it isn't in Products yet (or what it holds isn't known), else None."""
    if hit and cat.items_in(cat.product_text(hit)):
        return None
    sku, market, desc = label_text.label_sku(text)
    return {"sku": sku, "marketplace": market, "title": desc or title} if sku else None


def add_new_sku(stamp: Optional[tuple], found: Optional[Dict[str, str]]) -> Optional[tuple]:
    """Owner (20 Dec 2026): a label whose SKU isn't in Products says NEW SKUS FOUND in red."""
    return add_alerts(stamp, [f"{NEW_SKU_NOTE}: {truncate(found['sku'], 40)}"]) if stamp and found else stamp


LABEL_FONT_SIZE = 8.0  # every label box uses this size
PANEL_NOTE = "(**check product Name in panel)"  # printed on every label box


def _piece_value(o: Dict[str, Any], name: str, field: str) -> str:
    """One name's own charm / colour from an order row: "A | B" with "11 | 44" (by place) or "A: black | B: brown"
    (by name) -> B's value. One value for all pieces stays whole; a list that doesn't add up gives ''."""
    value = (o.get(field) or "").strip()
    names = order_names.piece_names(o)
    if len(names) == 1 and " / " in names[0]:
        names = [x.strip() for x in names[0].split(" / ") if x.strip()]
    each = [x.strip() for x in value.split("|")]
    if len(each) < 2 or len(names) < 2:
        return value
    kinds = [cat.items_in(m.group(1)) if (m := re.match(r"\s*([^:]{1,40}):", x)) else [] for x in each]
    if all(kinds) and len({k[0] for k in kinds}) > 1:
        return value  # "Wallet: 16 | Leather keychain: 47": the caller takes its own item's (per_item)
    plain = lambda s: re.sub(r"\W+", "", s.casefold())  # noqa: E731
    tagged = {}
    for part in each:
        m = re.match(r"\s*([^:]{1,40}):\s*(.+)$", part)
        if m:
            tagged[plain(m.group(1))] = m.group(2).strip()
    if plain(name) in tagged:
        return tagged[plain(name)]
    if len(each) == len(names) and name not in names:  # "Set 1: Asha" is printed as Asha
        names = [order_names._WHOSE_RX.sub("", x) or x for x in names]
    if len(each) == len(names) and name in names:
        return re.sub(r"^\s*[^:]{1,40}:\s*", "", each[names.index(name)]) if tagged else each[names.index(name)]
    return ""


def listing_products(listing: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """The listing's product names by item type, one entry per piece of a set: {"wallet": ["MK Wallet"], ...}."""
    table = product_table()
    named, _ = cat.parse_products((listing or {}).get("products_fixed") or "", table)
    by_item: Dict[str, List[str]] = {}
    for pname, n in named:
        by_item.setdefault(table[pname.lower()][1], []).extend([pname] * n)
    return by_item


EXTRA_NOTE = "EXTRA NAME / CHARM (Rs 20) / PEN (Rs 40) ASKED - ADD THE EXTRA ONLY AFTER PAYMENT"
MISSING_NOTE = "DETAILS MISSING: ASKED THE CUSTOMER - CHECK THE CHAT BEFORE MAKING"
NOT_CAPTION_NOTE = "CHECK: CUSTOMER CHOSE CAPTION PASSPORT COVER, BUT THIS SKU IS NOT A CAPTION COVER"


def extra_pen_lines(rows: List[Dict[str, Any]]) -> Tuple[List[str], bool]:
    """Rule: extra pens the customer asked for (Rs 40 each) are listed "(extra)" until staff confirm the payment,
    then "(paid for extra)". (lines, payment still due)."""
    lines, due = [], False
    for o in rows:
        for name in pen_names(o.get("extra_pens") or ""):
            paid = o.get("extra_paid") or name.endswith(_PAID)
            name = one_line(name.removesuffix(_PAID))
            lines.append(Big(f"Pen  Name - {name if name != '-' else '? (ask the customer)'}{_PAID if paid else ' (extra)'}"))
            due = due or not paid
    return lines, due


def piece_extras(item: str, o: Dict[str, Any], name: str, charm: str, n: int) -> Tuple[List[str], List[str]]:
    """Rule (Master Prompt): only the names and charms the SKU's items take are used; the ones beyond are extra
    (Rs 20 each). (extra names, extra charms) of one piece row; charms already paid for are not extra."""
    names = [x for x in getattr(name, "extra", []) if not box_names.paid(x)]  # "Ravi (4 pencils, paid)": paid for earlier
    if item in cat.NO_EXTRA:
        return [], []  # Rule (BOT Rule sheet): no extra option on this item: the first name and charm are used
    if not charm or _PAID.strip() in charm or not item or not cat.NEEDS.get(item, (True, True))[1]:
        return names, []
    if re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", charm) or "logo" in charm.lower() or "photo" in charm.lower():
        return names, []
    each = [c for c in split_charms(charm) if c != "-"]
    allowed = free_charms(item, order_names.caption_cover(o)) * max(1, n)
    return names, [c for c in dict.fromkeys(each[allowed:]) if c not in each[:allowed]]  # the same charm again is not one more charm


def own_charms(o: Dict[str, Any]) -> bool:
    """The row gives each piece its own charms ("1, 32 | 1, 31"): the free ones count for every piece, not for the row."""
    parts = [x.strip() for x in (o.get("charm") or "").split("|")]
    return len(parts) > 1 and len(parts) == len(order_names.piece_names(o)) and not all(
        (m := re.match(r"\s*([^:]{1,40}):", x)) and cat.items_in(m.group(1)) for x in parts)


def own_waiting(o: Dict[str, Any], name: str, item: str) -> str:
    """The unpaid extra charms of one piece: "Asha: 4; Ravi: 28" -> "4" for Asha; without names, the row's."""
    value = one_line(o.get("extra_charms"))
    parts = [re.match(r"\s*([^:;]{1,40}):\s*(.+)$", x) for x in value.split(";") if x.strip()]
    if not parts or not all(parts):
        return value
    return ", ".join(m.group(2).strip() for m in parts if order_names._same_name(m.group(1), name)
                     or any(order_names.same_item(i, item) for i in cat.items_in(m.group(1))))


def row_pieces(pieces: List[tuple]) -> Dict[tuple, int]:
    """How many pieces of each item an order row is for on this label (its charms are shared by them)."""
    out: Dict[int, int] = {}
    for _item, o, _name, n in pieces:
        out[(id(o), _item)] = out.get((id(o), _item), 0) + n
    return out


def product_stamp(rows: List[Dict[str, Any]], title: str, qty: int, listing: Optional[Dict[str, Any]]) -> Optional[tuple]:
    """The box with every product by the shop's product name, each with its own name and charm:
         MK Wallet  Name - Abhishek  Charm - 22
         Metal Keychain  Name - Abhishek
    A label for 2+ sets of a combo lists "Set 1", its products, then "Set 2" and so on; 2+ of one product: "Quantity 1",
    "Quantity 2" (Rule: one name given -> the same name on every set; several -> one per set, label_fit.share_names). None when it doesn't fit this layout (a big bulk order): the older box is used."""
    rows = label_fit.fit_rows(rows, title, qty)  # Rule (Master Prompt): only what the label's SKU and quantity need
    pieces = label_fit.label_pieces(rows, title, qty)
    total = sum(n for *_, n in pieces)
    if not pieces or total > 20:
        return None
    table = product_table()
    by_item = listing_products(listing)  # e.g. wallet -> [MK Wallet]
    missing = extra_due = False
    row_n = row_pieces(pieces)
    charms_seen: set = set()

    def pname_for(item: str, k: int) -> str:
        names = next((v for i, v in by_item.items() if order_names.same_item(i, item)), [])
        return names[k % len(names)] if names else cat.default_product_name(item, title, table, (listing or {}).get("sku", ""))

    sets: List[List[str]] = [[] for _ in range(max(1, qty))]
    totals: Dict[str, int] = {}
    for item, _, _, n in pieces:
        totals[item] = totals.get(item, 0) + n
    done: Dict[str, int] = {}
    in_row: Dict[tuple, int] = {}  # which of the row's names this piece is
    unsure: List[str] = []
    for item, o, name, n in pieces:
        per_set = max(1, totals[item] // max(1, qty))  # pieces of this product in one set
        charm = _piece_value(o, name, "charm")
        place = in_row.get((id(o), item), 0)
        in_row[(id(o), item)] = place + 1
        row_names, row_charms = order_names.piece_names(o), [x.strip() for x in (o.get("charm") or "").split("|")]
        if len(row_names) == len(row_charms) > 1 and place < len(row_names) and row_names[place] == str(name) and ":" not in (o.get("charm") or ""):
            charm = row_charms[place]  # two sets with the same name keep their own charms
        if charm and re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", charm):  # "Wallet: 5 | Keychain: 3": this item's own charm
            charm = per_item(charm, [item], False).get(item, "")
        given = (o.get("charm") or "").strip()
        if one_line(name) and not charm and "|" in given and len(row_names) > 1 and len(row_charms) != len(row_names) \
                and cat.NEEDS.get(item, (True, True))[1] and f"Check charm: {one_line(given)}" not in unsure:
            unsure.append(f"Check charm: {one_line(given)}")  # charms that can't be told apart: never left out silently
        if not one_line(name):
            charm = ""  # Rule: an item without its details is printed by its product name only (the bot asks for them)
        # Rule (BOT Rule sheet): the customer's colour (chat or form) is printed when the item comes in it, else
        # "Check Colour"; "Wallet: Black | Diary: Red" gives each item its own
        colour = one_line(_piece_value(o, name, "colour"))
        if colour and re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", colour):
            colour = per_item(colour, [item], False).get(item, "")
        elif not colour and "|" in (o.get("colour") or "") and ":" not in o["colour"]:
            colour = one_line(o["colour"])  # colours that can't be told apart: Check Colour, never left out silently
        caption = caption_lines(o) if item == "passport cover" else []
        takes_name = not item or cat.NEEDS.get(item, (True, True))[0]
        missing = missing or (takes_name and not one_line(name))
        # Rule (Master Prompt): names / charms beyond what the item takes are marked "(extra)" until staff confirm
        # the Rs 20 payment, then "(paid for extra)"
        paid = bool(o.get("extra_paid"))
        each_own = own_charms(o)
        x_names, x_charms = piece_extras(item, o, name, charm, n if each_own else row_n[(id(o), item)])
        if (id(o), item) in charms_seen and not each_own:
            x_charms = []  # a row's charms are counted once for all its pieces
        charms_seen.add((id(o), item))
        mark = _PAID if paid else " (extra)"
        extra_due = extra_due or (not paid and bool(x_names or x_charms)) or bool((o.get("extra_charms") or "").strip())
        back = getattr(name, "back", "")
        shown = one_line(name) + (f"  Back side - {one_line(back)}" if back else "") + \
            (f", {', '.join(one_line(x) for x in x_names)}{mark}" if x_names else "")
        if x_charms:
            kept = [c for c in split_charms(charm) if c != "-"]
            charm = ", ".join(kept[:len(kept) - len(x_charms)]) + f", {', '.join(x_charms)}{mark}"
        waiting = own_waiting(o, one_line(name), item)
        if waiting and charm:
            charm += f", {waiting} (extra)"
        # 3 charms for 3 sets: one per set, in the order given
        each_charm = split_charms(charm) if len(totals) > 1 and qty > 1 and per_set == 1 and "extra)" not in charm else []
        if len(each_charm) != n or n < 2:
            each_charm = []
        box = getattr(name, "box", [])  # a box of pencils: which name is on how many of them
        if box and not name.fits and (note := f"Check pencils: the numbers don't make a box of {name.size}") not in unsure:
            unsure.append(note)
        for j in range(n):
            if each_charm:
                charm = each_charm[j]
            idx = done.get(item, 0)
            done[item] = idx + 1
            k = idx // per_set
            line = pname = pname_for(item, idx % per_set)
            if takes_name and one_line(name):
                line += f"  Name - {shown}"
                if charm and charm != "-" and (not item or cat.NEEDS.get(item, (True, True))[1] or "logo" in charm.lower()):
                    line += f"  Charm - {one_line(charm)}"
                if len(box) == 1:
                    line = f"{pname}  Name - {one_line(name)} (all {box[0][1]} pencils)"
                elif box:
                    line = f"{pname} ({name.size} pencils)"
            shown_colour = bot_rule.label_colour(BOT_RULE, pname, item, colour, cat.items_in) if colour else ""
            if shown_colour == bot_rule.CHECK_COLOUR:
                shown_colour += f" ({truncate(colour, 40)})"  # what the customer asked for
            elif shown_colour and bot_rule._fits(colour, bot_rule.colours_out(BOT_RULE, COLOURS_OUT, pname, item, cat.items_in)[0]):
                shown_colour = f"{bot_rule.CHECK_COLOUR} ({truncate(colour, 40)}, out of stock)"
            if shown_colour:
                line += f"  Colour - {shown_colour}"
            each_name = [f"{one_line(x)} - {p} {box_names.word(p)}" + ("" if not b else _PAID if paid or box_names.paid(name.extra[b - 1]) else " (extra)")
                         for b, (x, p) in enumerate(box)] if len(box) > 1 else []
            sets[min(k, len(sets) - 1)] += [Big(line), *map(Big, each_name)] + caption
    pens, pens_due = extra_pen_lines(rows)
    extra_due = extra_due or pens_due
    lines: List[str] = [PANEL_NOTE]
    # Rule (Master Prompt): whenever the bot asks the customer back, the label says so in red bold for the team
    if missing:
        lines.append(Alert(MISSING_NOTE))
    if extra_due:
        lines.append(Alert(EXTRA_NOTE))
    if any(o.get("_not_caption") for o in rows):
        lines.append(Alert(NOT_CAPTION_NOTE))
    lines += [Alert(x) for x in unsure]
    saved_qty = [int(o["quantity"]) for o in rows if str(o.get("quantity") or "").strip().isdigit()]
    if any(getattr(name, "box", []) and int(q) == name.size * max(1, qty) for *_, name, _n in pieces for q in saved_qty):
        saved_qty = []  # "10" for a box of 10: the pencils, not 10 boxes
    if len(rows) == 1 and saved_qty and saved_qty[0] > qty and len(order_names.piece_names(rows[0])) == 1 and total == qty:
        lines.append(f"Check: order saved as Qty {saved_qty[0]}, label is Qty {qty}")
    elif len(totals) > 1 and saved_qty and max(saved_qty) > qty and any(len(order_names.piece_names(o)) > qty for o in rows):
        lines.append(f"Check: order saved as Qty {max(saved_qty)}, label is Qty {qty}")
    elif len(totals) == 1 and saved_qty and cat.has_set(title) and max(saved_qty) > (takes := label_fit.label_takes(title, qty)) \
            and any(len(order_names.piece_names(o)) > takes for o in rows):
        lines.append(f"Check: order saved as Qty {max(saved_qty)}, label is Qty {qty}")
    for k, items in enumerate(sets, 1):
        if qty > 1:
            lines.append(f"{'Set' if len(totals) > 1 else 'Quantity'} {k}")
        lines += items
    lines += pens
    notes = next((n for n in (re.sub(r"(?:^|;\s*)(?:Item:[^;]*|Replaces cancelled order[^;]*)", "", o.get("notes") or "").strip("; ")
                              for o in rows) if n), "")
    if notes:
        lines.append(f"Notes: {label_note(notes)}")
    return (f"CUSTOMISATION\tQty: {qty}", lines, GREEN)


def places_in_row(names: List[str], nth: int, of: int, pieces: List[Any], blanks: bool) -> Dict[str, int]:
    """Where a piece's name is among the names of its row. A box of pencils can hold several of them, so the name of a box
    that has none yet comes after all the others."""
    if any(getattr(x, "box", []) for x in pieces):
        named = sum(1 for x in pieces if one_line(x))
        return {"at": nth if nth < named else len(names) + nth - named, "of": len(names) + of - named if blanks else 0}
    return {"at": nth, "of": of if blanks else 0}


def label_details(rows: List[Dict[str, Any]], title: str, qty: int, listing: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every item of the label's SKU with what is saved for it and what is still needed, e.g.
    [{"item": "metal keychain", "label": "Metal Keychain", "name": "", "charm": "", "need": ["name"], "row": ..., "mode": "new"}].
    Pieces with a name each (a bulk order, a pack, several sets) have an entry each, also the ones whose name is missing, so
    the customer can answer by number. "pieces": how many an entry is for when none of them has a name yet.
    mode: "row" (its own row), "append" (a row shared by the set), "new" (no row yet), "add" (a row whose names are shared
    out, one per set)."""
    rows = label_fit.fit_rows(rows, title, qty)
    pieces = label_fit.label_pieces(rows, title, qty)
    many = sum(n for *_, n in pieces) > 20  # a big bulk order: its box doesn't mark extra names, so none are asked for
    table = product_table()
    by_item = {i: v[0] for i, v in listing_products(listing).items() if v}
    row_n = row_pieces(pieces)
    charms_seen: set = set()
    out: List[Dict[str, Any]] = []
    key = lambda o: o.get("id") or id(o)  # noqa: E731
    named = {(key(o), item) for item, o, name, _ in pieces if one_line(name)}  # rows that already name a piece of this item
    blanks = {(key(o), item) for item, o, name, _ in pieces if not one_line(name)}
    split: List[tuple] = []
    for item, o, name, n in pieces:  # 6 names for 10 pieces: the 4 without a name are asked for one by one
        split += [(item, o, name, 1)] * n if not one_line(name) and (key(o), item) in named else [(item, o, name, n)]
    totals: Dict[str, int] = {}
    parts: Dict[Any, int] = {}  # lines of the list: of an item, and of an item in one row
    for item, o, _, n in split:
        totals[item] = totals.get(item, 0) + n
        for x in (item, (key(o), item)):
            parts[x] = parts.get(x, 0) + 1
    done: Dict[Any, int] = {}
    for item, o, name, _n in split:
        at, nth = done.get(item, 0), done.get((key(o), item), 0)
        done[item], done[(key(o), item)] = at + _n, nth + 1
        names = order_names.piece_names(o)
        blank = not one_line(name)
        shared = len(names) > 1 or (blank and (key(o), item) in named)  # this row's names are for several pieces
        listed = shared and parts[item] > 1
        again = not listed and any(order_names.same_item(e["item"], item) and e["name"] == one_line(name) for e in out)
        label = next((v for i, v in by_item.items() if order_names.same_item(i, item)), "") or \
            cat.default_product_name(item, title, table, (listing or {}).get("sku", ""))
        in_set = 0
        if len(totals) > 1 and (listed or parts[item] > 1 and "_piece" in o):  # which one it is: "Diary (Set 3)"
            in_set = at + 1 if totals[item] == qty > 1 else 0
            label += f" (Set {in_set})" if in_set else f" ({at + 1})"
        takes_name, takes_charm = cat.NEEDS.get(item, (True, True)) if item else (True, True)
        given = [x.strip() for x in (o.get("charm") or "").split("|")]
        charm = _piece_value(o, name, "charm") if not blank else "" if not shared else \
            given[0] if len(given) == 1 else given[at] if len(given) == totals[item] else ""
        if charm and re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:", charm):
            charm = per_item(charm, [item], False).get(item, "")
        need = (["name"] if takes_name and blank else []) + \
               (["charm"] if takes_charm and not charm.strip(" -") and blank else [])
        each_own = own_charms(o)
        x_names, x_charms = ([], []) if many or o.get("extra_paid") else \
            piece_extras(item, o, name, charm, _n if each_own else row_n[(id(o), item)])
        if (id(o), item) in charms_seen and not each_own:
            x_charms = []
        charms_seen.add((id(o), item))
        asked = [x.strip() for x in (o.get("extra_names") or "").split("|")]
        x_names = [x for x in x_names if one_line(x) not in asked]  # already asked: waiting for the payment
        if again and not x_names and not x_charms:
            continue  # the same item again (a second set): asked once
        tags = order_names.items_of(o)
        mine = not tags or any(order_names.same_item(i, item) for i in tags)
        by_name = bool(order_names.item_names(names))  # "Diary: Asha | Pen: Ravi"
        if o.get("_stray"):
            mode = "new"  # the saved rows are for items this SKU doesn't have: never overwritten
        elif shared and mine and not by_name:
            mode = "add"  # a row with one name per set: the answer is added to its names, never written over them
        elif shared and mine and blank and (key(o), item) in named:
            mode = "append"  # the same, each name written with its item: "Diary: Neha" is added
        elif item and tags and mine:
            mode = "row"  # its own row
        elif not tags and names:
            mode = "append"  # one row for the set, names labelled by item: add "Pen: X" to it
        elif not tags and not any(e["row"] == o.get("id") and e["mode"] == "row" for e in out):
            mode = "row"  # an empty row: the first item fills it (and it gets tagged with that item)
        else:
            mode = "new"  # a new row for this item, same order ID
        out.append({"item": item, "label": label, "name": one_line(name), "charm": one_line(charm), "need": need,
                    "row": o.get("id", ""), "mode": mode, "tagged": bool(tags),
                    "extra_names": [one_line(x) for x in x_names], "extra_charms": x_charms,
                    "not_caption": bool(o.get("_not_caption")) and item == "passport cover",
                    # its place among the names of a shared row ("Asha | - | Ravi"), and how many places there are
                    **(places_in_row(names, nth, parts[(key(o), item)], [x for i, r, x, _ in split if r is o and i == item],
                                     (key(o), item) in blanks) if shared else {}),
                    **({"in_box": ", ".join(box_names.write(one_line(x), k) for x, k in name.box)} if len(getattr(name, "box", [])) > 1 else {}),
                    **({"set": in_set} if in_set else {}), **({"pieces": _n} if "name" in need and _n > 1 else {})})
    return out


def label_missing(rows: List[Dict[str, Any]], title: str, qty: int, listing: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """label_details when the customer must be asked something: a missing name or charm, or one too many. Else empty."""
    out = label_details(rows, title, qty, listing)
    return out if any(e["need"] or e["extra_names"] or e["extra_charms"] for e in out) else []


async def save_extras(entries: List[Dict[str, Any]]) -> None:
    """Rule (Master Prompt): extra names / charms found at label time wait for staff to confirm the Rs 20 payment
    (Orders and Chats show them with Payment confirmed / Drop). Extra charms move to the order's extra charms."""
    for row_id in {e["row"] for e in entries if e["row"]}:
        mine = [e for e in entries if e["row"] == row_id]
        row = await db().fetchrow("SELECT product_name, charm, extra_charms, extra_names, extra_paid FROM orders WHERE id=$1", row_id)
        if not row or row["extra_paid"]:
            continue
        before = [x.strip() for x in (row["extra_names"] or "").split("|") if x.strip()]
        names = " | ".join(dict.fromkeys(before + [x for e in mine for x in e.get("extra_names", [])]))
        parts, waiting = [x.strip() for x in (row["charm"] or "").split("|")], row["extra_charms"] or ""
        for e in mine:
            spot = charm_spot(dict(row), e["name"], e["item"])
            tag = re.match(r"\s*[^:]{1,40}:\s*", parts[max(spot, 0)]) if spot >= 0 else None
            tag = tag.group(0) if tag else ""
            kept, moved = split_charms(parts[max(spot, 0)][len(tag):]), []
            for c in e.get("extra_charms", []):
                if c in kept:
                    kept.reverse(); kept.remove(c); kept.reverse()  # the last one given is the extra
                    moved.append(c)
            if moved:
                parts[max(spot, 0)] = tag + ", ".join(kept)
                text = ", ".join(moved)
                waiting = "; ".join(x for x in (waiting, f"{e['name']}: {text}") if x) if spot >= 0 else \
                    ", ".join(x for x in (waiting, text) if x)
        charm = " | ".join(parts)
        if names != (row["extra_names"] or "") or charm != (row["charm"] or ""):
            await db().execute("UPDATE orders SET extra_names=$2, charm=$3, extra_charms=$4 WHERE id=$1",
                               row_id, names, charm, waiting)


COURIER_WORDS = {"xpressbees": r"xpress\s*bees", "valmo": r"valmo", "shadowfax": r"shadow\s*fax", "delhivery": r"delhivery",
                 "ekart": r"e-?\s*kart", "dtdc": r"dtdc", "ecom express": r"ecom\s*express", "amazon": r"amazon\s*shipping"}


def label_courier(text: str, couriers: List[str]) -> int:
    """Where the label's courier comes in the shop's courier order (unknown couriers after all of them)."""
    low = (text or "").lower()
    for k, name in enumerate(couriers):
        rx = COURIER_WORDS.get(name.lower(), re.escape(name.lower()))
        if re.search(rx, low):
            return k
    return len(couriers)


def label_sort_key(i: int, text: str, rows: List[Dict[str, Any]], title: str, cfg: Dict[str, Any]) -> tuple:
    """(courier, name group, set size, name) for the label download order. Groups: names starting A-Z, with a number,
    misc (photo / logo / emoji / symbol first), blank (no order or no name)."""
    courier = label_courier(text, cfg.get("couriers") or [])
    first = ""
    for o in rows:
        names = order_names.piece_names(o)
        if names:
            first = re.sub(r"^\s*[A-Za-z &]{2,30}:\s*", "", names[0]).strip()  # "Wallet: Asha" -> "Asha"
            break
    photo = any(re.search(r"\blogo\b|\bphoto\b|\bimage\b", f"{o.get('charm', '')} {o.get('product_name', '')}", re.I) for o in rows)
    if not rows or not first:
        group = "blank"
    elif photo or not first[0].isalnum():
        group = "misc"
    elif first[0].isdigit():
        group = "numeric"
    else:
        group = "az"
    groups = cfg.get("groups") or list(LABEL_GROUPS)
    size = max(len(cat.items_in(title)) if title else 0, len({i for o in rows for i in order_names.items_of(o)}), 1)
    order = (cfg.get("sizes") or {}).get(group) or list(range(1, 11))
    size_rank = order.index(min(size, 10)) if min(size, 10) in order else len(order)
    return (courier, groups.index(group) if group in groups else len(groups), size_rank, first.casefold(), i)

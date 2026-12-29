"""Every name to engrave, sorted by machine job: the .txt file for the laser and the list page in front of a label PDF.

Both use the same sections (TXT_SECTIONS), so their headings and counts always agree:
  LEATHER STRIP NAMES - every leather item (wallet, purse, clutch, passport cover, sunglasses cover, leather keychain,
                        luggage tag, card holder), also from combos, plus the diaries
  then one section per other product; a combo's keychain or pen is listed with the other keychains or pens
  NAME MISSING lists Order IDs that must not be engraved.
One line is one piece. The list page also shows the label's page number.
"""
from __future__ import annotations

import html
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import catalogue as cat

_SIDE_RE = re.compile(r"(?:other|back|second|another|2nd|dusri|doosri|peeche|piche|reverse)\s*side[^:\-]*[:\-]\s*(.+)", re.I)


def label_product(text: str, catalogue: Iterable[Dict[str, str]]) -> Tuple[str, int]:
    """(product title, quantity) printed on a Meesho / Flipkart label page ('' / 1 when unclear)."""
    _, title, qty = label_listing(text, catalogue)
    return title, qty


def label_listing(text: str, catalogue: Iterable[Dict[str, str]]) -> Tuple[Optional[Dict[str, str]], str, int]:
    """(the catalogue listing the label's SKU is, or None; product title; quantity)."""
    hit: Optional[Dict[str, str]] = None
    lines = [ln.strip() for ln in (text or "").splitlines()]
    products = list(catalogue)
    title, qty = "", 1
    # Meesho: "Product Details" then SKU / Size / Qty / Color / Order No. headers, then their values
    try:
        at = lines.index("Product Details")
        heads = lines[at + 1: at + 6]
        if [h.lower() for h in heads[:3]] == ["sku", "size", "qty"]:
            vals = lines[at + 6: at + 11]
            sku = vals[0] if vals else ""
            if len(vals) > 2 and vals[2].isdigit():
                qty = max(1, min(int(vals[2]), 50))
            hit = cat.sku_match(sku, products, "meesho")
            if hit:
                title = listing_title(hit)
    except ValueError:
        pass
    # Meesho invoice: the product description sits under the Description...Total headers, until the HSN code
    if not title and "Description" in lines:
        start = lines.index("Description")
        try:
            end_hdr = lines.index("Total", start)
            desc = []
            rest = lines[end_hdr + 1: end_hdr + 14]
            for k, ln in enumerate(rest):
                if re.fullmatch(r"\d{4,8}", ln) or ln.upper().startswith("HSN"):
                    # the Qty column comes next: the first whole number after the HSN code
                    q = next((x for x in rest[k + 1:k + 4] if re.fullmatch(r"\d{1,2}", x)), "")
                    if q:
                        qty = max(1, min(int(q), 50))
                    break
                desc.append(ln)
            title = " ".join(desc).strip()
        except ValueError:
            pass
    # Flipkart: "1 SKU | Product title" rows (the 1 is the row number; "4 QTY - SKU" when the row holds 4)
    if not title:
        rows = flipkart_rows(lines)
        if rows:
            sku, printed, _ = rows[0]
            # Rule (Master Prompt): the label's quantity is the number of sets: every row of this SKU counts
            qty = max(1, min(sum(q for s, _, q in rows if s.casefold() == sku.casefold()), 50))
            hit = cat.sku_match(sku, products, "flipkart")
            title = listing_title(hit) if hit else printed
    return hit, title[:300], qty


def listing_title(hit: Dict[str, str]) -> str:
    """The listing's title with its checked contents; a Caption passport cover is named, as many titles leave it out."""
    title = cat.product_text(hit)
    if re.search(r"caption", f"{hit.get('products_fixed') or ''} {hit.get('sku') or ''}", re.I) and not re.search(r"caption", title, re.I):
        m = re.match(r"\[set:[^\]]*\]", title)
        title = f"{m.group(0)} Caption{title[m.end():]}" if m else f"Caption {title}"
    return title


_FK_ROW = re.compile(r"^\d{1,2}\s+(.+?)\s*\|\s*(.+)$")
_FK_QTY = re.compile(r"^(\d{1,3})\s*QTY\s*-\s*", re.I)


def flipkart_rows(lines: List[str]) -> List[Tuple[str, str, int]]:
    """[(SKU, description, quantity)] of a Flipkart label's "SKU ID | Description" rows. Each row starts with its row
    number; Flipkart puts "N QTY - " before the SKU when the row holds N pieces, so "1 20 QTY - Blue-Diary-StPen" is
    the saved SKU Blue-Diary-StPen, 20 of it (not a new SKU)."""
    rows: List[Tuple[str, str, int]] = []
    for ln in lines:
        m = _FK_ROW.match(ln)
        if m:
            sku, q = m.group(1).strip(), 1
            pre = _FK_QTY.match(sku)
            if pre:
                sku, q = sku[pre.end():].strip(), int(pre.group(1))
            if sku:
                rows.append((sku, m.group(2).strip(), max(1, q)))
    return rows


def label_sku(text: str) -> Tuple[str, str, str]:
    """(SKU, marketplace, product description) printed on a label, whether or not the SKU is saved; ("", "", "") if none."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    try:
        at = lines.index("Product Details")
        if [h.lower() for h in lines[at + 1: at + 4]] == ["sku", "size", "qty"]:
            sku = (lines[at + 6: at + 7] or [""])[0]
            desc = ""
            if "Description" in lines:
                start = lines.index("Description")
                end = lines.index("Total", start) if "Total" in lines[start:] else start
                rest = []
                for ln in lines[end + 1: end + 14]:
                    if re.fullmatch(r"\d{4,8}", ln) or ln.upper().startswith("HSN"):
                        break
                    rest.append(ln)
                desc = " ".join(rest)
            return sku[:120], "meesho", desc[:300]
    except ValueError:
        pass
    rows = flipkart_rows(lines)
    if rows:
        return rows[0][0][:120], "flipkart", rows[0][1][:300]
    return "", "", ""


_FRONT_BACK = re.compile(r"^\s*front\s*(?:side)?\s*[:\-]\s*(.*?)\s*[,;|]\s*back\s*(?:side)?\s*[:\-]\s*(.*?)\s*$", re.I | re.S)
_ONE_OTHER = re.compile(r"^\s*(.*?)\s*\(one side\)\s*[,;|]\s*(.*?)\s*\((?:other|second|back) side\)\s*$", re.I | re.S)


def front_back(name: str) -> Optional[Tuple[str, str]]:
    """The two sides of one piece: "Front: SP Living / 8150975380, Back: Ground Floor". " / " is a new line on that side."""
    m = _FRONT_BACK.match(name or "") or _ONE_OTHER.match(name or "")
    if not m or re.search(r"\bback\s*(?:side)?\s*[:\-]", m.group(1) + "|" + m.group(2), re.I):
        return None  # more than one piece
    return m.group(1), m.group(2)


def sides(order: Dict[str, Any]) -> str:
    """'Name     Other side' for a two-sided metal keychain, else just the name."""
    name = (order.get("product_name") or "").strip()
    both = front_back(name)
    if both:
        return "     ".join(re.sub(r"\s+/\s+", " ", x) for x in both if x)
    m = _SIDE_RE.search(order.get("notes") or "")
    back = m.group(1).strip().strip("'\"") if m else ""
    back = re.split(r"\s*;\s*", back)[0]
    return f"{name}     {back}" if back and name else name


class PieceName(str):
    """A piece's name (Master Prompt): .extra holds names given beyond the one the piece takes (Rs 20 each, printed
    "(extra)" until staff confirm the payment) and .back a metal keychain's back side (free)."""
    extra: List[str] = []
    back: str = ""

    def __new__(cls, name: str, extra: Iterable[str] = (), back: str = "") -> "PieceName":
        s = super().__new__(cls, name)
        s.extra, s.back = [x for x in extra if x], back
        return s


TWO_SIDED = ("metal keychain", "keychain")


def caption_cover(order: Dict[str, Any]) -> bool:
    """A Caption passport cover: the label's SKU is one (fit_rows); without a known SKU, caption lines saved or the
    customer's word (form or chat)."""
    if "_caption" in order:
        return order["_caption"]
    return bool((order.get("caption") or "").strip()) or bool(re.search(r"caption\s+passport", order.get("notes") or "", re.I))


def extra_piece(item: str, order: Dict[str, Any], first: str, rest: List[str]) -> "PieceName":
    """Rule (BOT Rule sheet): names beyond the one a piece takes. Items with no extra option keep only the first name;
    a Caption passport cover takes 3 names free; otherwise the rest are extra (Rs 20 each)."""
    if item in cat.NO_EXTRA:
        return PieceName(first)
    if item == "passport cover" and caption_cover(order):
        return PieceName(" / ".join([first] + list(rest[:2])), rest[2:])
    return PieceName(first, rest)


def item_of(order: Dict[str, Any]) -> str:
    m = re.search(r"Item:\s*([^;]+)", order.get("notes") or "")
    if not m:
        return ""
    found = cat.items_in(m.group(1))
    return found[0] if found else ""


def items_of(order: Dict[str, Any]) -> List[str]:
    """Every item an order row is for: "Item: Keychain; Item: Passport cover" -> both (each once)."""
    found: List[str] = []
    for tag in re.findall(r"Item:\s*([^;]+)", order.get("notes") or ""):
        found += [i for i in cat.items_in(tag) if i not in found]
    return found


def same_item(a: str, b: str) -> bool:
    """Listings say "keychain" where an order says "metal keychain" (and pens the same way)."""
    kind = lambda i: "keychain" if "keychain" in i else "pen" if i.endswith("pen") else i  # noqa: E731
    return kind(a) == kind(b)


# two pieces under one label: couple wallets, "2-in-1 ... for Men & Women", a pack of 2
_PAIR_RX = re.compile(r"couple|\bpair\b|\b(?:2|two)\s*-?\s*(?:in\s*-?\s*(?:1|one)|pcs?|pieces?|pack)\b|\b(?:set|pack|combo)\s*of\s*(?:2|two)\b|"
                      r"\b(?:men|him|gents)\s*(?:&|and)\s*(?:women|her|ladies)\b|\b(?:pack|set|combo)\s*of\s*\d|\b\d+\s*(?:pcs?|pieces)\b", re.I)
# says whose or which piece a name is for, never engraved: "Man: Ustak | Woman: Roshu", "Brown: Asma"
_WHOSE_RX = re.compile(r"^\s*(?:men|man|women|woman|male|female|boy|girl|gents?|lad(?:y|ies)|his|her|him|husband|wife|"
                       r"black|brown|tan|blue|navy|green|pink|red|white|grey|gray|maroon|beige|other|"
                       r"(?:book|diary|piece|item|set|wallet|purse|passport(?: cover)?|pen)\s*\d*)\s*:\s*", re.I)


def one_two_sided(name: str) -> bool:
    """One piece's two sides ("Front: A | Back: B"), not a list holding such pieces ("Front: A, Back: B | Ravi")."""
    return bool(front_back(name)) and not any(front_back(x) for x in (name or "").split("|") if "|" in name)


def piece_names(order: Dict[str, Any]) -> List[str]:
    if one_two_sided(order.get("product_name") or ""):
        return [order["product_name"].strip()]  # "Front: A | Back: B": one piece
    return [x.strip() for x in re.split(r"[|\n]", order.get("product_name") or "") if x.strip()]


def item_names(names: List[str]) -> List[Tuple[List[str], str]]:
    """Names written with their item: "Wallet: Asha", "Asha, wallet" or "Asha (wallet)" -> ([wallet], "Asha")."""
    out = []
    for text in names:
        m = re.match(r"\s*([A-Za-z &]{2,30}?)\s*:\s*(.+)$", text, re.S)
        if m and cat.items_in(m.group(1)):
            out.append((cat.items_in(m.group(1)), m.group(2).strip()))
            continue
        m = re.match(r"(.+?)\s*(?:,|-|\()\s*(?:on |for )?([A-Za-z]+(?: [A-Za-z]+)?)\s*\)?\s*$", text, re.S)
        if m and cat.items_in(m.group(2)):
            out.append((cat.items_in(m.group(2)), m.group(1).strip()))
    return out


_PACK_N = re.compile(r"\b(?:pack|set|combo)\s*(?:of\s*)?(\d{1,2}|two)\b|\b(\d{1,2}|two)\s*(?:pcs?|pieces?)\b|\b(2|two)\s*-?\s*in\s*-?\s*(?:1|one)\b", re.I)
_PAIR_WORD = re.compile(r"\b(?:couples?|pair|duo|combo|twin|set)\b", re.I)


def label_takes(title: str, qty: int) -> int:
    """How many names one label takes for a product of one kind: its quantity x the pieces in one pack ("Pack of 2",
    "Passport Cover Duo"). "for Men & Women" is not a pack. A combo of different items takes one name per set."""
    qty = max(1, qty)
    if len(cat.items_in(title) if title else []) > 1:
        return qty
    plain = re.sub(r"^\s*\[set:[^\]]*\]\s*", "", title or "", flags=re.I)
    m = _PACK_N.search(plain)
    size = next((x for x in m.groups() if x), "1") if m else "2" if _PAIR_WORD.search(plain) else "1"
    return qty * max(1, 2 if size.lower() == "two" else int(size), sum(cat.set_counts(title).values()))


_PACK_RX = re.compile(r"\b(?:pack|set|combo)\s*of\s*\d|\b\d+\s*(?:pcs|pieces|in\s*1)\b", re.I)


def sku_rows(orders: List[Dict[str, Any]], title: str) -> List[Dict[str, Any]]:
    """Rule (Master Prompt): the SKU decides a label's items. Details saved for an item the SKU doesn't have (a pen on a
    diary order) are left out. Only when the SKU's contents are known ("[set: ...]", checked by the shop).
    When every saved detail is for other items (a diary saved as wallet + keychain): one name is used for the SKU's
    items; different names are not guessed: printed blank with a "Check" note, and the bot asks the customer.
    A Flipkart order can hold several SKUs under one ID, so there the name may belong to another label: never moved."""
    if not orders or not cat.has_set(title):
        return orders
    sku = cat.items_in(title)
    if not sku:
        return orders
    fits = lambda item: any(same_item(item, i) for i in sku)  # noqa: E731
    kept: List[Dict[str, Any]] = []
    strays: List[Tuple[str, str, str]] = []  # (item, name, charm) saved for an item that isn't in this SKU
    for o in orders:
        own, names = items_of(o), piece_names(o)
        labelled = item_names(names)
        if names and len(labelled) == len(names):  # "Diary: Asha | Wallet: Asha": each name says its item
            # for a one-item SKU the item's own word isn't part of the name ("Diary: Asha" -> Asha)
            mine = [clean if len(sku) == 1 else x for x, (kinds, clean) in zip(names, labelled) if any(fits(i) for i in kinds)]
            if len(mine) < len(names) or mine != names:
                strays += [(kinds[0], x, o.get("charm") or "") for kinds, x in labelled if not any(fits(i) for i in kinds)]
                if not mine:
                    continue
                o = {**o, "product_name": " | ".join(mine)}
            if own and not any(fits(i) for i in own):
                o, own = {**o, "notes": _without_tags(o)}, []  # the names say it better than the row's own item
        if own and not any(fits(i) for i in own):
            strays.append((own[0], (o.get("product_name") or "").strip(), o.get("charm") or ""))
        elif any(not fits(i) for i in own):
            tags = "; ".join(f"Item: {i.capitalize()}" for i in own if fits(i))
            kept.append({**o, "notes": "; ".join(x for x in (tags, _without_tags(o)) if x)})
        else:
            kept.append(o)
    if kept or not strays:
        return kept or orders
    first, names = orders[0], list({n.casefold(): n for _, n, _ in strays if n}.values())
    notes, tags = _without_tags(first), "; ".join(f"Item: {i.capitalize()}" for i in sku)
    if len(names) == 1 and not str(first.get("order_id") or "").upper().startswith("OD"):
        given = [re.sub(r"^[A-Za-z ]{2,20}:\s*", "", c).strip() for _, _, x in strays for c in x.split("|")]
        found = list(dict.fromkeys(c for c in given if re.match(r"\d{1,2}\s*(?:\(|$)", c))) or list(dict.fromkeys(c for c in given if c))
        if len(found) > 1:
            notes = "; ".join(x for x in (notes, "Check charm: " + " / ".join(found)) if x)
        return [{**first, "product_name": names[0], "charm": found[0] if len(found) == 1 else "",
                 "notes": "; ".join(x for x in (tags, notes) if x)}]
    seen = ", ".join(dict.fromkeys(f"{i} - {n}" for i, n, _ in strays if n))
    return [{**first, "product_name": "", "charm": "", "_stray": True,
             "notes": "; ".join(x for x in (tags, notes, f"Check: saved for {seen}" if seen else "") if x)}]


def _without_tags(order: Dict[str, Any]) -> str:
    return re.sub(r"(?:^|;\s*)Item:[^;]*", "", order.get("notes") or "").strip("; ")


def share_names(names: List[str], n: int) -> List[Tuple[str, int]]:
    """Rule (Master Prompt): the label's quantity is the number of sets and each takes one name, in the order given:
    names beyond are extra (kept on the last one), too few leave the rest blank (the bot asks); 2 names for 4 sets: 2 each."""
    names = [_WHOSE_RX.sub("", x) or x for x in names]
    if len(names) > n:
        return [(x, 1) for x in names[:n - 1]] + [(PieceName(names[n - 1], names[n:]), 1)]
    if n % len(names) == 0:
        return [(x, n // len(names)) for x in names]
    return [(x, 1) for x in names] + [("", 1)] * (n - len(names))


_CAPTION_NOTE = re.compile(r"\s*[^;.]*\bcaption\s+passport[^;.]*[;.]?", re.I)


def _key(name: str) -> str:
    both = front_back(name)
    return " ".join(re.findall(r"[^\W_]+", (both[0] if both else name).casefold())) or name.strip()


def _same_name(a: str, b: str) -> bool:
    """"Asha", "asha" and "Asha Rao" saved in different rows are one person's name, written again."""
    x, y = _key(a).split(), _key(b).split()
    return bool(x and y) and (x == y or set(x) <= set(y) or set(y) <= set(x))


def _own_part(value: str, names: List[str], k: int, item: str) -> str:
    """The charm / colour of a row's k-th name: "1 | 2", "Asha: 1 | Ravi: 2" or "Wallet: 1 | Diary: 2"."""
    parts = [x.strip() for x in (value or "").split("|")]
    tags = [re.match(r"\s*([^:]{1,40}):\s*(.*)$", x) for x in parts]
    kinds = [cat.items_in(m.group(1)) if m else [] for m in tags]
    if all(kinds):
        mine = [m.group(2).strip() for m, ks in zip(tags, kinds) if any(same_item(i, item) for i in ks)]
        return mine[k] if k < len(mine) else mine[0] if len(mine) == 1 else ""
    if len(parts) == len(names):
        return tags[k].group(2).strip() if tags[k] else parts[k]
    named = next((m.group(2).strip() for m in tags if m and _same_name(m.group(1), names[k])), None)
    return named if named is not None else parts[0] if len(parts) == 1 and not tags[0] else ""


def _row_pieces(o: Dict[str, Any], item: str, cap: int, single: bool) -> List[Dict[str, Any]]:
    """The pieces an order row holds for one item: [{name, charm, colour, back, row, at}]."""
    names = piece_names(o)
    given = item_names(names)
    if names and len(given) == len(names):
        names = [x for kinds, x in given if any(same_item(i, item) for i in kinds)]
    elif items_of(o) and not any(same_item(i, item) for i in items_of(o)):
        return []
    split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()] if len(names) == 1 and not front_back(names[0]) else []
    if len(split) == cap > 1:
        names = split
    back = ""
    if item in TWO_SIDED and cap == 1 and len(names) == 2 and not any(front_back(x) for x in names):
        names, back = names[:1], names[1]  # Rule: a metal keychain's back side is free
    return [{"name": _WHOSE_RX.sub("", x) or x, "charm": _own_part(o.get("charm") or "", names, k, item), "back": back,
             "colour": _own_part(o.get("colour") or "", names, k, item), "row": o, "at": k}
            for k, x in enumerate(names) if _key(x) not in ("", "-")]


def fit_rows(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Dict[str, Any]]:
    """Owner (24 Dec 2026): the label holds only what its SKU and quantity need. The rows to print from:
    - sku_rows: only the SKU's items;
    - several rows (or a bigger quantity) saved for one item, more than the label takes: a form sent again or two of the
      same item in a combo. Each different name is used once with its latest charm and colour, the names beyond are extra;
    - Caption passport cover only when the SKU is one: else 1 name and 2 charms per cover, the rest (also caption
      lines) is extra, and the label says so (_not_caption)."""
    orders = sku_rows(orders, title)
    if not orders or not cat.has_set(title) or any("_caption" in o for o in orders):
        return orders
    sku, counts = cat.items_in(title), cat.set_counts(title)
    caption, combo = bool(re.search(r"caption", title, re.I)), len(sku) > 1
    rows = []
    for o in orders:
        asked = caption_cover(o)
        o = {**o, "_caption": caption}
        if "passport cover" in sku and asked and not caption:
            lines = " ".join((o.get("caption") or "").split())
            o.update(_not_caption=True, _caption_text=lines, caption="",
                     notes="; ".join(x for x in (t.strip(" ;.") for t in _CAPTION_NOTE.sub(";", o.get("notes") or "").split(";")) if x))
            names = piece_names(o)
            if len(names) == 1 and not front_back(names[0]) and (not combo or items_of(o) == ["passport cover"]):
                split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()]
                takes = label_takes(title, qty) if not combo else qty * counts.get("passport cover", 1)
                if len(split) > max(1, takes):  # the form's 2nd and 3rd name boxes are for a Caption cover
                    o["product_name"] = " | ".join(split)
        rows.append(o)
    if any(o.get("_stray") or o.get("_shared") for o in rows):
        return rows  # several labels under one order: which name is whose isn't known here
    pieces = _pieces(rows, title, qty)
    age = {id(o): (str(o.get("created_at") or ""), k) for k, o in enumerate(rows)}
    fixed: List[Dict[str, Any]] = []
    done: List[str] = []
    for item in sku:
        cap = qty * next((c for i, c in counts.items() if same_item(i, item)), 1) if combo else label_takes(title, qty)
        own = [o for o in rows if _row_pieces(o, item, cap, not combo)]
        if combo and any(not items_of(o) and len(item_names(piece_names(o))) < len(piece_names(o)) for o in own):
            continue  # one name for the whole set
        # a row of another item that also names this one: every item's details were saved together, later
        moved = [o for o in own if items_of(o) and not any(same_item(i, item) for i in items_of(o))]
        total = sum(n for i, _, _, n in pieces if same_item(i, item))
        if not own or not (total > cap or (moved and len(own) > 1)):
            continue
        done.append(item)
        by_age = sorted(own, key=lambda o: age[id(o)], reverse=True)  # the latest first
        found = [_row_pieces(o, item, cap, not combo) for o in by_age]
        latest = found[0]
        if any(by_age[0] is o for o in moved) and len(latest) >= cap:
            found = [latest]  # every item was given again, later: that is what counts
        if len(latest) >= cap and all(any(_same_name(x["name"], y["name"]) for y in latest) for f in found[1:] for x in f):
            picks = latest
        else:
            picks = []
            if all(len(f) == 1 for f in found):
                found = found[::-1]  # a name per row: in the order they were given
            # a row's first name goes with its own charm and colour; a copy of another row's name doesn't
            flat = [x for f in found for x in f]
            for x in sorted(flat, key=lambda x: x["at"] > 0 and any(y["at"] == 0 and _same_name(x["name"], y["name"]) for y in flat)):
                old = next((y for y in picks if _same_name(x["name"], y["name"])), None)
                if old is None:
                    picks.append(x)
                elif len(found) > 1 and x["at"] == old["at"] and age[id(x["row"])] > age[id(old["row"])]:
                    picks[picks.index(old)] = x
            if len(picks) <= cap:
                picks.sort(key=lambda x: (age[id(x["row"])], x["at"]))
        keep, rest = picks[:cap], picks[cap:]
        rest = [x for k, x in enumerate(rest) if not any(_key(x["name"]) == _key(y["name"]) for y in keep + rest[:k])]
        if len(keep) < cap and cap % len(keep) == 0:
            keep = keep * (cap // len(keep))
        last = len(keep) - 1
        for k, x in enumerate(keep):
            over = [y["name"] for y in rest] if k == last and item not in cat.NO_EXTRA else []
            o = x["row"]
            fixed.append({**o, "product_name": x["name"], "charm": x["charm"], "quantity": str(qty),
                          # colours that can't be told apart go to the label as given: it prints Check Colour
                          "colour": x["colour"] or ("" if "|" not in (o.get("colour") or "") or ":" in o["colour"] else o["colour"]),
                          "notes": "; ".join(t for t in (
                              f"Item: {item.capitalize()}", _without_tags(o),
                              f"Check charm: {o['charm']}" if o.get("charm") and not x["charm"] and cat.NEEDS[item][1] else "") if t),
                          "_piece": PieceName(x["name"], over, x["back"]),
                          "_caption_text": o.get("_caption_text", "") if not any(y["row"] is o for y in keep[:k]) else ""})
    if not fixed:
        return rows
    is_done = lambda i: any(same_item(i, d) for d in done)  # noqa: E731
    left = []
    for o in rows:
        names = item_names(piece_names(o))
        kinds = items_of(o) or [i for ks, _ in names for i in ks] or list(sku)
        if not all(is_done(i) for i in kinds):
            left.append(o)
    return left + fixed


def label_pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Everything to engrave for one label, as its SKU and quantity need: (item, its order row, name, how many)."""
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    told: set = set()
    rows = fit_rows(orders, title, qty)
    for item, o, name, n in _pieces(rows, title, qty):
        if str(name).strip() == "-":
            name = ""  # "Asha | - | Ravi": the second piece's name isn't given yet
        extra = list(getattr(name, "extra", []))
        if extra:  # a name written again isn't one more name
            kept = {_key(str(x)) for i, r, x, _ in out if r is o and i == item} | {_key(str(name))}
            extra = [x for k, x in enumerate(extra) if _key(x) not in kept | {_key(y) for y in extra[:k]}]
        if o.get("_caption_text") and same_item(item, "passport cover") and id(o) not in told:
            told.add(id(o))
            extra.append(o["_caption_text"])  # a caption on a cover whose SKU has none
        if extra != list(getattr(name, "extra", [])):
            name = PieceName(str(name), extra, getattr(name, "back", ""))
        out.append((item, o, name, n))
    return _every_piece(out, rows, title, qty)


def _every_piece(pieces: List[Tuple[str, Dict[str, Any], str, int]], rows: List[Dict[str, Any]], title: str,
                 qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Rule (Master Prompt): the SKU and the label's quantity decide how many pieces there are, whatever quantity the
    customer wrote. Too few names: shared out evenly (1 name for 3 pieces: all 3; 2 names for 4: 2 each), else the rest
    have no name yet (6 names for 10 pieces: 4 are blank on the label and asked for)."""
    if not cat.has_set(title) or any(o.get("_shared") for o in rows):
        return pieces  # what the SKU holds isn't checked, or the order is on several labels
    counts = cat.set_counts(title)
    for item in cat.items_in(title):
        mine = [k for k, p in enumerate(pieces) if same_item(p[0], item)]
        have = sum(pieces[k][3] for k in mine)
        short = max(1, qty) * next((c for i, c in counts.items() if same_item(i, item)), 1) - have
        if not mine or short <= 0:
            continue
        if short % have == 0 and have == len(mine) and all(pieces[k][2] for k in mine):
            for k in mine:
                pieces[k] = (*pieces[k][:3], 1 + short // have)
            continue
        kind, o, name, n = pieces[mine[-1]]
        if name:
            pieces.insert(mine[-1] + 1, (kind, o, "", short))
        else:
            pieces[mine[-1]] = (kind, o, "", n + short)
    return pieces


def _pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Everything to engrave for one label: (item, its order row, name, how many). Rules:
    - a combo has each of its items once per set: "4 items" for a 4-in-1 counts the items, it isn't 4 sets;
    - an item the listing names but the order's item rows don't is printed without a name (the bot asks for it);
    - a couple set's or bulk order's names are separate pieces;
    - a set holding 2 of an item ('[set: 2 passport cover]', from the shop's checked contents) has 2 pieces of it per set."""
    in_title = cat.items_in(title) if title else []
    counts = cat.set_counts(title)
    tagged = [items_of(o) for o in orders]
    known = [i for t in tagged for i in t]
    distinct: List[str] = []
    for i in known:
        if not any(same_item(i, d) for d in distinct):
            distinct.append(i)
    combo = len(in_title) > 1 or len(distinct) > 1
    checked = len(in_title) > 1 and cat.has_set(title)
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    for o, own in zip(orders, tagged):
        if "_piece" in o:
            out.append((own[0], o, o["_piece"], 1))  # fitted to the SKU already (fit_rows)
            continue
        names = piece_names(o)
        try:
            n = max(1, min(int(str(o.get("quantity") or "").strip() or qty), 50))
        except ValueError:
            n = qty
        if combo and n == max(len(in_title), len(distinct)):
            n = qty
        if checked:
            n = qty  # Rule (Master Prompt): the label's quantity is the number of sets, whatever number the customer wrote
        base = n
        for item in own or in_title or [""]:
            per_set = next((c for i, c in counts.items() if same_item(i, item)), 1)
            n = base * per_set if base == qty else base  # an order quantity already counting the pieces stays as it is
            if title and not combo and len(names) == 1 and per_set == 1 and base > qty and not _PACK_RX.search(title):
                n = qty  # Rule: one name saved with "Qty 2" on a label for 1: the label is what ships (the box says to check)
            if checked and names:  # each set's name in its own row: "Asha" and "Ravi" for 2 sets are one each, not two each
                rows = sum(any(same_item(i, item) for i in t) and bool(piece_names(x)) for x, t in zip(orders, tagged))
                n = n // rows if rows > 1 and n % rows == 0 else n
            if len(names) == 1 and not front_back(names[0]):
                split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()]
                if len(split) > 1 and n == len(split):  # "Mehtab / Ayesha" on 2 passport covers: one name each
                    names = split
            pair, asked = bool(_PAIR_RX.search(title or "")), n
            if not combo and len(names) > 1 and len(in_title) == 1:
                # Rule (Master Prompt): the SKU and the label's quantity decide how many names are used, not the number
                # the customer gave: 10 names on a label for 1 diary is 1 name and 9 extra
                takes = label_takes(title, qty)
                pair = len(names) <= takes
                n = n if pair else takes
            if not names:
                out.append((item, o, "", n))
            elif combo:  # "Wallet: Asha | Keychain: Ravi": this item's own name
                given_for = item_names(names)
                mine = [x for kinds, x in given_for if any(same_item(i, item) for i in kinds)]
                # every name is labelled for other items ("Wallet: Asha" on a keychain): this item's name is missing
                whole = "" if given_for and len(given_for) == len(names) else (o.get("product_name") or "").strip()
                pool = mine or ([] if given_for else piece_names(o))  # "Dr. Asha / Asha Rao": a choice, kept whole
                if n > 1 and len(pool) > 1:  # Rule: the customer's names are shared out set by set
                    out += [(item, o, x, k) for x, k in share_names(pool, n)]
                elif len(mine) > 1 and n % len(mine) == 0 and not (item in TWO_SIDED and len(mine) == 2 and n == 1):
                    out += [(item, o, x, n // len(mine)) for x in mine]  # "Wallet: Asha | Wallet: Ravi" for a set with 2 wallets
                elif len(mine) == 2 and item in TWO_SIDED and n == 1:
                    out.append((item, o, PieceName(mine[0], back=mine[1]), n))  # Rule: a metal keychain's back side is free
                elif n == 1 and not given_for and len(own) == 1 and len(pool) > 1:
                    # this item's own row with a name for each of several sets, on a label for one: the rest are extra
                    out.append((item, o, extra_piece(item, o, pool[0], pool[1:]), n))
                elif len(mine) > 1:
                    out.append((item, o, extra_piece(item, o, mine[0], mine[1:]), n))  # Rule: more names than the item takes are extra
                else:
                    out.append((item, o, mine[0] if mine else whole, n))
            elif len(names) > 1 and (pair or n >= len(names) or all(front_back(x) for x in names)):
                each = n // len(names) if n % len(names) == 0 and n > len(names) else 1
                out += [(item, o, _WHOSE_RX.sub("", x) or x, each) for x in names]
                if per_set > 1 and n > each * len(names):  # a pack of 3 with 2 names: the third is still to be asked
                    out.append((item, o, "", n - each * len(names)))
            elif len(names) > 1:
                clean = [_WHOSE_RX.sub("", x) or x for x in names]
                if item in TWO_SIDED and len(clean) == 2 and n == 1 and asked == 1:  # Rule: a metal keychain's back side is free
                    out.append((item, o, PieceName(clean[0], back=clean[1]), n))
                else:  # Rule (Master Prompt): one name per piece; the names beyond are extra (Rs 20 each)
                    out += [(item, o, x, 1) for x in clean[:n - 1]]
                    out.append((item, o, extra_piece(item, o, clean[n - 1], clean[n:]), 1))
            else:
                out.append((item, o, (o.get("product_name") or "").strip(), n))
    if combo and known:
        given = {name for _, _, name, _ in out if name}
        for item in in_title:
            if not any(same_item(item, k) for k in known):
                per_set = next((c for i, c in counts.items() if same_item(i, item)), 1)
                # Rule: the rows say which items they are for, so an item with no row has no details yet (printed blank;
                # the bot asks the customer for them)
                out.append((item, orders[0], "", qty * per_set))
    if combo:  # in the order the listing names them
        place = lambda item: next((k for k, i in enumerate(in_title) if same_item(i, item)), len(in_title))  # noqa: E731
        out.sort(key=lambda x: place(x[0]))
    return out


def entries_for_page(page_no: int, orders: List[Dict[str, Any]], title: str, qty: int, detected: str,
                     products: Optional[Dict[str, List[str]]] = None) -> List[Tuple[str, str]]:
    """(section, line) pairs for one label on the list page: the .txt file's names with the label's page number."""
    return [(sec, f"{' / '.join(x for x in lines if x)}   p.{page_no}")
            for sec, lines in txt_blocks_for_page(orders, title, qty, detected, products)]


def keep_gaps(text: str) -> str:
    """HTML shows many spaces as one; the gap between a keychain's front and back must stay visible."""
    return re.sub(" {2,}", lambda m: "&nbsp;" * len(m[0]), text)


def list_html(entries: List[Tuple[str, str]], pdf_name: str) -> str:
    pieces = sum(sec != "missing" and not sec.endswith("#back") for sec, _ in entries)
    parts = [f"<h1>Engraving list</h1><p class='sub'>{html.escape(pdf_name)} &middot; {pieces} pieces</p>"]
    for head, note, names in grouped(entries):
        parts.append(f"<h2>{html.escape(head)} ({len(names)})</h2>" + (f"<p class='hint'>{note}</p>" if note else ""))
        parts.append("<ol>" + "".join(f"<li>{keep_gaps(html.escape(x))}</li>" for x in names) + "</ol>")
    return "".join(parts)


CSS = """
* { font-family: sans-serif; }
h1 { font-size: 16pt; margin: 0 0 2pt 0; }
.sub { font-size: 9pt; color: #666; margin: 0 0 8pt 0; }
h2 { font-size: 11.5pt; margin: 10pt 0 2pt 0; border-bottom: 1px solid #999; }
.n { font-weight: normal; color: #555; }
.hint { font-size: 8.5pt; color: #666; margin: 0 0 3pt 0; }
ol { margin: 0; padding-left: 18pt; }
li { font-size: 10.5pt; margin: 0 0 1.5pt 0; }
"""


def build_list_pdf(entries: List[Tuple[str, str]], pdf_name: str, width: float = 595, height: float = 842) -> Optional[bytes]:
    """A4 page(s) with the engraving list; None when there's nothing to list."""
    if not entries:
        return None
    import io
    import pymupdf as fitz
    story = fitz.Story(html=list_html(entries, pdf_name), user_css=CSS)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    page_rect = fitz.Rect(0, 0, width, height)
    box = page_rect + (36, 36, -36, -36)
    more = True
    while more:
        dev = writer.begin_page(page_rect)
        more, _ = story.place(box)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# The .txt file for the laser engraver: names only, by how each item is engraved
# ---------------------------------------------------------------------------
TXT_SECTIONS = [
    ("leather", "LEATHER STRIP NAMES"),
    ("metal", "METAL KEYCHAIN"),
    ("doctor", "DOCTOR KEYCHAIN"),
    ("advocate", "ADVOCATE KEYCHAIN"),
    ("ca", "CA KEYCHAIN"),
    ("home", "HOME KEYCHAIN"),
    ("metal pen", "METAL PEN"),
    ("glitter pen", "GLITTER PEN"),
    ("pen", "ST PEN"),
    ("bottle", "BOTTLE"),
    ("bracelet", "BRACELET"),
    ("kada", "KADA"),
    ("chain", "NECK CHAIN"),
    ("rakhi", "RAKHI"),
    ("diary", "DIARY"),
    ("unknown", "OTHER / NOT CLEAR"),
    ("missing", "NAME MISSING"),
]
SECTION_NOTE = {"diary": "ALREADY IN LEATHER STRIP NAMES", "missing": "DO NOT ENGRAVE, ASK CUSTOMER"}
LEATHER_ITEMS = {"wallet", "purse", "clutch", "passport cover", "leather keychain", "luggage tag", "sunglasses cover",
                 "card holder"}
TXT_ITEM = {item: item for item in ("pen", "metal pen", "glitter pen", "bottle", "bracelet", "kada", "chain", "rakhi", "diary")}
TXT_HEADINGS = dict(TXT_SECTIONS)
METAL_SECTIONS = ("metal", "doctor", "advocate", "ca", "home")


def metal_kind(title: str) -> str:
    """Which metal keychain heading a product title belongs under."""
    t = (title or "").lower()
    if re.search(r"\bdoctor\b|\bdr\b|\bmbbs\b|\bmedical\b", t):
        return "doctor"
    if re.search(r"advocate|\badv\b|lawyer|vakeel", t):
        return "advocate"
    if re.search(r"\bca\b|chartered", t):
        return "ca"
    if re.search(r"\bhome\b|\bhouse\b|ghar", t):
        return "home"
    return "metal"


def txt_section(item: str, title: str, products: Optional[Dict[str, List[str]]] = None) -> str:
    """The section a piece goes in. Rule (Master Prompt): a Direct on Product item is listed under its own product
    name from the SKU master ("SILVER KADA", "DESIGNER PEN"), as "kada:SILVER KADA"; leather items share one section."""
    if item in LEATHER_ITEMS:
        return "leather"
    if item in ("metal keychain", "keychain"):
        base = metal_kind(title)
    elif item == "pen":
        base = next((i for i in cat.items_in(title) if i in ("glitter pen", "metal pen")), "pen")
    elif item == "bracelet" and "kada" in cat.items_in(title):
        base = "kada"
    else:
        base = TXT_ITEM.get(item, "")
    if base and base != "diary" and products:
        names = products.get(item) or next((v for i, v in products.items() if same_item(i, item) and v), [])
        if names and names[0].upper() != TXT_HEADINGS.get(base):
            return f"{base}:{names[0].upper()}"
    return base


def two_sides(order: Dict[str, Any], name: str) -> Tuple[str, str]:
    """(front, back) of a metal keychain piece; back is "" for one side."""
    both = front_back(name)
    if both:
        return tuple(re.sub(r"\s+/\s+", " ", x) for x in both)  # type: ignore[return-value]
    back = getattr(name, "back", "")
    if not back:
        m = _SIDE_RE.search(order.get("notes") or "")
        back = re.split(r"\s*;\s*", m.group(1).strip().strip("'\"") if m else "")[0]
    return str(name), back


def txt_blocks_for_page(orders: List[Dict[str, Any]], title: str, qty: int, detected: str,
                        products: Optional[Dict[str, List[str]]] = None) -> List[Tuple[str, List[str]]]:
    """(section, lines) blocks for one label: one block per piece, a combo's items each in their own product's section.
    A passport cover's caption lines follow its name."""
    if not orders:
        return [("missing", [detected or "no order ID"])]
    given, orders = orders, fit_rows(orders, title, qty)
    out: List[Tuple[str, List[str]]] = []
    has_combo = len(cat.items_in(title)) > 1 or len({i for o in orders for i in items_of(o)}) > 1
    pieces = label_pieces(orders, title, qty)
    for item, o, name, n in pieces:
        sec = txt_section(item, title, products) if item else "unknown"
        if not sec:
            continue  # belt: nothing to engrave
        if not name:
            short = n > 1 and not has_combo and any(x for _, _, x, _ in pieces)  # 6 names for 10 pieces: "(4 names)"
            out.append(("missing", [(o.get("order_id") or detected or "no order ID")
                                    + (f" ({item})" if has_combo and item else f" ({n} names)" if short else "")]))
            continue
        caption = [ln.strip() for ln in (o.get("caption") or "").splitlines() if ln.strip()]
        # Rule (Master Prompt): extra names are listed "(extra)" until staff confirm the payment, then without it
        extra = [x if o.get("extra_paid") else f"{x} (extra)" for x in getattr(name, "extra", [])]
        line, back = str(name), ""
        if sec.split(":")[0] in METAL_SECTIONS or front_back(name) or getattr(name, "back", ""):
            line, back = two_sides(o, name)
        lines = [line] + extra + (caption if item == "passport cover" or (sec == "leather" and not has_combo) else [])
        if back:  # saved as a pair; grouped() prints them together, "Front Name : A" / "Back Name : B"
            out += [(sec + "#front", lines + ([""] if len(lines) > 1 else [])), (sec + "#back", [back])] * n
            continue
        out += [(sec, lines + ([""] if len(lines) > 1 else []))] * n
    # Rule: extra pens the customer asked for (Rs 40 each) are engraved as pens, "(extra)" until staff confirm payment
    for o in given:
        for name in [x.strip() for x in (o.get("extra_pens") or "").split("|") if x.strip()]:
            paid = o.get("extra_paid") or name.endswith(" (paid for extra)")
            name = name.removesuffix(" (paid for extra)")
            if name == "-":
                out.append(("missing", [(o.get("order_id") or detected or "no order ID") + " (extra pen)"]))
            else:
                out.append((txt_section("pen", "pen"), [name if paid else f"{name} (extra)"]))
    return out


def with_leather(blocks: List[Tuple[str, Any]]) -> List[Tuple[str, Any]]:
    """Rule: a diary's name is engraved on a leather strip: it's listed with the leather strip names only."""
    return [("leather" if sec == "diary" else sec, lines) for sec, lines in blocks]


def out_of_combos(blocks: List[Tuple[str, List[str]]]) -> List[Tuple[str, List[str]]]:
    """Filled PDFs made before 3 Dec 2026 hold their combos as ("combo", ["[WALLET]", "Asha", ""]): give each its own section."""
    heads = {f"[{h}]": k for k, h in TXT_SECTIONS} | {f"[{i.upper()}]": "leather" for i in LEATHER_ITEMS}
    heads["[PEN (TYPE NOT CLEAR)]"] = "pen"  # the ST PEN heading's old name
    out = []
    for sec, lines in blocks:
        if sec == "combo":
            sec, rest = heads.get(lines[0], "unknown"), [x for x in lines[1:] if x]
            lines = rest + ([""] if len(rest) > 1 else [])
        out.append((sec, lines))
    return out


def section_heading(key: str, count: int) -> str:
    return f"{TXT_HEADINGS[key]} ({count})" + (f" - {SECTION_NOTE[key]}" if key in SECTION_NOTE else "")


def front_and_back(front: Any, back: Any) -> Any:
    """Rule (owner, 27 Dec 2026): a two-sided keychain's names stay together, the front name above the back name.
    Lines for the .txt; one line with its page number for the list page."""
    if isinstance(front, str):
        return f"Front Name : {re.sub(r'   p[.][0-9]+$', '', front)}     Back Name : {back}" if back else f"Front Name : {front}"
    names = [x for x in front if x]
    lines = [f"Front Name : {names[0] if names else ''}"] + ([f"Back Name : {back[0]}"] if back else []) + names[1:]
    return lines + [""]


def grouped(blocks: List[Tuple[str, Any]]) -> List[Tuple[str, str, List[Any]]]:
    """(heading, note, entries) in the laser's order. Product-named sections sit where their item's section is. In a
    keychain section with back sides every piece says "Front Name" and "Back Name" (two-sided ones first)."""
    by: Dict[str, List[Any]] = {}
    for sec, x in with_leather(blocks):
        by.setdefault(sec, []).append(x)
    keys: List[str] = []
    for sec in by:
        if sec.split("#")[0] not in keys:
            keys.append(sec.split("#")[0])
    place = {k: i for i, (k, _) in enumerate(TXT_SECTIONS)}
    keys.sort(key=lambda k: place.get(k.split(":")[0], len(place)))
    out: List[Tuple[str, str, List[Any]]] = []
    for key in keys:
        head = TXT_HEADINGS.get(key) or key.split(":", 1)[-1]
        note = SECTION_NOTE.get(key, "")
        backs = by.get(key + "#back")
        if backs:
            out.append((head, note, [front_and_back(f, b) for f, b in zip(by.get(key + "#front", []), backs)]
                        + [front_and_back(x, None) for x in by.get(key, [])]))
        else:
            out.append((head, note, by.get(key, [])))
    return out


def build_txt(blocks: List[Tuple[str, List[str]]], pdf_name: str = "") -> str:
    """Plain text for the laser software: headings, then the names one per line (CRLF for Windows tools)."""
    parts: List[str] = []
    for head, note, entries in grouped(out_of_combos(blocks)):
        parts.append(f"{head} ({len(entries)})" + (f" - {note}" if note else ""))
        for lines in entries:
            parts.extend(lines)
        if parts[-1] != "":
            parts.append("")
    return "\r\n".join(parts).rstrip() + "\r\n" if parts else ""

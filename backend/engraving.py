"""The engraving list page added in front of a label PDF: every name to engrave, by category.

Categories (as the team sorts them in WhatsApp):
  1. Golden strip   - wallet, purse, clutch, passport cover, leather keychain
  2. Metal pen
  3. Metal keychain - two sides written as "Side 1     Side 2"
  then Bracelet, Neck chain, Rakhi (own sections) and "Name missing".
A name is listed once per piece (quantity), with its label number.
"""
from __future__ import annotations

import html
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import catalogue as cat

SECTIONS = [
    ("golden", "1. GOLDEN STRIP", "wallet, purse, clutch, passport cover, leather keychain"),
    ("pen", "2. METAL PEN", ""),
    ("metal", "3. METAL KEYCHAIN", "two sides: Side 1     Side 2"),
    ("bracelet", "BRACELET", ""),
    ("chain", "NECK CHAIN", ""),
    ("rakhi", "RAKHI", ""),
    ("glitter pen", "GLITTER PEN", ""),
    ("diary", "DIARY", ""),
    ("unknown", "PRODUCT NOT CLEAR", "check the label to see which item it is"),
    ("missing", "NAME MISSING", "no order or no name saved for these labels"),
]
ITEM_SECTION = {
    "wallet": "golden", "purse": "golden", "clutch": "golden", "passport cover": "golden", "leather keychain": "golden",
    "sunglasses cover": "golden", "luggage tag": "golden",
    "pen": "pen", "metal pen": "pen", "glitter pen": "glitter pen", "diary": "diary",
    "metal keychain": "metal", "keychain": "metal",
    "bracelet": "bracelet", "kada": "bracelet", "chain": "chain", "rakhi": "rakhi",
}  # belts and card holders aren't engraved
_SIDE_RE = re.compile(r"(?:other|back|second|another|2nd|dusri|doosri|peeche|piche|reverse)\s*side[^:\-]*[:\-]\s*(.+)", re.I)


def label_product(text: str, catalogue: Iterable[Dict[str, str]]) -> Tuple[str, int]:
    """(product title, quantity) printed on a Meesho / Flipkart label page ('' / 1 when unclear)."""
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
                title = hit["title"]
    except ValueError:
        pass
    # Meesho invoice: the product description sits under the Description...Total headers, until the HSN code
    if not title and "Description" in lines:
        start = lines.index("Description")
        try:
            end_hdr = lines.index("Total", start)
            desc = []
            for ln in lines[end_hdr + 1: end_hdr + 8]:
                if re.fullmatch(r"\d{4,8}", ln):
                    break
                desc.append(ln)
            title = " ".join(desc).strip()
        except ValueError:
            pass
    # Flipkart: "1 SKU | Product title"
    if not title:
        for ln in lines:
            m = re.match(r"^(\d{1,2})\s+(.+?\|\s*.+)$", ln)
            if m:
                qty = max(1, min(int(m.group(1)), 50))
                sku, printed = m.group(2).split("|", 1)
                hit = cat.sku_match(sku, products, "flipkart")
                title = hit["title"] if hit else printed.strip()
                break
    return title[:300], qty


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
    back = re.split(r"\s*;\s*", back)[0][:60]
    return f"{name}     {back}" if back and name else name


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
                       r"(?:book|diary|piece|item|wallet|purse|passport(?: cover)?|pen)\s*\d*)\s*:\s*", re.I)


def piece_names(order: Dict[str, Any]) -> List[str]:
    if front_back(order.get("product_name") or ""):
        return [order["product_name"].strip()]  # "Front: A | Back: B": one piece
    return [x.strip() for x in re.split(r"[|\n]", order.get("product_name") or "") if x.strip()]


def label_pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Everything to engrave for one label: (item, its order row, name, how many). Rules:
    - a combo has each of its items once per set: "4 items" for a 4-in-1 counts the items, it isn't 4 sets;
    - an item the listing names but the order doesn't gets the order's name when that's the same on every item, else no name;
    - a couple set's or bulk order's names are separate pieces."""
    in_title = cat.items_in(title) if title else []
    tagged = [items_of(o) for o in orders]
    known = [i for t in tagged for i in t]
    distinct: List[str] = []
    for i in known:
        if not any(same_item(i, d) for d in distinct):
            distinct.append(i)
    combo = len(in_title) > 1 or len(distinct) > 1
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    for o, own in zip(orders, tagged):
        names = piece_names(o)
        try:
            n = max(1, min(int(str(o.get("quantity") or "").strip() or qty), 50))
        except ValueError:
            n = qty
        if combo and n == max(len(in_title), len(distinct)):
            n = qty
        for item in own or in_title or [""]:
            if not names:
                out.append((item, o, "", n))
            elif combo:  # "Wallet: Asha | Keychain: Ravi": this item's own name
                mine = [x.split(":", 1)[1].strip() for x in names if ":" in x and any(same_item(i, item) for i in cat.items_in(x.split(":", 1)[0]))]
                out.append((item, o, mine[0] if mine else (o.get("product_name") or "").strip(), n))
            elif len(names) > 1 and (_PAIR_RX.search(title or "") or n >= len(names) or all(front_back(x) for x in names)):
                each = n // len(names) if n % len(names) == 0 and n > len(names) else 1
                out += [(item, o, _WHOSE_RX.sub("", x) or x, each) for x in names]
            else:
                out.append((item, o, (o.get("product_name") or "").strip(), n))
    if combo and known:
        given = {name for _, _, name, _ in out if name}
        for item in in_title:
            if not any(same_item(item, k) for k in known):
                out.append((item, orders[0], next(iter(given)) if len(given) == 1 else "", min(n for *_, n in out)))
    if combo:  # in the order the listing names them
        place = lambda item: next((k for k, i in enumerate(in_title) if same_item(i, item)), len(in_title))  # noqa: E731
        out.sort(key=lambda x: place(x[0]))
    return out


def entries_for_page(page_no: int, orders: List[Dict[str, Any]], title: str, qty: int, detected: str) -> List[Tuple[str, str]]:
    """(section, line) pairs for one label page. orders: the matched order (or a combo's rows)."""
    if not orders:
        return [("missing", f"{detected or 'no order ID'}   p.{page_no}")]
    out: List[Tuple[str, str]] = []
    for item, o, name, n in label_pieces(orders, title, qty):
        sec = ITEM_SECTION.get(item, "") if item else "unknown"
        if not sec and name:
            continue  # belt / card holder: nothing to engrave
        if not name:
            out.append(("missing", f"{o.get('order_id') or detected}{f' ({item})' if item and len(cat.items_in(title)) > 1 else ''}   p.{page_no}"))
            continue
        line = sides({**o, "product_name": name}) if sec == "metal" or front_back(name) else name
        out += [(sec, f"{line}   p.{page_no}")] * n
    return out


def list_html(entries: List[Tuple[str, str]], pdf_name: str) -> str:
    by: Dict[str, List[str]] = {}
    for sec, line in entries:
        by.setdefault(sec, []).append(line)
    parts = [f"<h1>Engraving list</h1><p class='sub'>{html.escape(pdf_name)} &middot; {sum(len(v) for k, v in by.items() if k != 'missing')} pieces</p>"]
    for key, head, hint in SECTIONS:
        names = by.get(key)
        if not names:
            continue
        parts.append(f"<h2>{head} <span class='n'>({len(names)})</span></h2>")
        if hint:
            parts.append(f"<p class='hint'>{html.escape(hint)}</p>")
        parts.append("<ol>" + "".join(f"<li>{html.escape(x).replace('&amp;nbsp;', '&nbsp;')}</li>" for x in names) + "</ol>")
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
    ("leather", "LEATHER (STRAP)"),
    ("metal", "METAL KEYCHAIN"),
    ("doctor", "DOCTOR KEYCHAIN"),
    ("advocate", "ADVOCATE KEYCHAIN"),
    ("ca", "CA KEYCHAIN"),
    ("home", "HOME KEYCHAIN"),
    ("metal pen", "METAL PEN"),
    ("glitter pen", "GLITTER PEN"),
    ("pen", "PEN (TYPE NOT CLEAR)"),
    ("bottle", "BOTTLE"),
    ("bracelet", "BRACELET"),
    ("kada", "KADA"),
    ("chain", "NECK CHAIN"),
    ("rakhi", "RAKHI"),
    ("diary", "DIARY"),
    ("combo", "COMBOS"),
    ("unknown", "OTHER / NOT CLEAR"),
    ("missing", "NAME MISSING"),
]
LEATHER_ITEMS = {"wallet", "purse", "clutch", "passport cover", "leather keychain", "luggage tag", "sunglasses cover"}
TXT_ITEM = {item: item for item in ("pen", "metal pen", "glitter pen", "bottle", "bracelet", "kada", "chain", "rakhi", "diary")}
TXT_HEADINGS = dict(TXT_SECTIONS)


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


def txt_section(item: str, title: str) -> str:
    if item in LEATHER_ITEMS:
        return "leather"
    if item in ("metal keychain", "keychain"):
        return metal_kind(title)
    if item == "pen":
        return next((i for i in cat.items_in(title) if i in ("glitter pen", "metal pen")), "pen")
    if item == "bracelet" and "kada" in cat.items_in(title):
        return "kada"
    return TXT_ITEM.get(item, "")


def txt_blocks_for_page(orders: List[Dict[str, Any]], title: str, qty: int, detected: str) -> List[Tuple[str, List[str]]]:
    """(section, lines) blocks for one label: each item's name, repeated for the quantity; a passport cover's
    caption lines follow its name. Combo entries keep their item labels in a single section."""
    if not orders:
        return [("missing", [detected or "no order ID"])]
    out: List[Tuple[str, List[str]]] = []
    pieces = label_pieces(orders, title, qty)
    has_combo = len(cat.items_in(title)) > 1 or len({i for o in orders for i in items_of(o)}) > 1
    for item, o, name, n in pieces:
        sec = txt_section(item, title) if item else "unknown"
        if not sec:
            continue  # belt / card holder: nothing to engrave
        if not name:
            out.append(("missing", [(o.get("order_id") or detected or "no order ID") + (f" ({item})" if has_combo and item else "")]))
            continue
        caption = [ln.strip() for ln in (o.get("caption") or "").splitlines() if ln.strip()]
        line = sides({**o, "product_name": name}) if sec in ("metal", "doctor", "advocate", "ca", "home") or front_back(name) else name
        lines = [line] + (caption if item == "passport cover" or (sec == "leather" and not has_combo) else [])
        if has_combo:
            heading = item.upper() if sec == "leather" else TXT_HEADINGS[sec]
            lines.insert(0, f"[{heading}]")
        for _ in range(n):
            out.append(("combo" if has_combo else sec, lines + ([""] if len(lines) > 1 else [])))
    return out


def build_txt(blocks: List[Tuple[str, List[str]]], pdf_name: str = "") -> str:
    """Plain text for the laser software: headings, then the names one per line (CRLF for Windows tools)."""
    by_sec: Dict[str, List[List[str]]] = {}
    for sec, lines in blocks:
        by_sec.setdefault(sec, []).append(lines)
    parts: List[str] = []
    for key, heading in TXT_SECTIONS:
        if key not in by_sec:
            continue
        count = len(by_sec[key])
        parts.append(f"{heading} ({count})")
        for lines in by_sec[key]:
            parts.extend(lines)
        if parts[-1] != "":
            parts.append("")
    return "\r\n".join(parts).rstrip() + "\r\n" if parts else ""

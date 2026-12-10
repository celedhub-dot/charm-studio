"""Every name to engrave, sorted by machine job: the .txt file for the laser and the list page in front of a label PDF.

Both use the same sections (TXT_SECTIONS), so their headings and counts always agree:
  LEATHER STRIP NAMES - every leather item (wallet, purse, clutch, passport cover, sunglasses cover, leather keychain,
                        luggage tag), also from combos, plus the diaries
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
                title = cat.product_text(hit)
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
    # Flipkart: "1 SKU | Product title"
    if not title:
        for ln in lines:
            m = re.match(r"^(\d{1,2})\s+(.+?\|\s*.+)$", ln)
            if m:
                qty = max(1, min(int(m.group(1)), 50))
                sku, printed = m.group(2).split("|", 1)
                hit = cat.sku_match(sku, products, "flipkart")
                title = cat.product_text(hit) if hit else printed.strip()
                break
    return hit, title[:300], qty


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
    for ln in lines:
        m = re.match(r"^(\d{1,2})\s+(.+?\|\s*.+)$", ln)
        if m:
            sku, printed = m.group(2).split("|", 1)
            return sku.strip()[:120], "flipkart", printed.strip()[:300]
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


_PACK_RX = re.compile(r"\b(?:pack|set|combo)\s*of\s*\d|\b\d+\s*(?:pcs|pieces|in\s*1)\b", re.I)


def label_pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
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
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    for o, own in zip(orders, tagged):
        names = piece_names(o)
        try:
            n = max(1, min(int(str(o.get("quantity") or "").strip() or qty), 50))
        except ValueError:
            n = qty
        if combo and n == max(len(in_title), len(distinct)):
            n = qty
        base = n
        for item in own or in_title or [""]:
            per_set = next((c for i, c in counts.items() if same_item(i, item)), 1)
            n = base * per_set if base == qty else base  # an order quantity already counting the pieces stays as it is
            if title and not combo and len(names) == 1 and per_set == 1 and base > qty and not _PACK_RX.search(title):
                n = qty  # Rule: one name saved with "Qty 2" on a label for 1: the label is what ships (the box says to check)
            if len(names) == 1 and not front_back(names[0]):
                split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()]
                if len(split) > 1 and n == len(split):  # "Mehtab / Ayesha" on 2 passport covers: one name each
                    names = split
            if not names:
                out.append((item, o, "", n))
            elif combo:  # "Wallet: Asha | Keychain: Ravi": this item's own name
                given_for = item_names(names)
                mine = [x for kinds, x in given_for if any(same_item(i, item) for i in kinds)]
                # every name is labelled for other items ("Wallet: Asha" on a keychain): this item's name is missing
                whole = "" if given_for and len(given_for) == len(names) else (o.get("product_name") or "").strip()
                if len(mine) > 1 and n % len(mine) == 0:  # "Wallet: Asha | Wallet: Ravi" for a set with 2 wallets
                    out += [(item, o, x, n // len(mine)) for x in mine]
                else:
                    out.append((item, o, mine[0] if mine else whole, n))
            elif len(names) > 1 and (_PAIR_RX.search(title or "") or n >= len(names) or all(front_back(x) for x in names)):
                each = n // len(names) if n % len(names) == 0 and n > len(names) else 1
                out += [(item, o, _WHOSE_RX.sub("", x) or x, each) for x in names]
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


def entries_for_page(page_no: int, orders: List[Dict[str, Any]], title: str, qty: int, detected: str) -> List[Tuple[str, str]]:
    """(section, line) pairs for one label on the list page: the .txt file's names with the label's page number."""
    return [(sec, f"{' / '.join(x for x in lines if x)}   p.{page_no}") for sec, lines in txt_blocks_for_page(orders, title, qty, detected)]


def keep_gaps(text: str) -> str:
    """HTML shows many spaces as one; the gap between a keychain's front and back must stay visible."""
    return re.sub(" {2,}", lambda m: "&nbsp;" * len(m[0]), text)


def list_html(entries: List[Tuple[str, str]], pdf_name: str) -> str:
    by: Dict[str, List[str]] = {}
    for sec, line in with_leather(entries):
        by.setdefault(sec, []).append(line)
    pieces = sum(sec != "missing" for sec, _ in entries)
    parts = [f"<h1>Engraving list</h1><p class='sub'>{html.escape(pdf_name)} &middot; {pieces} pieces</p>"]
    for key, _ in TXT_SECTIONS:
        names = by.get(key)
        if names:
            head, _, note = section_heading(key, len(names)).partition(" - ")
            parts.append(f"<h2>{head}</h2>" + (f"<p class='hint'>{note}</p>" if note else ""))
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
    """(section, lines) blocks for one label: one block per piece, a combo's items each in their own product's section.
    A passport cover's caption lines follow its name."""
    if not orders:
        return [("missing", [detected or "no order ID"])]
    out: List[Tuple[str, List[str]]] = []
    has_combo = len(cat.items_in(title)) > 1 or len({i for o in orders for i in items_of(o)}) > 1
    for item, o, name, n in label_pieces(orders, title, qty):
        sec = txt_section(item, title) if item else "unknown"
        if not sec:
            continue  # belt / card holder: nothing to engrave
        if not name:
            out.append(("missing", [(o.get("order_id") or detected or "no order ID") + (f" ({item})" if has_combo and item else "")]))
            continue
        caption = [ln.strip() for ln in (o.get("caption") or "").splitlines() if ln.strip()]
        line = sides({**o, "product_name": name}) if sec in ("metal", "doctor", "advocate", "ca", "home") or front_back(name) else name
        lines = [line] + (caption if item == "passport cover" or (sec == "leather" and not has_combo) else [])
        out += [(sec, lines + ([""] if len(lines) > 1 else []))] * n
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


def build_txt(blocks: List[Tuple[str, List[str]]], pdf_name: str = "") -> str:
    """Plain text for the laser software: headings, then the names one per line (CRLF for Windows tools)."""
    by_sec: Dict[str, List[List[str]]] = {}
    for sec, lines in with_leather(out_of_combos(blocks)):
        by_sec.setdefault(sec, []).append(lines)
    parts: List[str] = []
    for key, _ in TXT_SECTIONS:
        if key not in by_sec:
            continue
        parts.append(section_heading(key, len(by_sec[key])))
        for lines in by_sec[key]:
            parts.extend(lines)
        if parts[-1] != "":
            parts.append("")
    return "\r\n".join(parts).rstrip() + "\r\n" if parts else ""

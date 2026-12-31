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
from itertools import groupby
from typing import Any, Dict, List, Optional, Tuple

import box_names
import catalogue as cat
from order_names import front_back, items_of, same_item
from label_fit import fit_rows, label_pieces


_SIDE_RE = re.compile(r"(?:other|back|second|another|2nd|dusri|doosri|peeche|piche|reverse)\s*side[^:\-]*[:\-]\s*(.+)", re.I)


def entries_for_page(page_no: int, orders: List[Dict[str, Any]], title: str, qty: int, detected: str,
                     products: Optional[Dict[str, List[str]]] = None) -> List[Tuple[str, str]]:
    """(section, line) pairs for one label on the list page: the .txt file's names with the label's page number. A box of
    pencils is one line: "Asha - 3 pencils / Ravi - 7 pencils"."""
    def each(sec: str, lines: List[str]) -> List[str]:
        return [_with_number(x, len(list(same))) for x, same in groupby(lines) if x] if is_box(sec) else [x for x in lines if x]
    return [(sec, f"{' / '.join(each(sec, lines))}   p.{page_no}")
            for sec, lines in txt_blocks_for_page(orders, title, qty, detected, products)]


def is_box(sec: str) -> bool:
    return bool(box_names.pieces_in(sec.split(":")[0].split("#")[0]))


def _with_number(line: str, n: int) -> str:
    name, extra = (line[:-len(" (extra)")], " (extra)") if line.endswith(" (extra)") else (line, "")
    return f"{name} - {n} {box_names.word(n)}{extra}"


def how_many(sec: str, entries: List[Any]) -> int:
    """The pieces of a section: one an entry; for boxes of pencils, every pencil."""
    if not is_box(sec):
        return len(entries)
    return sum(sum(int(n) for n in re.findall(r" - (\d+) pencils?(?= \(extra\)| /|   p\.)", x)) if isinstance(x, str) else
               sum(1 for ln in x if ln) for x in entries)


def keep_gaps(text: str) -> str:
    """HTML shows many spaces as one; the gap between a keychain's front and back must stay visible."""
    return re.sub(" {2,}", lambda m: "&nbsp;" * len(m[0]), text)


def list_html(entries: List[Tuple[str, str]], pdf_name: str) -> str:
    pieces = sum(how_many(sec, [x]) for sec, x in entries if sec != "missing" and not sec.endswith("#back"))
    parts = [f"<h1>Engraving list</h1><p class='sub'>{html.escape(pdf_name)} &middot; {pieces} pieces</p>"]
    for head, note, names, count in grouped(entries):
        parts.append(f"<h2>{html.escape(head)} ({count})</h2>" + (f"<p class='hint'>{note}</p>" if note else ""))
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
        if getattr(name, "box", None):  # Rule (owner, 31 Dec 2026): one line for every pencil, an empty line after each box
            due = [False] + [not (o.get("extra_paid") or box_names.paid(x)) for x in name.extra]
            out += [(sec, [x + " (extra)" * owed for (x, k), owed in zip(name.box, due) for _ in range(k)] + [""])] * n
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


def front_and_back(front: Any, back: Any) -> Any:
    """Rule (owner, 27 Dec 2026): a two-sided keychain's names stay together, the front name above the back name.
    Lines for the .txt; one line with its page number for the list page."""
    if isinstance(front, str):
        return f"Front Name : {re.sub(r'   p[.][0-9]+$', '', front)}     Back Name : {back}" if back else f"Front Name : {front}"
    names = [x for x in front if x]
    lines = [f"Front Name : {names[0] if names else ''}"] + ([f"Back Name : {back[0]}"] if back else []) + names[1:]
    return lines + [""]


def grouped(blocks: List[Tuple[str, Any]]) -> List[Tuple[str, str, List[Any], int]]:
    """(heading, note, entries, how many pieces) in the laser's order. Product-named sections sit where their item's section is. In a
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
    out: List[Tuple[str, str, List[Any], int]] = []
    for key in keys:
        head = TXT_HEADINGS.get(key) or key.split(":", 1)[-1]
        note = SECTION_NOTE.get(key, "")
        backs = by.get(key + "#back")
        if backs:
            both = [front_and_back(f, b) for f, b in zip(by.get(key + "#front", []), backs)] + \
                [front_and_back(x, None) for x in by.get(key, [])]
            out.append((head, note, both, len(both)))
        else:
            out.append((head, note, by.get(key, []), how_many(key, by.get(key, []))))
    return out


def build_txt(blocks: List[Tuple[str, List[str]]], pdf_name: str = "") -> str:
    """Plain text for the laser software: headings, then the names one per line (CRLF for Windows tools)."""
    parts: List[str] = []
    for head, note, entries, count in grouped(out_of_combos(blocks)):
        parts.append(f"{head} ({count})" + (f" - {note}" if note else ""))
        for lines in entries:
            parts.extend(lines)
        if parts[-1] != "":
            parts.append("")
    return "\r\n".join(parts).rstrip() + "\r\n" if parts else ""

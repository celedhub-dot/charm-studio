"""Order IDs and order dates: finding them in a text, cleaning them, and telling whether two IDs mean the same order."""
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, List, Optional


def is_flipkart(channel: Any) -> bool:
    return "flipkart" in str(channel or "").casefold()


def clean_order_id(value: Any, channel: Any = "") -> str:
    """The order ID as it's saved. Rule (8 Dec): on a Flipkart number it always starts with OD ("439..." -> "OD439..."),
    as Flipkart and its labels print it; elsewhere numbers only. Comparing ignores OD either way (norm_id)."""
    v = re.sub(r"^OD(?=\d{8})", "", _order_id_itself(value), flags=re.I)
    return "OD" + v if is_flipkart(channel) and re.fullmatch(r"\d{10,21}", v) else v


def _order_id_itself(value: Any) -> str:
    """Spaces, a leading '#' and a typed 'Order#' / 'Order ID:' label never belong to the ID."""
    v = re.sub(r"\s+", "", str(value or ""))
    if v.lower().startswith("wa-"):
        return v  # a placeholder for an order whose ID isn't known yet
    unlabelled = re.sub(r"^(?:sub)?order(?:id|no\.?|number)?[#:.\-]*", "", v, flags=re.I)
    grouped = re.fullmatch(r"(OD)?(\d{1,8}(?:[-.]\d{1,8})+)(_\d{1,2})?", unlabelled.lstrip("#:-"), re.I)
    if grouped:
        prefix, body, suffix = grouped.groups()
        digits = re.sub(r"[-.]", "", body)
        if (prefix and not suffix and 10 <= len(digits) <= 21) or (not prefix and 9 <= len(digits) <= 20):
            return (prefix or "").upper() + digits + (suffix or "")
    # Rule: keep only the marketplace ID itself ("1-#3560...", "-3476...", "Order#3476...", "OD 4392 ..." -> the ID)
    m = re.search(r"OD\d{10,21}|(?<!\d)\d{9,20}(?:_\d{1,2})?(?!\d)", v, re.I)
    if m:
        return m.group(0).upper()
    v = re.sub(r"^(?:sub)?order(?:id|no\.?|number)?[#:.\-]*(?=(?:OD)?\d)", "", v, flags=re.I)
    return v.lstrip("#:-")


# ---------------------------------------------------------------------------
# Marketplace order dates (from chats and shipping labels)
# ---------------------------------------------------------------------------
# The shop's time zone, for "today" and for turning saved times into dates (India by default).
SHOP_UTC_OFFSET = timedelta(minutes=int(os.environ.get("SHOP_UTC_OFFSET_MINUTES", "330")))
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def shop_today() -> date:
    return (datetime.now(timezone.utc) + SHOP_UTC_OFFSET).date()


def parse_order_date(value: Any) -> Optional[date]:
    """A plausible order date from 2026-11-19, 19/11/2026, 19.11.26, 19-Nov-2026, 19 Nov 2026 or Nov 19, 2026."""
    if isinstance(value, datetime):
        d = value.date()
    elif isinstance(value, date):
        d = value
    else:
        text = str(value or "").strip().lower().replace(",", " ")
        if not text:
            return None
        d = None
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
        if m:
            y, mo, da = int(m[1]), int(m[2]), int(m[3])
        elif (m := re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", text)):
            da, mo, y = int(m[1]), int(m[2]), int(m[3])  # Indian order: day first
        elif (m := re.fullmatch(r"(\d{1,2})[\s./-]*([a-z]{3})[a-z]*[\s./-]*(\d{2,4})", text)):
            da, mo, y = int(m[1]), MONTHS.get(m[2], 0), int(m[3])
        elif (m := re.fullmatch(r"([a-z]{3})[a-z]*\s+(\d{1,2})\s+(\d{2,4})", text)):
            mo, da, y = MONTHS.get(m[1], 0), int(m[2]), int(m[3])
        else:
            return None
        if y < 100:
            y += 2000
        try:
            d = date(y, mo, da)
        except ValueError:
            return None
    today = shop_today()
    if d.year < 2015 or d > today + timedelta(days=1):
        return None  # not a believable order date
    return d


LABEL_DATE_RE = re.compile(
    r"(?:order|invoice|ordered|purchase|placed)[\s_]*(?:date|dt|on)?\s*[:\-]?\s*"
    r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}[\s./-]*[A-Za-z]{3,9}[\s./-]*\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{2,4})",
    re.IGNORECASE,
)


def detect_label_date(text: str) -> Optional[date]:
    """The order date printed on a shipping label, preferring an 'Order Date' over an 'Invoice Date'."""
    found = []
    for m in LABEL_DATE_RE.finditer(text or ""):
        d = parse_order_date(m.group(1))
        if d:
            found.append((0 if m.group(0).lower().startswith("order") else 1, d))
    return sorted(found)[0][1] if found else None


ID_PATTERNS = [
    re.compile(r"\b\d{10,}[_-]\d{1,}\b"),  # Meesho
    re.compile(r"OD\d{15,}(?!\d)", re.IGNORECASE),  # Flipkart, also stuck to a word: "Order id_OD339...", "orderOD439..."
    re.compile(r"\b\d{13,}\b"),  # fallback long numeric
]


def norm_id(s: str) -> str:
    """An ID for comparing: no spaces, dashes or #, and Flipkart's OD in front doesn't count (IDs are saved without it)."""
    return re.sub(r"^OD(?=\d)", "", re.sub(r"[^A-Za-z0-9]", "", s or "").upper())


MIN_ID_DIGITS = 8  # search: the first 8 digits find an order; labels: the fewest digits a cut-off saved ID may have


def id_digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def id_prefix(q: str) -> str:
    """The first 8 digits of a typed order ID ('' when it has fewer), for search."""
    d = id_digits(q)
    return d[:MIN_ID_DIGITS] if len(d) >= MIN_ID_DIGITS else ""


def id_text_regex(prefix: str) -> str:
    """Postgres regex finding those digits in a message, even typed with spaces/dashes ('3572 5149 ...')."""
    return r"(^|[^0-9])" + r"[ ._-]{0,2}".join(prefix)


def shared_digits(a: str, b: str) -> int:
    a, b = id_digits(a), id_digits(b)
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n


def ids_match(a: str, b: str) -> bool:
    a, b = norm_id(a), norm_id(b)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 8:
        return False
    return any(short[i : i + 8] in long_ for i in range(len(short) - 7))


# "Order No. 904018861570", "Order Id: OD4390...", "Order Number - 1234567_1" (labels from any channel, and chats)
LABELLED_ID_RE = re.compile(r"\border\s*(?:no|id|number|num|#)\b\.?\s*[:#\-]?\s*([A-Z]{0,4}\d[0-9A-Z_\-]{5,})", re.IGNORECASE)


def detect_ids(text: str) -> List[str]:
    """Order IDs in label or chat text: labelled ones first, then Meesho/Flipkart patterns.
    Bare long numbers (often courier AWB or invoice numbers) are only used when nothing better is found."""
    found: List[str] = []

    def add(m: str) -> None:
        m = m.strip("-_")
        if sum(ch.isdigit() for ch in m) < 8:  # real order IDs have 12+ digits; SKU codes like 0911-10 don't count
            return
        # skip hits that are just part of an already-detected id (e.g. Meesho's "Purchase Order No." without _1)
        if m in found or any(m in f for f in found):
            return
        for k, f in enumerate(found):
            if f in m:  # the longer, more exact form (e.g. with "_1") replaces the shorter one in its place
                found[k] = m
                return
        found.append(m)

    for pattern in ID_PATTERNS[:2]:  # Meesho sub-order IDs, Flipkart OD numbers: the most reliable
        for m in pattern.findall(text or ""):
            add(m)
    if not found:  # other channels: the number printed after "Order No." / "Order Id"
        for m in LABELLED_ID_RE.findall(text or ""):
            if sum(ch.isdigit() for ch in m) >= 10:  # SKU codes under an "Order No." heading are shorter
                add(m)
    if not found:
        for m in ID_PATTERNS[2].findall(text or ""):  # fallback: any long number
            add(m)
    if len(found) > 1:
        # SKU codes can look like short Meesho IDs (e.g. 1671380291_8); real IDs on the page are much longer
        digits = lambda v: sum(ch.isdigit() for ch in v)  # noqa: E731
        longest = max(digits(f) for f in found)
        found = sorted((f for f in found if digits(f) >= longest - 5), key=digits, reverse=True)
    return found


FLIPKART_ID_DIGITS = 18  # every Flipkart Order ID is OD + 18 digits (as printed on its labels)


def bad_od_id(value: Any) -> bool:
    """'OD' + a digit count Flipkart never uses: a misread or mistyped ID. Saving it would never match the label."""
    m = re.fullmatch(r"OD(\d+)", re.sub(r"[\s#:\-]", "", str(value or "")), re.I)
    if not m:  # Meesho: 18 digits (and "_1"); more than 20 is a typing slip no label will ever match
        return len(id_core(str(value or ""))) > 20
    return len(m.group(1)) != FLIPKART_ID_DIGITS


def id_core(value: str) -> str:
    """The digits of an Order ID without Flipkart's OD and Meesho's "_1"."""
    return id_digits(re.sub(r"[_-]\d{1,2}$", "", re.sub(r"\s+", "", value or "")))

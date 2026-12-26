"""Labels for the CELED Business OS (owner, 26 Dec 2026): every label uploaded in Label Studio is also saved there, once.
What a label says (tracking number, marketplace), and the messages to send. No database access here."""
import base64
import re
from typing import Any, Dict, Iterable, Iterator, List

import pymupdf as fitz

AMAZON_ID = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
_MEESHO_ID = re.compile(r"\d{12,}_\d{1,3}$")
_FK_CODE = re.compile(r"\bFMP[A-Z]\d{10}\b")
_AWB = re.compile(r"\b(?:AWB|tracking|waybill)\b\s*(?:no|number|id|#)?\s*[.:#]*\s*([A-Z0-9]{9,25})\b", re.I)
_CODE_LINE = re.compile(r"[A-Z]{0,5}\d{8,22}[A-Z]{0,3}")
PIECE = 2_500_000  # letters of PDF in one message: the Business OS takes 6 MB
ROWS = 100
PAGE_MAX = 1_500_000  # a heavier page is sent as a picture


def order_of(ids: List[str], text: str, code: str) -> str:
    """The order number of a label. An Amazon number is found by its form; a tracking number is never an order number."""
    m = AMAZON_ID.search(text or "")
    if m:
        return m.group(0)
    return next((i for i in ids if i.upper() != code), "")


def market_of(market: str, order_id: str, text: str = "") -> str:
    if AMAZON_ID.fullmatch(order_id or ""):
        return "amazon"
    if market in ("flipkart", "meesho"):
        return market
    if (order_id or "").upper().startswith("OD"):
        return "flipkart"
    return "meesho" if _MEESHO_ID.search((order_id or "").replace("-", "_")) or "\nProduct Details\n" in f"\n{text}\n" else ""


def tracking_of(text: str) -> str:
    """The courier's tracking number, as its barcode reads. '' when the label doesn't say it clearly."""
    m = _FK_CODE.search(text or "")
    if m:
        return m.group(0)
    m = _AWB.search(text or "")
    if m and sum(c.isdigit() for c in m.group(1)) >= 8:
        return m.group(1).upper()
    lines = [" ".join(ln.split()) for ln in (text or "").splitlines()]
    at = next((i for i, ln in enumerate(lines) if ln.startswith("Product Details")), None)
    if at:  # Meesho: the number under the barcode is the last thing before "Product Details"
        for ln in reversed(lines[max(0, at - 6): at]):
            if _CODE_LINE.fullmatch(ln.upper()):
                return ln.upper()
    return ""


def custom_text(orders: Iterable[Dict[str, Any]]) -> str:
    """The name and charm of a label's orders in one line."""
    out = []
    for o in orders or []:
        one = lambda k: " ".join(str(o.get(k) or "").split())  # noqa: E731
        said = ", ".join(x for x in (one("product_name"), one("charm") and f"Charm: {one('charm')}",
                                     one("colour") and f"Colour: {one('colour')}") if x)
        if said and said not in out:
            out.append(said)
    return " | ".join(out)[:600]


def page_pdf(doc: fitz.Document, i: int) -> bytes:
    """One page of the uploaded PDF as its own small PDF."""
    one = fitz.open()
    try:
        one.insert_pdf(doc, from_page=i, to_page=i)
        data = one.tobytes(garbage=3, deflate=True)
        if len(data) <= PAGE_MAX:
            return data
        r = doc[i].rect
        flat = fitz.open()
        flat.new_page(width=r.width, height=r.height).insert_image(
            fitz.Rect(0, 0, r.width, r.height), stream=doc[i].get_pixmap(dpi=150, alpha=False).tobytes("jpeg", jpg_quality=70))
        data = flat.tobytes(deflate=True)
        flat.close()
        return data
    finally:
        one.close()


def with_pdf(row: Dict[str, Any], doc: fitz.Document) -> Dict[str, Any]:
    return {**row, "pdf": base64.b64encode(page_pdf(doc, row["page"] - 1)).decode("ascii")}


def full(rows: List[Dict[str, Any]]) -> bool:
    """Whether these rows are enough for one message."""
    return len(rows) >= ROWS or sum(len(r.get("pdf") or "") for r in rows) >= PIECE


def chunks(rows: List[Any], n: int = 400) -> Iterator[List[Any]]:
    for i in range(0, len(rows), n):
        yield rows[i: i + n]

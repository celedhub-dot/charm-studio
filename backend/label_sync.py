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
_BARCODE = re.compile(r"[A-Z]{0,5}\d{8,22}[A-Z]{0,3}")
# Amazon.in: the shipping label is a picture without text, and the pages after it are its invoice (seen 26 Dec 2026)
_AMAZON_ITEM = re.compile(r"\|\s*(B0[A-Z0-9]{8}|\d{9}[\dX])\s*\(\s*(.+?)\s*\)", re.S)
_AMAZON_QTY = re.compile(r"₹\s*[\d,.]+\s+(\d{1,3})\s+₹")
_AMAZON_DATE = re.compile(r"Order Date\s*:\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})")
_AMAZON_PAID = re.compile(r"Mode of Payment\s*:\s*([^\n]+)", re.I)
AMAZON_SHOPS = {"09EUGPR1116A1ZY": "celed"}  # the seller's GST number, because the invoice names the owner, not the shop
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


def numbers_in(text: str) -> List[str]:
    """Every tracking number printed on a label: a Flipkart parcel that another courier takes has two."""
    return [*(m.group(0) for m in _FK_CODE.finditer(text or "")), *(m.group(1).upper() for m in _AWB.finditer(text or "") if sum(c.isdigit() for c in m.group(1)) >= 8)]


def long_sku(text: str) -> str:
    """A Flipkart SKU so long that it goes on in the second line of the label's "SKU ID | Description" table."""
    m = re.search(r"SKU ID \| Description\s*\n\s*QTY\s*\n\s*1 ([^|\n]+)\n([^|\n]*)\|", text or "")
    return " ".join(f"{m.group(1)} {m.group(2)}".split())[:120] if m else ""


def barcode_of(page: fitz.Page) -> str:
    """The tracking number in the barcode at the top of a label that is only a picture. '' when there is none."""
    r = page.rect
    try:
        for low in (0.25, 0.5):  # the square codes further down hold something else
            pix = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY, alpha=False, clip=fitz.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * low))
            got = fitz.mupdf.fz_decode_barcode_from_pixmap(pix.this, 0)
            said = str(got[0] if isinstance(got, (tuple, list)) else got or "").strip().upper()
            if _BARCODE.fullmatch(said):
                return said
    except Exception:  # noqa: BLE001 (no barcode found, or a PyMuPDF without barcodes)
        pass
    return ""


def amazon_invoice(text: str) -> Dict[str, Any]:
    """What an Amazon invoice page says about its order. {} when the page isn't one."""
    text = text or ""
    order = re.search(r"Order Number\s*:\s*(\d{3}-\d{7}-\d{7})", text)
    if not order or "Invoice Number" not in text:
        return {}
    items, end = [], text.find("Description")
    for m in _AMAZON_ITEM.finditer(text):
        title = re.sub(r"^.*?(?:Total\s+Amount\s+|HSN:\s*\d+)", "", " ".join(text[max(end, 0): m.start()].split()))
        title = re.sub(r"^(?:[^A-Za-z]*₹[\d,.]+|\d{1,2}(?:\.\d+)?%|[CSI]GST|UTGST|\s)+", "", title)
        qty = _AMAZON_QTY.search(text, m.end())
        items.append((" ".join(m.group(2).split()), re.sub(r"^\d{1,2}\s+", "", title).strip(), int(qty.group(1)) if qty else 1, m.group(1)))
        end = m.end()
    ship = re.search(r"Shipping Address\s*:\s*\n(.*?)\n\s*(?:IN\s*\n|State/UT Code)", text, re.S)
    lines = [" ".join(x.split()) for x in (ship.group(1) if ship else "").splitlines() if x.strip()]
    place = re.fullmatch(r"(.+?),\s*(.+?),\s*(\d{6})", lines[-1]) if lines else None
    who = lines[:-1] if place else lines
    buyer = who[1] if len(who) > 2 else who[0] if who else ""  # the second line is the name on the label
    day, paid = _AMAZON_DATE.search(text), _AMAZON_PAID.search(text)
    pay = "" if not paid else "cod" if re.search(r"cash|cod|pay on delivery", paid.group(1), re.I) else "prepaid"
    return {"order_id": order.group(1), "channel": "amazon", "sku": items[0][0][:120] if items else "",
            "asin": items[0][3] if items else "",  # Amazon's own product number: the Business OS finds the photo with it
            "title": " + ".join(dict.fromkeys(x[1] for x in items if x[1]))[:300], "qty": sum(x[2] for x in items) or 1,
            "shop": next((shop for gst, shop in AMAZON_SHOPS.items() if f"GST Registration No: {gst}" in text), ""), "pay": pay,
            "buyer": buyer, "address": ", ".join(who[2:] if len(who) > 2 else who[1:]), "city": place.group(1) if place else "",
            "state": place.group(2) if place else "", "pincode": place.group(3) if place else "",
            "order_day": f"{day.group(3)}-{int(day.group(2)):02d}-{int(day.group(1)):02d}" if day else None}


def join_amazon(rows: List[Dict[str, Any]], texts: List[str]) -> List[Dict[str, Any]]:
    """Amazon's picture labels get what the invoice after them says, and an invoice alone is not a label."""
    out: List[Dict[str, Any]] = []
    label = None  # the picture page that still waits for its invoice
    for row, text in zip(rows, texts):
        said = amazon_invoice(text)
        if said:
            if label:
                label.update(said, mark="", custom=row.get("custom") or "")
                label = None
            continue
        if "Amazon Seller Services" in text:  # a further page of the same invoice
            continue
        out.append(row)
        label = row if not text.strip() else None
    return out


def custom_text(orders: Iterable[Dict[str, Any]]) -> str:
    """The name and charm of a label's orders in one line."""
    out = []
    for o in orders or []:
        one = lambda k: " ".join(str(o.get(k) or "").split())  # noqa: E731
        said = ", ".join(x for x in (one("product_name"), one("charm") and f"Charm: {one('charm')}",
                                     one("colour") and f"Colour: {one('colour')}") if x)
        if said and said not in out:
            out.append(said)
    return " | ".join(out)[:4000]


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

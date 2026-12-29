"""All that is on a label (owner, 29 Dec 2026: "nothing should be left from labels"): what each of its barcodes and square
codes reads, and its printed text. The details (courier, invoice, tax...) are read from that saved text whenever they are
shown, so a detail that is added here later is there for the labels of before too. No database access here."""
import re
from typing import Any, Dict, Iterable, List, Tuple
from urllib.parse import parse_qs

import pymupdf as fitz

import label_sync

PIECE = re.compile(r"[A-Z0-9_-]{8,}")
PICTURE_MAX = 400_000  # bytes: the picture of a label without text (Amazon) is kept as it is up to this size
_MEESHO_PAY = r"(?:(?:Prepaid|COD)\s*:[^\n]*|[^\n]*Check the payable amount[^\n]*|Do not collect cash|Exchange|Prepaid|COD)\s*"
_MONEY = r"(?:Rs\.?|₹)\s*(-?[\d,.]+)"

# the names of the details, in the order they are shown and stand in the CSV
DETAILS = ("Courier", "Sort codes", "Hand over by", "Delivery promised by", "Sold by", "Return address", "GSTIN", "PAN", "Size", "Colour on label",
           "Purchase order number", "Invoice number", "Invoice date", "Order date and time", "HSN", "Gross amount", "Discount", "Taxable value", "Tax",
           "Total price", "Place of supply", "Billing address", "Payment method", "Payment ID", "Printed at")


def pieces(said: str) -> List[str]:
    """What a code can be found by: all of it, and each long number in it ("2|\\MD-0123456789012345|O|..."), but not what
    every label says (the seller's GST number, a date). In capitals, because a scanner that types may change letters and signs."""
    text = " ".join((said or "").upper().split())
    numbers = [x for x in PIECE.findall(text) if sum(c.isdigit() for c in x) >= 8 and not re.match(r"20\d\d-\d\d-\d\d", x)]
    whole = [text, text.replace(" ", "")] if len(text) <= 100 else []
    # the digits of a long number alone: a scanner with another keyboard language types "MD_" or "MD/" for "MD-"
    return list(dict.fromkeys(x for x in (*whole, *numbers, *re.findall(r"\d{12,}", text)) if x))[:20]


def _decode(pix: Any) -> str:
    try:
        got = fitz.mupdf.fz_decode_barcode_from_pixmap(pix.this, 0)
        said = " ".join(str(got[0]).split()) if got[1] else ""
        return said if len(said) >= 8 else ""
    except Exception:  # noqa: BLE001 (nothing found, or a PyMuPDF without barcodes)
        return ""


def _look(page: fitz.Page, spots: Iterable[Tuple[float, float, float, float]], dpi: int) -> List[str]:
    r = page.rect
    return [_decode(page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, clip=fitz.Rect(
        r.x0 + r.width * a, r.y0 + r.height * b, r.x0 + r.width * c, r.y0 + r.height * d))) for a, b, c, d in spots]


def _square_picture(doc: fitz.Document, xref: int) -> str:
    """A square code that lies in the PDF as its own picture (Flipkart), with the white edge that reading needs. Much faster
    than drawing the page."""
    pix = fitz.Pixmap(doc, xref)
    if pix.alpha or pix.colorspace is None or pix.colorspace.n != 1:
        pix = fitz.Pixmap(fitz.csGRAY, fitz.Pixmap(pix, 0) if pix.alpha else pix)
    edge, w = 16, pix.width
    side, blank = b"\xff" * edge, b"\xff" * (w + 2 * edge) * edge
    lines = b"".join(side + pix.samples[y * pix.stride: y * pix.stride + w] + side for y in range(pix.height))
    return _decode(fitz.Pixmap(fitz.csGRAY, w + 2 * edge, pix.height + 2 * edge, blank + lines + blank, False))


def codes_of(page: fitz.Page, text: str, seen: Dict[int, str]) -> List[str]:
    """What every barcode and square code of a label reads. seen: the pictures of this PDF already read (a logo is on every page)."""
    found: List[str] = [label_sync.tracking_of(text), *label_sync.numbers_in(text)]
    try:
        squares = [i[0] for i in page.get_images() if i[2] >= 40 and abs(i[2] - i[3]) <= 2]
        for xref in squares:
            if xref not in seen:
                seen[xref] = _square_picture(page.parent, xref)
            found.append(seen[xref])
        if not text.strip():  # a picture (Amazon): one long barcode on top, square ones in a row below it
            found += _look(page, [(0, 0, 1, .25), (0, 0, 1, .5), *((.12 + n * .2, .42, .34 + n * .2, .6) for n in range(4))], 200)
        elif not any(seen.get(x) for x in squares):
            found += _look(page, [(.42, 0, 1, .24)], 100)
    except Exception:  # noqa: BLE001 (a code that can't be read never stops Label Studio)
        pass
    return list(dict.fromkeys(x for x in found if x))


def picture_of(page: fitz.Page) -> bytes:
    """A label that is only a picture says more than its invoice (weight, delivery station), so the picture is kept."""
    try:
        data = page.get_pixmap(dpi=110, colorspace=fitz.csGRAY, alpha=False).tobytes("png")
        return data if len(data) <= PICTURE_MAX else b""
    except Exception:  # noqa: BLE001
        return b""


def full_rows(rows: List[Dict[str, Any]], texts: List[str], codes: List[List[str]], pictures: Dict[int, bytes]) -> List[Dict[str, Any]]:
    """For each label: its codes, all its text and, if it has no text, its picture. The text of an Amazon label is on the invoice
    pages after it."""
    out, pages = [], [r["page"] for r in rows]
    for n, r in enumerate(rows):
        i = r["page"] - 1
        body, own = texts[i], codes[i]
        if not body.strip():
            for text in texts[i + 1: pages[n + 1] - 1 if n + 1 < len(pages) else len(texts)]:
                order = label_sync.amazon_invoice(text).get("order_id")
                if order and order != r["order_id"]:
                    break
                if order or "Amazon Seller Services" in text:
                    body += "\n" + text
        out.append({"codes": list(dict.fromkeys(p for c in (r.get("code") or "", *own) for p in pieces(c))), "said": own,
                    "body": re.sub(r"[ \t]+\n", "\n", re.sub(r"\n\s*\n+", "\n", body.replace("\x00", ""))).strip(), "picture": pictures.get(i) or None})
    return out


def _line(text: str, pattern: str, flags: int = re.I) -> str:
    m = re.search(pattern, text, flags)
    return " ".join(m.group(1).split()).strip(" ,") if m else ""


def details(text: str, said: Iterable[str] = ()) -> Dict[str, str]:
    """The details that have no column of their own. Only what the label says, in print or in its payment QR code (said)."""
    text = text or ""
    if "Amazon Seller Services" in text or "Order Number:" in text and "Invoice Number" in text:
        out = _amazon(text)
    elif "\nProduct Details" in text:
        out = _meesho(text)
    elif "Ordered through" in text or "SKU ID | Description" in text:
        out = _flipkart(text)
    else:
        out = {}
    out["GSTIN"] = _line(text, r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d])\b", 0)
    out["PAN"] = _line(text, r"PAN(?: No)?\s*:\s*([A-Z]{5}\d{4}[A-Z])\b")
    for name, value in _payment_qr(next((c for c in said or () if c.lower().startswith("upi://")), "")).items():
        out[name] = out.get(name) or value
    return {k: out[k] for k in DETAILS if out.get(k)}


def _payment_qr(said: str) -> Dict[str, str]:
    """Flipkart's payment QR code names the invoice, also on a label that is printed without its invoice."""
    q = {k.lower(): " ".join(v[0].split()) for k, v in parse_qs(said.partition("?")[2]).items()}
    when = re.match(r"(\d{4})-(\d\d)-(\d\d)", q.get("invoicedate", ""))
    tax = [f"{n} Rs {v}" for n, v in re.findall(r"([CSI]GST|UTGST|CESS)\W+([\d.]+)", q.get("gstbrkup", "").upper()) if float(v.strip(".") or 0)]
    return {"Invoice number": q.get("invoiceno", ""), "Invoice date": "-".join(reversed(when.groups())) if when else "", "Tax": _join(tax),
            "Total price": q.get("invoicevalue", ""), "Payment method": q.get("transactionmethod", "").replace("_", " ").capitalize()}


def _join(values: Iterable[str]) -> str:
    return " / ".join(dict.fromkeys(v for v in values if v))


def _flipkart(text: str) -> Dict[str, str]:
    top = _line(text, r"\n([^\n]+)\s*\n\s*OD\d{12,}")
    total = _line(text, r"TOTAL PRICE:\s*(-?[\d,.]+)")
    money = re.search(r"\n\d{1,3}\n(-?[\d,]+\.\d\d)\n(-?[\d,]+\.\d\d)\n((?:-?[\d,]+\.\d\d\n){2,5})", text) if total else None
    rest = money.group(3).split() if money else []
    return {
        "Courier": top, "Sort codes": _join([_line(text, r"\n(\([A-Z]\) [A-Z0-9]+/[A-Z0-9]+)"), _line(text, r"^(?:Use Transparent Packaging\s*\n)?\s*([A-Z]{1,3}\d{0,2})\s*\n"),
                                              _line(text, r"\n(STD|EXP|NDD|SDD)\s*\n", 0)]),
        "Hand over by": _line(text, r"\bHBD:\s*([\d -]+\d)"), "Delivery promised by": _line(text, r"\bCPD:\s*([\d -]+\d)"),
        "Sold by": _line(text, r"Sold By\s*:?\s*([^\n]+(?:\n(?!GST|SKU ID)[^\n]+){0,4})"),
        "Invoice number": _line(text, r"Invoice No:\s*([A-Z0-9/-]+)"), "Invoice date": _line(text, r"Invoice Date:\s*([\d-]+,[^\n]*(?:\n\s*[AP]M)?)"),
        "Order date and time": _line(text, r"Order Date:\s*([\d-]+,[^\n]*(?:\n\s*[AP]M)?)"),
        "HSN": _join(re.findall(r"HSN:\s*(\d{4,8})", text)), "Gross amount": money.group(1) if money else "", "Discount": money.group(2).lstrip("-") if money else "",
        "Taxable value": rest[0] if rest else "", "Tax": _join(f"{n} {p}%" for n, p in re.findall(r"\b([CSI]GST|UTGST):\s*([\d.]+)%", text)), "Total price": total,
        "Billing address": _line(text, r"\nBilling Address\s*\n(.*?)\n\s*Shipping ADDRESS", re.S), "Printed at": _line(text, r"Printed at ([^\n]+)"),
    }


def _meesho(text: str) -> Dict[str, str]:
    head = re.search(rf"\n{_MEESHO_PAY}\n([^\n]+)\n(.*?)\nProduct Details", text, re.S | re.I)
    first, below = (head.group(1).strip(), head.group(2)) if head else ("", "")
    pickup = re.fullmatch(r"(.+?)\s+Pickup\s+(\d{1,2}/\d{1,2})", first)
    number = label_sync.tracking_of(text)
    sizes = re.search(r"\nOrder No\.\s*\n(.*?)\nTAX INVOICE", text, re.S)
    item = [x.strip() for x in sizes.group(1).splitlines() if x.strip()] if sizes else []
    at = next((i for i in range(len(item) - 2, 0, -1) if re.fullmatch(r"\d{1,3}", item[i])), 0)  # SKU, size, quantity, colour, order number
    row = re.search(rf"\n(\d{{4,8}})\s*\n(\d+|NA)\s*\n{_MONEY}\s*\n{_MONEY}\s*\n{_MONEY}\s*\n", text)
    end = re.search(rf"\nTotal\s*\n{_MONEY}\s*\n{_MONEY}", text)
    ids = re.search(r"Purchase Order No\.\s*\n(\S+)\s*\nInvoice No\.\s*\n(\S+)\s*\nOrder Date\s*\n(\S+)\s*\nInvoice Date\s*\n(\S+)", text)
    return {
        "Courier": pickup.group(1) if pickup else first,
        "Sort codes": _join(" ".join(x.split()) for x in below.splitlines() if x.strip() and x.strip().upper() != number and x.strip() not in ("Pickup", "Destination Code", "Return Code")),
        "Hand over by": pickup.group(2) if pickup else "", "Return address": _line(text, rf"If undelivered, return to:\s*\n(.*?)\n{_MEESHO_PAY}\n", re.S | re.I).replace(" , ", ", "),
        "Sold by": _line(text, r"\nSold by\s*:\s*(.*?)\n\s*GSTIN", re.S), "Size": " ".join(item[1:at]) if at > 1 else "",
        "Colour on label": " ".join(item[at + 1:-1]) if at else "", "Purchase order number": ids.group(1) if ids else "",
        "Invoice number": ids.group(2) if ids else "", "Order date and time": ids.group(3) if ids else "", "Invoice date": ids.group(4) if ids else "",
        "HSN": row.group(1) if row else "", "Gross amount": row.group(3) if row else "", "Discount": row.group(4) if row else "", "Taxable value": row.group(5) if row else "",
        "Tax": _join([*(f"{n} {p}%" for n, p in re.findall(r"\b([CSI]GST|UTGST) @([\d.]+)%", text)), f"Rs {end.group(1)}" if end else ""]),
        "Total price": end.group(2) if end else "", "Place of supply": _line(text, r"Place\s+of\s+Supply:\s*([^\n]+)"),
        "Billing address": _line(text, r"BILL TO / SHIP TO\s*\n(.*?),\s+Place\s+of\s+Supply", re.S),
    }


def _amazon(text: str) -> Dict[str, str]:
    said = lambda name: _line(text, rf"{name}\s*:\s*\n?\s*([^\n]+)")  # noqa: E731
    tax = re.findall(r"(\d{1,2}(?:\.\d+)?%)\s+([CSI]GST|UTGST)\s+₹([\d,.]+)", text)
    return {
        "Courier": "Amazon", "Sold by": _line(text, r"Sold By\s*:\s*\n(.*?)\n\s*IN\s*\n", re.S).replace(" * ", ", "), "Invoice number": said("Invoice Number"),
        "Invoice date": said("Invoice Date"), "Order date and time": _line(text, r"Date & Time:\s*([\d/]+, [\d:]+)") or said("Order Date"),
        "HSN": _join(re.findall(r"HSN:\s*(\d{4,8})", text)), "Tax": _join(f"{n} {p} Rs {v}" for p, n, v in tax), "Total price": said("Invoice Value"),
        "Taxable value": _line(text, r"HSN:\s*\d+\s*\n₹([\d,.]+)"), "Place of supply": said("Place of supply"),
        "Billing address": _line(text, r"Billing Address\s*:\s*\n(.*?)\n\s*IN\s*\n", re.S), "Payment method": said("Mode of Payment"),
        "Payment ID": _line(text, r"Payment Transaction ID:\s*(\S+)"),
    }

"""What is printed on a marketplace label: its SKU, its product and its quantity."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

import catalogue as cat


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

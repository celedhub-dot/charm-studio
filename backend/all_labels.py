"""Every label uploaded in Label Studio, one row per order (owner, 29 Dec 2026). The Dashboard, the Customer database and the
returns check read it here. A label whose finished PDF was downloaded is in label_customers. One that was only uploaded (a
product without name and charm is packed as it is) is in label_record alone, and is an order just the same."""
import asyncio
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Tuple

import catalogue as cat
import customers
from core import db
from products import CATALOGUE, sku_key

# code: the barcode number that stands in for an order ID nobody could read. Such a label is left out when the same parcel is there
# with its order ID; a page with neither isn't known to be a label. batch: one upload (its rows are saved at the same moment).
_ALL = """
SELECT c.order_key, c.order_id, COALESCE(NULLIF(c.marketplace, ''), r.channel, '') AS marketplace, c.buyer_name, c.address, c.city, c.state,
       c.pincode, COALESCE(NULLIF(c.sku, ''), r.sku, '') AS sku, COALESCE(NULLIF(c.product, ''), r.title, '') AS product, c.qty, c.needs_custom,
       c.batch, LEAST(c.first_seen, r.first_seen) AS first_seen, c.last_seen, c.payment, c.shop, c.has_details, '' AS custom, true AS made, '' AS code
FROM label_customers c LEFT JOIN (
  SELECT order_key, min(first_seen) AS first_seen, (array_agg(channel ORDER BY last_seen DESC) FILTER (WHERE channel <> ''))[1] AS channel,
         (array_agg(sku ORDER BY last_seen DESC) FILTER (WHERE sku <> ''))[1] AS sku,
         (array_agg(title ORDER BY last_seen DESC) FILTER (WHERE title <> ''))[1] AS title
  FROM label_record GROUP BY 1) r ON r.order_key = c.order_key
UNION ALL
SELECT * FROM (
  SELECT DISTINCT ON (r.order_key) r.order_key, COALESCE(NULLIF(r.order_id, ''), r.code), r.channel, r.buyer, r.address, r.city, r.state, r.pincode,
         r.sku, r.title, r.qty, NULL::boolean, r.file || '|' || r.first_seen, r.first_seen, r.last_seen, r.pay, r.shop, false, r.custom, false,
         CASE WHEN r.order_id = '' THEN r.code ELSE '' END
  FROM label_record r WHERE NOT EXISTS (SELECT 1 FROM label_customers c WHERE c.order_key = r.order_key)
    AND (r.order_id <> '' OR (r.code <> '' AND NOT EXISTS (SELECT 1 FROM label_record x WHERE x.code = r.code AND x.order_id <> '')
                              AND NOT EXISTS (SELECT 1 FROM label_customers c WHERE c.order_key = r.code)))
  ORDER BY r.order_key, r.first_seen) u"""


def _gives_details(custom: str) -> bool:
    """The label's own line ("Asha, Charm: 11, Colour: Black") holds a name or a charm, not only a colour."""
    return any(part.strip() and not part.startswith("Colour:") for part in (custom or "").split(" | "))


def _listing_text(listings: Iterable[Dict[str, Any]]) -> str:
    """What the listings of one SKU hold: those filled in count before the others, active ones before those taken off sale.
    '' when there is none, or when they say different things."""
    rank = {id(p): (not p.get("products_fixed"), not p.get("active", True)) for p in listings}
    texts = [cat.product_text(p) for p in listings if rank[id(p)] == min(rank.values())]
    return texts[0] if len({tuple(cat.items_in(t)) for t in texts}) == 1 else ""


def with_products(rows: List[Dict[str, Any]], listings: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What each label's product needs, as Products says it now: a product marked there as one without name and charm is right
    for its earlier labels too. An SKU that isn't in Products keeps what was known when its label was made."""
    by_sku: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for p in listings:
        by_sku.setdefault((p.get("marketplace") or "", sku_key(p.get("sku") or "")), []).append(p)
    needs = lru_cache(None)(lambda title: customers.label_needs(title, cat.items_in, cat.needs_for))  # the same few titles on all labels
    known: Dict[Tuple[str, str], Optional[bool]] = {}
    for r in rows:
        key = (r["marketplace"], sku_key(r["sku"]))
        if key not in known:
            text = _listing_text(by_sku.get(key, ())) if key[1] else ""
            known[key] = needs(text) if text else None
        if known[key] is not None:
            r["needs_custom"] = known[key]
        elif r["needs_custom"] is None:
            r["needs_custom"] = needs(r["product"])
        r["has_details"] = r["has_details"] or _gives_details(r.pop("custom", ""))
    return rows


async def uploaded_labels() -> List[Dict[str, Any]]:
    rows, off_sale = await asyncio.gather(db().fetch(_ALL), db().fetch(
        "SELECT marketplace, sku, title, items_fixed, products_fixed, active FROM catalogue_products WHERE NOT active"))
    return await asyncio.to_thread(with_products, [dict(r) for r in rows], [*CATALOGUE, *(dict(r) for r in off_sale)])

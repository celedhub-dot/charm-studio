"""Every label uploaded in Label Studio, one row per order (owner, 29 Dec 2026). The Dashboard, the Customer database and the
returns check read it here. A label whose finished PDF was downloaded is in label_customers. One that was only uploaded (a
product without name and charm is packed as it is) is in label_record alone, and is an order just the same."""
import asyncio
from typing import Any, Dict, Iterable, List, Tuple

import catalogue as cat
import customers
from core import db
from products import CATALOGUE

_ALL = """
SELECT c.order_key, c.order_id, c.marketplace, c.buyer_name, c.address, c.city, c.state, c.pincode, c.sku, c.product, c.qty, c.needs_custom,
       c.batch, LEAST(c.first_seen, r.first_seen) AS first_seen, c.last_seen, c.payment, c.shop, c.has_details, '' AS custom, true AS made
FROM label_customers c LEFT JOIN (SELECT order_key, min(first_seen) AS first_seen FROM label_record GROUP BY 1) r ON r.order_key = c.order_key
UNION ALL
SELECT * FROM (
  SELECT DISTINCT ON (r.order_key) r.order_key, COALESCE(NULLIF(r.order_id, ''), r.code), r.channel, r.buyer, r.address, r.city, r.state, r.pincode,
         r.sku, r.title, r.qty, NULL::boolean, r.file, r.first_seen, r.last_seen, r.pay, r.shop, false, r.custom, false
  FROM label_record r WHERE (r.order_id <> '' OR r.code <> '') AND NOT EXISTS (SELECT 1 FROM label_customers c WHERE c.order_key = r.order_key)
  ORDER BY r.order_key, r.first_seen) u"""  # a page with neither an order ID nor a barcode number isn't known to be a label


def _gives_details(custom: str) -> bool:
    """The label's own line ("Asha, Charm: 11, Colour: Black") holds a name or a charm, not only a colour."""
    return any(part.strip() and not part.startswith("Colour:") for part in (custom or "").split(" | "))


def with_products(rows: List[Dict[str, Any]], listings: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What each label's product needs, as Products says it now: a product marked there as one without name and charm is right
    for its earlier labels too. An SKU that isn't in Products keeps what was known when its label was made."""
    by_sku: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for p in listings:
        by_sku.setdefault((p.get("marketplace") or "", cat._norm(p.get("sku")).casefold()), []).append(p)
    known: Dict[Tuple[str, str], Any] = {}
    for r in rows:
        key = (r["marketplace"], cat._norm(r["sku"]).casefold())
        if key not in known:
            hit = cat.sku_match(r["sku"], by_sku.get(key, ()), r["marketplace"])
            known[key] = customers.label_needs(cat.product_text(hit), cat.items_in, cat.needs_for) if hit else None
        if known[key] is not None:
            r["needs_custom"] = known[key]
        elif r["needs_custom"] is None:
            r["needs_custom"] = customers.label_needs(r["product"], cat.items_in, cat.needs_for)
        r["has_details"] = r["has_details"] or _gives_details(r.pop("custom", ""))
    return rows


async def uploaded_labels() -> List[Dict[str, Any]]:
    rows = [dict(r) for r in await db().fetch(_ALL)]
    return await asyncio.to_thread(with_products, rows, list(CATALOGUE))

"""The product list held in memory, and which product an SKU is."""
from typing import Any, Dict, List, Tuple

import catalogue as cat
import engraving
from core import BOT_RULE, PRODUCT_EXTRA, apply_bot_rule, db, log


CATALOGUE: List[Dict[str, str]] = []

CUSTOM_CHARMS: Dict[str, int] = {}  # items added with "+ New Item": charms included
ENGRAVING_KINDS = {"leather": "Leather Strip", "direct": "Direct on Product", "none": "Not Required"}


def engraving_kind(item: str) -> str:
    """How an item type is engraved: on a leather strip, directly on the item, or not at all."""
    if item in engraving.LEATHER_ITEMS or item == "diary":
        return "leather"
    return "direct" if engraving.txt_section(item, "") else "none"


def register_custom_item(item: str, name_req: bool, charms: int, kind: str) -> None:
    """Rule: an item added with "+ New Item" works like the built-in ones: the bot asks its name / charms, labels and
    engraving.txt place it by its engraving category (direct items get their own heading in engraving.txt)."""
    cat.NEEDS[item] = (bool(name_req), charms > 0)
    if item not in cat.ITEM_ORDER:
        cat.ITEM_ORDER.append(item)
    CUSTOM_CHARMS[item] = max(0, int(charms))
    engraving.LEATHER_ITEMS.discard(item)
    engraving.TXT_ITEM.pop(item, None)
    if kind == "leather" and name_req:
        engraving.LEATHER_ITEMS.add(item)
    elif kind == "direct" and name_req:
        engraving.TXT_ITEM[item] = item
        if item not in engraving.TXT_HEADINGS:
            at = next(i for i, (k, _) in enumerate(engraving.TXT_SECTIONS) if k == "unknown")
            engraving.TXT_SECTIONS.insert(at, (item, item.upper()))
            engraving.TXT_HEADINGS[item] = item.upper()


async def load_catalogue() -> None:
    _CAT_ROWS["checked"] = 0.0  # the Products search reloads the changed listings on its next call
    rows = await db().fetch("SELECT shop, marketplace, product_id, sku, title, items, items_fixed, products_fixed "
                            "FROM catalogue_products WHERE active")
    CATALOGUE[:] = [dict(r) for r in rows]
    for r in await db().fetch("SELECT item, name_req, charms, engraving FROM custom_items"):
        register_custom_item(r["item"], r["name_req"], r["charms"], r["engraving"])
    PRODUCT_EXTRA[:] = [(r["name"], r["item"]) for r in await db().fetch("SELECT name, item FROM product_names ORDER BY name")]
    if BOT_RULE:
        apply_bot_rule(dict(BOT_RULE))  # the categories' rules again, now that the added items are known


def product_table() -> Dict[str, Tuple[str, str]]:
    return cat.product_table(PRODUCT_EXTRA)


SKU_KEY = r"lower(regexp_replace({}, '\s+', '', 'g'))"  # capitals and spaces don't make another SKU


def sku_key(sku: str) -> str:
    return "".join(sku.split()).lower()


# SKUs that still need their details. From a label: until its products are set; from the Business OS: until it is in Products.
NEW_SKUS = ("FROM label_new_skus n WHERE NOT n.dismissed AND NOT EXISTS (SELECT 1 FROM catalogue_products c "
            f"WHERE {SKU_KEY.format('c.sku')} = {SKU_KEY.format('n.sku')} AND n.marketplace IN ('', c.marketplace) "
            "AND (n.source = 'bos' OR c.products_fixed <> ''))")


async def note_new_skus(found: Dict[Tuple[str, str], str]) -> None:
    """Rule: an SKU printed on a label that the product list doesn't have (or whose products can't be read) is listed
    under Products > New from labels for staff to fill in. One that staff removed stays removed."""
    try:
        for (market, sku), desc in found.items():
            await db().execute(
                "INSERT INTO label_new_skus (marketplace, sku, title) SELECT $1::text, $2::text, $3::text WHERE NOT EXISTS (SELECT 1 FROM label_new_skus n "
                f"WHERE n.dismissed AND n.marketplace IN ('', $1::text) AND {SKU_KEY.format('n.sku')} = {SKU_KEY.format('$2::text')}) ON CONFLICT (marketplace, sku) "
                "DO UPDATE SET seen = label_new_skus.seen + 1, last_seen = now(), source = 'label', "
                "title = CASE WHEN EXCLUDED.title <> '' THEN EXCLUDED.title ELSE label_new_skus.title END",
                market, sku, desc[:300])
    except Exception:  # noqa: BLE001
        log.exception("Saving new SKUs from labels failed")


async def list_label_skus() -> None:
    """Owner (29 Dec 2026): every SKU on an uploaded label that isn't filled in Products waits there for its details, also one
    that needs no name or charm, one whose finished PDF is never downloaded, and Amazon's. What staff removed stays removed."""
    try:
        # one that CELED OS told first waits like the others from its first label on; without a marketplace there, the label's row takes its place
        seen = f"(SELECT channel, {SKU_KEY.format('sku')} AS k, max(last_seen) AS last FROM label_record WHERE sku <> '' AND channel <> '' GROUP BY 1, 2) l "
        told = f"n.source = 'bos' AND NOT n.dismissed AND {SKU_KEY.format('n.sku')} = l.k"
        await db().execute(f"UPDATE label_new_skus n SET source = 'label', last_seen = l.last FROM {seen} WHERE n.marketplace = l.channel AND {told}")
        await db().execute(f"DELETE FROM label_new_skus n USING {seen} WHERE n.marketplace = '' AND {told}")
        await db().execute(
            "INSERT INTO label_new_skus (marketplace, sku, title, seen, source, first_seen, last_seen) "
            "SELECT l.channel, l.sku, left(regexp_replace(l.title, '\\s*\\[set:[^\\]]*\\]\\s*', ' ', 'gi'), 300), l.n, 'label', l.first, l.last FROM ("
            f"SELECT channel, {SKU_KEY.format('sku')} AS k, (array_agg(sku ORDER BY last_seen DESC))[1] AS sku, "
            "(array_agg(title ORDER BY title <> '' DESC, last_seen DESC))[1] AS title, count(*) AS n, min(first_seen) AS first, max(last_seen) AS last "
            "FROM label_record WHERE sku <> '' AND channel <> '' GROUP BY 1, 2) l "
            f"WHERE NOT EXISTS (SELECT 1 FROM catalogue_products c WHERE {SKU_KEY.format('c.sku')} = l.k AND c.marketplace = l.channel AND c.products_fixed <> '') "
            f"AND NOT EXISTS (SELECT 1 FROM label_new_skus n WHERE {SKU_KEY.format('n.sku')} = l.k "
            "AND (n.marketplace = l.channel OR (n.marketplace = '' AND (n.dismissed OR NOT EXISTS (SELECT 1 FROM catalogue_products c "
            f"WHERE {SKU_KEY.format('c.sku')} = l.k AND c.products_fixed <> ''))))) ON CONFLICT DO NOTHING")
    except Exception:  # noqa: BLE001
        log.exception("Listing the new SKUs of the labels failed")


_CAT_ROWS: Dict[str, Any] = {"stamp": None, "checked": 0.0, "rows": [], "words": set()}

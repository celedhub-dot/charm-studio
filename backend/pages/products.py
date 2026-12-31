"""The Products page: SKUs, custom charms, colours, sets, and the listings of every shop."""
import asyncio
import re
import time
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

import bot_rule
import catalogue as cat
import product_search
from core import BOT_RULE, COLOURS_OUT, apply_bot_rule, db, load_settings, row_dict, save_setting
from logins import api, current_user
from products import (
    CUSTOM_CHARMS, ENGRAVING_KINDS, NEW_SKUS, SKU_KEY, _CAT_ROWS, engraving_kind, load_catalogue, product_table,
    sku_key,
)
from orders import labels_changed
from pieces import free_charms
from form_sync import ORDER_FORMS, form_is_current, sync_order_forms_safe
from label_record import label_counts, load_photos, photo_of


@api.get("/catalogue/product-names")
async def product_names():
    """Every product name staff can pick for a listing, with its item type (how it is engraved, charms)."""
    names = sorted(product_table().values(), key=lambda x: (cat.ITEM_ORDER.index(x[1]) if x[1] in cat.ITEM_ORDER else 99, x[0]))
    return {"names": [{"name": n, "item": i, "charm": cat.NEEDS[i][1], "engraved": cat.NEEDS[i][0],
                       "charms": free_charms(i, False), "engraving": ENGRAVING_KINDS[engraving_kind(i)]} for n, i in names],
            "items": [i for i in cat.ITEM_ORDER]}


class NewItemIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    name_required: bool = True
    charms: int = Field(0, ge=0, le=5)
    engraving: str = "leather"  # leather | direct | none
    category: str = Field("", max_length=30)  # its main category; "" = the one of its kind
    colours: Optional[List[str]] = Field(None, max_length=40)  # None: not set; [] = colour not required


@api.post("/catalogue/items")
async def add_item(body: NewItemIn):
    """Rule: "+ New Item": a product name with its name / charm / engraving needs. When a built-in item of the same
    kind is named in it ("Royal Wallet": a wallet, 1 charm, leather strip) it works like that item; otherwise it
    becomes an item of its own."""
    name = " ".join(body.name.split())
    kind = body.engraving if body.engraving in ENGRAVING_KINDS else "leather"
    if not body.name_required:
        kind = "none"  # nothing to engrave without a name
    if name.lower() in product_table():
        raise HTTPException(409, f"{name} is already in the list.")
    charms = body.charms if body.name_required else 0
    if body.category:
        try:
            bot_rule.set_item(BOT_RULE, [name], body.category, body.colours or [])  # checked before anything is saved
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
    same = [i for i in cat.items_in(name) if cat.NEEDS[i] == (body.name_required, charms > 0)
            and free_charms(i, False) == charms and engraving_kind(i) == kind and i not in CUSTOM_CHARMS]
    if same:
        item = same[0]
    elif not body.name_required and charms == 0 and kind == "none":
        item = "plain item"
    else:
        item = re.sub(r"[^a-z0-9 ]+", "", name.lower()).strip()[:60] or "item"
        if item in cat.NEEDS and item not in CUSTOM_CHARMS:
            item = f"{item} item"
        await db().execute(
            "INSERT INTO custom_items (item, name_req, charms, engraving, created_by) VALUES ($1,$2,$3,$4,$5) "
            "ON CONFLICT (item) DO UPDATE SET name_req=EXCLUDED.name_req, charms=EXCLUDED.charms, engraving=EXCLUDED.engraving",
            item, body.name_required, charms, kind, current_user.get())
    await db().execute("INSERT INTO product_names (name, item, created_by) VALUES ($1,$2,$3)", name, item, current_user.get())
    await load_catalogue()
    if body.category:
        await store_bot_rule(bot_rule.set_item(BOT_RULE, [name], body.category, body.colours or []))
    return {"name": name, "item": item, "name_required": cat.NEEDS[item][0], "charms": free_charms(item, False),
            "engraving": ENGRAVING_KINDS[engraving_kind(item)]}


class ProductNameIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    item: str


@api.post("/catalogue/product-names")
async def add_product_name(body: ProductNameIn):
    """A new product name ("Royal Wallet"), engraved like the item type chosen for it."""
    name = " ".join(body.name.split())
    if body.item not in cat.NEEDS:
        raise HTTPException(400, "Choose what kind of item it is.")
    if name.lower() in product_table():
        raise HTTPException(409, f"{name} is already in the list.")
    await db().execute("INSERT INTO product_names (name, item, created_by) VALUES ($1,$2,$3)", name, body.item, current_user.get())
    await load_catalogue()
    return {"name": name, "item": body.item}


FORM_SYNC: Dict[str, Any] = {"task": None}


async def store_bot_rule(rule: Dict[str, Any]) -> None:
    """Save the BOT Rule changed on Products & SKUs. The order form's draft in Meta follows a minute after the last
    change (many items are filled in one go); customers get it only after Publish."""
    rule = bot_rule.clean(rule)
    if rule == BOT_RULE:
        return
    await save_setting("bot_rule", rule)
    apply_bot_rule(rule)

    async def later() -> None:
        await asyncio.sleep(60)
        await sync_order_forms_safe()
    if FORM_SYNC["task"]:
        FORM_SYNC["task"].cancel()
    FORM_SYNC["task"] = asyncio.create_task(later())


def item_colour_list() -> Dict[str, Any]:
    """Every item with its main category and colours. Other names of an item on the sheet (Premium Wallet = Imported
    Wallet) are shown with it."""
    table = product_table()
    rows: Dict[str, Dict[str, Any]] = {n: {"name": n, "item": i, "also": []} for n, i in table.values()}
    for c in BOT_RULE["categories"]:
        for n in dict.fromkeys(bot_rule._names(c) + [x for items, _ in bot_rule.colour_lines(c) for x in items]):
            if n.lower() in table:
                continue
            found, unknown = cat.parse_products(n, table)
            if len(found) == 1 and not unknown:
                rows[found[0][0]]["also"].append(n)
            else:
                rows.setdefault(n, {"name": n, "item": (cat.items_in(n) or [""])[0], "also": []})
    for r in rows.values():
        allowed, own = bot_rule.allowed_colours(BOT_RULE, r["name"], r["item"], cat.items_in)
        r.update(category=bot_rule.category_of(BOT_RULE, r["name"], r["item"], cat.items_in), colours=allowed or [], own=own,
                 out=[a for a in allowed or [] if bot_rule._fits(a, COLOURS_OUT.get(r["name"], []))],
                 state="list" if allowed else "none" if allowed is not None else "unset")
    order = {c["title"]: k for k, c in enumerate(BOT_RULE["categories"])}
    palette: Dict[str, str] = {}
    for r in rows.values():
        for col in r["colours"]:
            palette.setdefault(bot_rule._plain(col), col)
    return {"items": sorted(rows.values(), key=lambda r: (order.get(r["category"], 99), r["name"].lower())),
            "categories": [{**{k: c[k] for k in ("title", "names", "charms", "extras", "colour")}, "pieces": c.get("pieces", 0)} for c in BOT_RULE["categories"]],
            "colours": sorted(palette.values(), key=str.lower), "extras": bot_rule.EXTRAS,
            "form_waiting": bool(ORDER_FORMS) and not all(form_is_current(f) for f in ORDER_FORMS.values())}


@api.get("/catalogue/item-colours")
async def item_colours():
    return item_colour_list()


class ColoursOutIn(BaseModel):
    out: Dict[str, List[str]] = Field(..., max_length=300)  # {item name: colours out of stock}


@api.put("/catalogue/colours-out")
async def save_colours_out(body: ColoursOutIn):
    """Owner (25 Dec 2026), Settings > Charm, Colour & Bot: the colours of each item that are out of stock."""
    items, new = {r["name"]: r for r in item_colour_list()["items"]}, {}
    for name, colours in body.out.items():
        row = items.get(name)
        if not row:
            raise HTTPException(404, f"{name[:60]} isn't in the item list.")
        gone = [a for a in row["colours"] if a in colours]
        for n in [name, *row["also"]] if gone else []:
            new[n] = gone
    await save_setting("colours_out", new)
    await load_settings()
    return item_colour_list()


class ItemColoursIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    category: str = Field(..., min_length=1, max_length=30)
    colours: List[str] = Field(default_factory=list, max_length=40)  # [] = colour not required


@api.put("/catalogue/item-colours")
async def save_item_colours(body: ItemColoursIn):
    """Owner (24 Dec 2026): the team fills which colours an item comes in, and its main category."""
    row = next((r for r in item_colour_list()["items"] if r["name"].lower() == body.name.strip().lower()), None)
    if not row:
        raise HTTPException(404, "This item isn't in the list.")
    try:
        await store_bot_rule(bot_rule.set_item(BOT_RULE, [row["name"], *row["also"]], body.category, body.colours))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return item_colour_list()


class MainCategoryIn(BaseModel):
    title: str = Field(..., min_length=2, max_length=30)
    names: int = Field(1, ge=0, le=3)
    charms: int = Field(0, ge=0, le=3)
    extras: Literal["none", "name", "paid", "sides"] = "none"
    colour: bool = True  # ask the colour in the order form


@api.post("/catalogue/categories")
async def add_main_category(body: MainCategoryIn):
    """Owner (24 Dec 2026): a new main category for items (Wallet, Keychain, Passport cover...)."""
    try:
        await store_bot_rule(bot_rule.add_category(BOT_RULE, body.title, body.names, body.charms, body.extras, body.colour))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return item_colour_list()


@api.get("/catalogue/new-skus")
async def new_skus_list(q: str = "", marketplace: str = ""):
    """SKUs seen on labels that still need their products set (a saved SKU drops off the list); the Products page's
    search and marketplace filter narrow it the same way as All SKUs."""
    rows = [dict(r) for r in await db().fetch(
        f"SELECT n.marketplace, n.sku, n.title, n.seen, n.source, n.first_seen, n.last_seen {NEW_SKUS} "
        "AND ($1 = '' OR n.marketplace IN ('', $1)) ORDER BY n.last_seen DESC, n.sku LIMIT 300", marketplace)]
    made = await label_counts()
    for r in rows:
        r["photo"] = photo_of(r["sku"])
        r["seen"] = made.get((r["marketplace"], r["sku"].strip().lower())) or r["seen"]
    q = " ".join((q or "").split())[:120]
    return product_search.search(rows, q, (await catalogue_rows())[1] | product_search.vocabulary(rows))[0] if q else rows


@api.get("/catalogue/new-skus/count")
async def new_skus_count():
    """The number beside Products & SKUs in the menu. """
    return {"count": await db().fetchval(f"SELECT count(*) {NEW_SKUS}")}


class NewSkuKey(BaseModel):
    marketplace: str = Field(..., max_length=20)
    sku: str = Field(..., min_length=1, max_length=120)


@api.post("/catalogue/new-skus/dismiss")
async def dismiss_new_sku(body: NewSkuKey):
    await db().execute("UPDATE label_new_skus SET dismissed = true WHERE marketplace=$1 AND sku=$2", body.marketplace, body.sku)
    return {"ok": True}


@api.get("/catalogue/listings")
async def catalogue_listings(q: str = "", limit: int = 50, offset: int = 0, marketplace: str = "", shop: str = "",
                             status: str = "", contents: str = ""):
    """Listings holding every searched word (any order; short forms and spelling slips allowed), best match first, with
    what each holds. Filters: marketplace, shop, status (active / inactive), contents (set / unset)."""
    q = " ".join((q or "").split())[:120]
    rows, vocab = await catalogue_rows()
    keep = lambda d: ((not marketplace or d["marketplace"] == marketplace) and (not shop or d["shop"] == shop)  # noqa: E731
                      and (status not in ("active", "inactive") or d["active"] == (status == "active"))
                      and (contents not in ("set", "unset") or bool(d["products_fixed"]) == (contents == "set")))
    hits, groups = product_search.search([d for d in rows if keep(d)], q, vocab)
    await load_photos()
    made = await label_counts()
    page = [{**{k: v for k, v in d.items() if k != "_ts"}, "photo": photo_of(d["sku"], d["product_id"]),
             "labels": made.get((d["marketplace"], d["sku"].strip().lower()), 0)}
            for d in hits[max(0, offset): max(0, offset) + max(1, min(limit, 200))]]
    shops = sorted({(d["shop"], d["marketplace"]) for d in rows})
    return {"listings": page, "shops": [{"shop": a, "marketplace": b} for a, b in shops], "total": len(hits), "terms": groups}


async def catalogue_rows() -> Tuple[List[Dict[str, Any]], set]:
    """Every listing (with what it reads as) and every catalogue word, kept until a listing is added or changed
    (checked at most every 30 s; a save or catalogue upload here reloads at once)."""
    if time.monotonic() - _CAT_ROWS["checked"] < 30 and _CAT_ROWS["rows"]:
        return _CAT_ROWS["rows"], _CAT_ROWS["words"]
    _CAT_ROWS["checked"] = time.monotonic()
    stamp = tuple(await db().fetchrow("SELECT count(*), max(updated_at) FROM catalogue_products"))
    if stamp != _CAT_ROWS["stamp"]:
        rows = [dict(r) for r in await db().fetch(
            "SELECT shop, marketplace, product_id, sku, title, items, items_fixed, products_fixed, active, "
            "extract(epoch FROM updated_at) AS _ts FROM catalogue_products ORDER BY active DESC, updated_at DESC, sku")]
        for d in rows:
            d["reads_as"] = ", ".join(cat.items_in(cat.product_text(d)))
        _CAT_ROWS.update(stamp=stamp, rows=rows, words=product_search.vocabulary(rows))
    return _CAT_ROWS["rows"], _CAT_ROWS["words"]


class ListingProduct(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    count: int = Field(1, ge=1, le=20)


class ListingIn(BaseModel):
    shop: str = Field(..., min_length=1, max_length=60)
    marketplace: str
    product_id: str = Field("", max_length=120)  # empty: a new listing added by hand
    sku: str = Field(..., min_length=1, max_length=120)
    title: str = Field("", max_length=500)
    products: List[ListingProduct] = Field(..., min_length=1, max_length=10)


@api.put("/catalogue/listing")
async def save_listing(body: ListingIn):
    """Set what a listing holds by product name (single product or a combo of 2-10 items); a new SKU is added."""
    if body.marketplace not in ("meesho", "flipkart", "amazon"):
        raise HTTPException(400, "Choose Meesho, Flipkart or Amazon.")
    table = product_table()
    products: List[Tuple[str, int]] = []
    for p in body.products:
        hit = table.get(" ".join(p.name.split()).lower())
        if not hit:
            raise HTTPException(400, f"{p.name} isn't in the product list: add it as a new product name first.")
        products.append((hit[0], p.count))
    fixed, items = cat.products_text(products), cat.items_from_products(products, table)
    sku, shop = body.sku.strip(), " ".join(body.shop.split())
    pid = body.product_id.strip() or f"manual-{sku}"
    title = body.title.strip() or ", ".join(f"{n} x {name}" if n > 1 else name for name, n in products)
    await db().execute(
        "INSERT INTO catalogue_products (shop, marketplace, product_id, sku, title, items, items_fixed, products_fixed, active, updated_at) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,true,now()) ON CONFLICT (shop, marketplace, product_id) DO UPDATE SET "
        "items_fixed=EXCLUDED.items_fixed, products_fixed=EXCLUDED.products_fixed, sku=EXCLUDED.sku, "
        "title=CASE WHEN $9 THEN EXCLUDED.title ELSE catalogue_products.title END, updated_at=now()",
        shop, body.marketplace, pid, sku, title, ",".join(cat.items_in(title)), items, fixed, bool(body.title.strip()))
    await db().execute(f"DELETE FROM label_new_skus WHERE marketplace IN ('', $1) AND {SKU_KEY.format('sku')} = $2", body.marketplace, sku_key(sku))
    await load_catalogue()
    labels_changed()  # whether its labels need a name or charm may be another now
    return {"shop": shop, "marketplace": body.marketplace, "product_id": pid, "sku": sku, "products_fixed": fixed, "items_fixed": items}


@api.get("/catalogue")
async def catalogue_summary():
    files = await db().fetch(
        "SELECT shop, marketplace, count(*) AS products, count(*) FILTER (WHERE active) AS active, max(updated_at) AS updated_at "
        "FROM catalogue_products GROUP BY 1, 2 ORDER BY 1, 2")
    types = await db().fetch("SELECT items, count(*) AS n FROM catalogue_products WHERE active GROUP BY 1 ORDER BY 2 DESC LIMIT 25")
    out_types = []
    for t in types:
        items = [i for i in (t["items"] or "").split(",") if i]
        needs = cat.needs_for(", ".join(items)) if items else None
        out_types.append({
            "items": ", ".join("Metal keychain" if i == "keychain" else i.capitalize() for i in items) or "Not personalised / other",
            "count": t["n"],
            "asks": ("nothing" if not needs or not needs["name"] else
                     ("a name for each item" if needs["items"] else "name") + (" + charm number" if needs["charm"] else "")
                     + (" (or a logo photo)" if needs["logo"] and not needs["charm"] else "")),
        })
    return {"files": [row_dict(r) for r in files], "types": out_types}


@api.post("/catalogue/import")
async def catalogue_import(shop: str = Form(...), file: UploadFile = File(...)):
    """Owner only: a Meesho inventory file or Flipkart listing file. Keeps names, IDs and type; drops prices/stock."""
    shop = " ".join((shop or "").split())[:60]
    if not shop:
        raise HTTPException(400, "Choose which shop this file is for.")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "That file is too big (over 5 MB).")
    try:
        marketplace, rows = cat.parse_export(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Couldn't read this file. Upload the Meesho inventory .xlsx or Flipkart listing .xls as downloaded.")
    if not rows:
        raise HTTPException(400, "No products found in this file.")
    async with db().acquire() as conn, conn.transaction():
        await conn.executemany(
            "INSERT INTO catalogue_products (shop, marketplace, product_id, sku, title, grp, items, active, updated_at) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,now()) ON CONFLICT (shop, marketplace, product_id) DO UPDATE SET "
            "sku=EXCLUDED.sku, title=EXCLUDED.title, grp=EXCLUDED.grp, items=EXCLUDED.items, active=EXCLUDED.active, updated_at=now()",
            [(shop, marketplace, r["product_id"], r["sku"][:120], r["title"], r["group"], ",".join(cat.items_in(r["title"])),
              bool(r["active"])) for r in rows])
    await load_catalogue()
    return {"shop": shop, "marketplace": marketplace, "products": len(rows), "active": sum(1 for r in rows if r["active"])}

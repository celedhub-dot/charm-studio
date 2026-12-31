"""The Orders page and the dashboard: adding, changing, finding and exporting orders, and the orders by label."""
import asyncio
import csv
import io
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

import pymupdf as fitz
from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import box_names
import catalogue as cat
import customers
import label_orders
from label_pdf import GREEN, INK, truncate, WHITE
from core import (
    FUZZY_MIN, ORDER_FIELDS, ORDER_SELECT, SETTINGS, SOURCES, _like, db, fuzzy_score, fuzzy_text, iso, log, row_dict,
)
from logins import api, permitted
from order_ids import SHOP_UTC_OFFSET, clean_order_id, id_prefix, norm_id, parse_order_date
from pieces import clean_caption, piece_charms
from orders import INSERT_ORDER_SQL, OrderIn, build_order, insert_order, label_order_rows, order_args, upsert_learning
from customer_list import bulk_chats, label_chats, shown_customers


class OrderPatch(BaseModel):
    order_id: Optional[str] = None
    product_name: Optional[str] = None
    charm: Optional[str] = None
    notes: Optional[str] = None
    colour: Optional[str] = None
    quantity: Optional[str] = None
    caption: Optional[str] = None
    extra_charms: Optional[str] = None
    buyer_name: Optional[str] = None
    source: Optional[str] = None
    channel: Optional[str] = None
    customer_phone: Optional[str] = None
    order_date: Optional[str] = None  # "" clears it


class BulkOrders(BaseModel):
    orders: List[OrderIn]


async def clean_saved_order_ids() -> int:
    """Order ID cleaner for orders already saved: "1-#3560...", "-3476...", "Order#3476..." -> the ID itself.
    Runs at startup; new and edited orders are cleaned when saved."""
    od = int((await db().execute(  # Rule (8 Dec): Flipkart orders start with OD; other numbers keep digits only
        "UPDATE orders SET order_id = 'OD' || order_id WHERE order_id ~ '^[0-9]{10,21}$' AND channel ILIKE '%flipkart%'")).split()[-1])
    od += int((await db().execute(
        "UPDATE orders SET order_id = substr(order_id, 3) WHERE order_id ~* '^OD[0-9]{8,}$' AND channel NOT ILIKE '%flipkart%'")).split()[-1])
    if od:
        log.info("Order ID cleaner: OD set as the rule says on %d saved order(s).", od)
    rows = await db().fetch("SELECT id, order_id, channel FROM orders WHERE order_id <> '' AND order_id NOT LIKE 'wa-%' "
                            "AND order_id !~ '^(OD)?[0-9]+(_[0-9]+)?$'")
    fixed = 0
    for r in rows:
        clean = clean_order_id(r["order_id"], r["channel"])
        if clean and clean != r["order_id"] and re.fullmatch(r"(OD)?\d+(_\d+)?", clean):
            result = await db().execute("UPDATE orders SET order_id = $2 WHERE id = $1 AND order_id = $3",
                                        r["id"], clean, r["order_id"])
            fixed += result == "UPDATE 1"
    if fixed:
        log.info("Order ID cleaner: cleaned %d saved order ID(s).", fixed)
    return fixed


@api.post("/orders")
async def create_order(order: OrderIn):
    return await insert_order(order.model_dump())


def id_like(typed: str) -> str:
    """LIKE pattern for part of an order ID (with or without Flipkart's OD: the digits are looked for anywhere)."""
    return "%" + norm_id(typed) + "%"


def order_filters(
    q: Optional[str] = None,
    phone: Optional[str] = None,
    order_id: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    tz: int = 330,
    source: str = "",
    added: str = "",
) -> tuple:
    """SQL WHERE clause and args for the Orders filters (all optional, combined with AND)."""
    conds: List[str] = []
    args: List[Any] = []
    if source in ("whatsapp", "other"):  # the dashboard's Orders by chat: From WhatsApp / Other sources
        conds.append(f"source {'=' if source == 'whatsapp' else '<>'} 'whatsapp'")
    if added == "today":  # saved today (Indian time), as the dashboard counts it
        args.append(datetime.now(label_orders.IST).replace(hour=0, minute=0, second=0, microsecond=0))
        conds.append(f"created_at >= ${len(args)}")
    if q and q.strip():
        args.append(_like(q.strip()))
        i = len(args)
        extra = ""
        digits, wanted = re.sub(r"\D", "", q), norm_id(q)
        if len(digits) >= 4:
            args.append(f"%{digits}%")
            extra += f" OR customer_phone LIKE ${len(args)}"
        if len(wanted) >= 4:
            args.append(id_like(q))
            extra += f" OR regexp_replace(upper(order_id), '[^A-Z0-9]', '', 'g') LIKE ${len(args)}"
        if id_prefix(q):  # Rule: an order ID matches on its first 8 digits (the rest may be mistyped)
            args.append(id_prefix(q) + "%")
            extra += f" OR regexp_replace(order_id, '[^0-9]', '', 'g') LIKE ${len(args)}"
        if fuzzy_text(q):  # Rule: names match with a typo too (closest first in the list)
            args.append(fuzzy_text(q))
            f = f"${len(args)}"
            extra += (f" OR {fuzzy_score(f, ['product_name', 'buyer_name'])} >= {FUZZY_MIN}"
                      f" OR (customer_phone <> '' AND EXISTS (SELECT 1 FROM wa_contacts wc WHERE wc.customer_phone = orders.customer_phone"
                      f" AND {fuzzy_score(f, ['wc.name'])} >= {FUZZY_MIN}))")
        conds.append(f"(order_id ILIKE ${i} OR product_name ILIKE ${i} OR charm ILIKE ${i} OR notes ILIKE ${i} OR colour ILIKE ${i} OR customer_phone ILIKE ${i} OR buyer_name ILIKE ${i}"
                     f" OR (customer_phone <> '' AND EXISTS (SELECT 1 FROM wa_contacts wc WHERE wc.customer_phone = orders.customer_phone AND wc.name ILIKE ${i})){extra})")
    if phone and phone.strip():
        digits = re.sub(r"\D", "", phone)
        if not digits:
            raise HTTPException(400, "Phone filter: type the digits of the number.")
        args.append(f"%{digits}%")
        conds.append(f"customer_phone LIKE ${len(args)}")
    if order_id and order_id.strip():
        wanted = norm_id(order_id)  # same matching as Label Studio: ignore spaces, dashes and case
        if not wanted:
            raise HTTPException(400, "Order ID filter: type letters or digits of the ID.")
        args.append(id_like(order_id))
        cond = f"regexp_replace(upper(order_id), '[^A-Z0-9]', '', 'g') LIKE ${len(args)}"
        if id_prefix(order_id):  # Rule: the first 8 digits are enough
            args.append(id_prefix(order_id) + "%")
            cond = f"({cond} OR regexp_replace(order_id, '[^0-9]', '', 'g') LIKE ${len(args)})"
        conds.append(cond)
    # Dates: the marketplace order date when known, otherwise when the order was saved.
    shift = timedelta(minutes=max(-720, min(tz, 840)))
    if start:
        t = _parse_when(start, "start")
        args += [(t + shift).date(), t]
        conds.append(f"((order_date IS NOT NULL AND order_date >= ${len(args) - 1}) OR (order_date IS NULL AND created_at >= ${len(args)}))")
    if end:
        t = _parse_when(end, "end")
        args += [(t + shift).date(), t]
        conds.append(f"((order_date IS NOT NULL AND order_date < ${len(args) - 1}) OR (order_date IS NULL AND created_at < ${len(args)}))")
    return (" WHERE " + " AND ".join(conds)) if conds else "", args


@api.get("/orders")
async def list_orders(
    q: Optional[str] = None,
    phone: Optional[str] = None,
    order_id: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    tz: int = 330,
    source: str = "",
    added: str = "",
    limit: Optional[int] = None,
    offset: int = 0,
    response: Response = None,
):
    """With `limit`: one page of orders, and how many match in all under X-Total."""
    where, args = order_filters(q, phone, order_id, start, end, tz, source, added)
    if limit is not None:
        response.headers["X-Total"] = str(await db().fetchval(f"SELECT count(*) FROM orders{where}", *args))
    order = "created_at DESC"
    if fuzzy_text(q):  # exact matches first, then the closest names, newest first within each
        args += [_like(q.strip()), fuzzy_text(q)]
        e, f = f"${len(args) - 1}", f"${len(args)}"
        order = (f"(order_id ILIKE {e} OR product_name ILIKE {e} OR buyer_name ILIKE {e} OR charm ILIKE {e} OR notes ILIKE {e}) DESC, "
                 f"round({fuzzy_score(f, ['product_name', 'buyer_name'])}::numeric, 1) DESC, created_at DESC")
    page = ""
    if limit is not None:
        args += [max(1, min(limit, 500)), max(0, offset)]
        page = f" LIMIT ${len(args) - 1} OFFSET ${len(args)}"
    rows, bulk = await asyncio.gather(
        db().fetch(f"SELECT {ORDER_SELECT} FROM orders{where} ORDER BY {order}, id{page}", *args), bulk_chats())
    return [{**row_dict(r), "bulk": bulk.get((r["channel"], r["customer_phone"]), "")} for r in rows]


@api.get("/orders/export.csv")
async def export_orders_csv(
    q: Optional[str] = None,
    phone: Optional[str] = None,
    order_id: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    tz: int = 330,
    source: str = "",
    added: str = "",
):
    where, args = order_filters(q, phone, order_id, start, end, tz, source, added)
    orders = [row_dict(r) for r in await db().fetch(f"SELECT {ORDER_SELECT} FROM orders{where} ORDER BY created_at DESC", *args)]
    buf = io.StringIO()
    cols = ["order_id", "order_date", "product_name", "colour", "charm", "quantity", "notes", "buyer_name", "customer_phone", "source", "created_at"]
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for o in orders:
        writer.writerow({c: o.get(c, "") for c in cols})
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="charm_orders.csv"'},
    )


def _parse_when(value: str, name: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise HTTPException(400, f"'{name}' must be a date and time like 2026-11-19T00:00:00+05:30.")
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def order_date_or_saved(o: Dict[str, Any]) -> tuple:
    """(date, from_marketplace) for an order: its marketplace date, else the date it was saved (shop time)."""
    d = parse_order_date(o.get("order_date")) if o.get("order_date") else None
    if d:
        return d, True
    saved = o.get("created_at")
    saved = datetime.fromisoformat(saved) if isinstance(saved, str) else saved
    return (saved + SHOP_UTC_OFFSET).date(), False


def build_order_sheet(orders: List[Dict[str, Any]], heading: str, subtitle: str, tz_minutes: int = 330) -> bytes:
    """A4 table of orders grouped under a heading per marketplace order date (or the saved date when unknown)."""
    width, height, margin = 595, 842, 36
    cols = [("#", 20), ("Order ID", 112), ("Name on product", 86), ("Colour", 52), ("Charm", 70), ("Qty", 26), ("Notes", 87), ("Phone", 70)]
    row_h, head_h, group_h, fs = 22, 18, 20, 7.5
    stripe, rule, grey = (0.96, 0.95, 0.92), (0.88, 0.86, 0.82), (0.45, 0.45, 0.45)
    tint = (0.91, 0.94, 0.89)
    keyed = []
    for o in orders:
        d, real = order_date_or_saved(o)
        keyed.append((d, str(o.get("created_at") or ""), real, o))
    keyed.sort(key=lambda k: (k[0], k[1]))
    any_saved = any(not real for _, _, real, _ in keyed)
    doc = fitz.open()

    def new_page(first: bool):
        page = doc.new_page(width=width, height=height)
        y = margin
        if first:
            page.insert_text((margin, y + 14), heading, fontname="hebo", fontsize=15, color=GREEN)
            page.insert_text((margin, y + 32), subtitle, fontname="helv", fontsize=9, color=INK)
            y += 44
        page.draw_rect(fitz.Rect(margin, y, width - margin, y + head_h), color=GREEN, fill=GREEN)
        x = margin
        for name, w in cols:
            page.insert_text((x + 4, y + 12), name, fontname="hebo", fontsize=fs, color=WHITE)
            x += w
        return page, y + head_h

    page, y = new_page(True)
    if not orders:
        page.insert_text((margin, y + 22), "No orders match.", fontname="helv", fontsize=10, color=grey)
    counts: Dict[date, int] = {}
    for d, _, _, _ in keyed:
        counts[d] = counts.get(d, 0) + 1
    current, n_in_group = None, 0
    for i, (d, _, real, o) in enumerate(keyed):
        if d != current:  # date heading
            if y + group_h + row_h > height - margin - 16:
                page, y = new_page(False)
            page.draw_rect(fitz.Rect(margin, y, width - margin, y + group_h), color=None, fill=tint)
            label = f"{d.strftime('%A, %d %b %Y')}  ·  {counts[d]} order{'s' if counts[d] != 1 else ''}"
            page.insert_text((margin + 6, y + 13.5), label, fontname="hebo", fontsize=8.5, color=GREEN)
            y += group_h
            current, n_in_group = d, 0
        if y + row_h > height - margin - 16:
            page, y = new_page(False)
        if n_in_group % 2:
            page.draw_rect(fitz.Rect(margin, y, width - margin, y + row_h), color=None, fill=stripe)
        n_in_group += 1
        values = [
            str(i + 1),
            (o.get("order_id") or "-") + ("" if real else " *"),
            o.get("product_name") or "-",
            o.get("colour") or "",
            o.get("charm") or "-",
            o.get("quantity") or "",
            o.get("notes") or "",
            f"+{o['customer_phone']}" if o.get("customer_phone") else "",
        ]
        x = margin
        for (_, w), val in zip(cols, values):
            page.insert_textbox(
                fitz.Rect(x + 3, y + 3, x + w - 3, y + row_h - 1), truncate(val, 70), fontname="helv", fontsize=fs, color=INK
            )
            x += w
        page.draw_line((margin, y + row_h), (width - margin, y + row_h), color=rule, width=0.5)
        y += row_h
    for n, pg in enumerate(doc):
        if any_saved:
            pg.insert_text((margin, height - 18), "* Order date not found on the chat or label yet, so it's listed under the date it was saved.",
                           fontname="helv", fontsize=6.5, color=grey)
        pg.insert_text((width - margin - 60, height - 18), f"Page {n + 1} of {doc.page_count}", fontname="helv", fontsize=7, color=grey)
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out


SHEET_MAX_ROWS = 3000


@api.get("/orders/sheet.pdf")
async def orders_sheet(
    start: Optional[str] = None,
    end: Optional[str] = None,
    tz: int = 0,
    title: str = "",
    phone: Optional[str] = None,
    order_id: Optional[str] = None,
):
    """Order sheet PDF for orders matching the filters: a period (`start`/`end`, ISO datetimes, up to 3 months),
    a customer `phone` and/or an `order_id`; at least one is needed.
    `tz` = minutes to add to UTC for printed times (the browser sends its own offset)."""
    if bool(start) != bool(end):
        raise HTTPException(400, "Give both a start and an end date, or neither.")
    if start:
        begin, finish = _parse_when(start, "start"), _parse_when(end, "end")
        if finish <= begin or finish - begin > timedelta(days=93):
            raise HTTPException(400, "Choose a period of up to 3 months.")
    elif not ((phone or "").strip() or (order_id or "").strip()):
        raise HTTPException(400, "Choose a date, a phone number or an order ID for the sheet.")
    tz = max(-720, min(tz, 840))
    where, args = order_filters(None, phone, order_id, start, end, tz)
    rows = await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders{where} ORDER BY created_at ASC LIMIT {SHEET_MAX_ROWS + 1}", *args
    )
    if len(rows) > SHEET_MAX_ROWS:
        raise HTTPException(400, f"That's more than {SHEET_MAX_ROWS} orders. Narrow it down with a date.")
    orders = [row_dict(r) for r in rows]
    shop = (SETTINGS.get("shop") or {}).get("shop_name") or "Custom Label"
    parts = [title.strip()[:60]] if title.strip() else []
    if not parts and start:
        parts.append((begin + timedelta(minutes=tz)).strftime("%d %b %Y"))
    if phone and phone.strip() and not title.strip():
        parts.append(f"phone {phone.strip()}")
    if order_id and order_id.strip() and not title.strip():
        parts.append(f"order {order_id.strip()}")
    parts.append(f"{len(orders)} order{'s' if len(orders) != 1 else ''}")
    pdf = build_order_sheet(orders, f"{shop} - order sheet", "  ·  ".join(parts), tz)
    if start:
        stamp = (begin + timedelta(minutes=tz)).strftime("%Y-%m-%d")
    else:
        stamp = re.sub(r"[^A-Za-z0-9_-]+", "", (order_id or phone or "filtered").strip())[:30] or "filtered"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="order_sheet_{stamp}.pdf"'})


@api.post("/orders/bulk")
async def bulk_orders(payload: BulkOrders):
    docs = [build_order(o.model_dump()) for o in payload.orders]
    docs = [d for d in docs if any(d[f] for f in ORDER_FIELDS)]
    if docs:
        async with db().acquire() as conn:
            async with conn.transaction():
                await conn.executemany(INSERT_ORDER_SQL, [order_args(d) for d in docs])
    return {"inserted": len(docs), "orders": [{k: iso(v) for k, v in d.items()} for d in docs]}


@api.patch("/orders/{oid}")
async def update_order(oid: str, patch: OrderPatch):
    changes = {k: (v.strip() if isinstance(v, str) else v) for k, v in patch.model_dump().items() if v is not None}
    if not changes:
        raise HTTPException(400, "No fields to update")
    if "customer_phone" in changes:
        changes["customer_phone"] = re.sub(r"\D", "", changes["customer_phone"])
    if "order_id" in changes:
        channel = changes.get("channel") or await db().fetchval("SELECT channel FROM orders WHERE id = $1", oid)
        changes["order_id"] = clean_order_id(changes["order_id"], channel)  # Rule: order IDs are always saved clean
    if "product_name" in changes:
        changes["product_name"] = box_names.tidy_all(changes["product_name"])  # "Ravi 4 pencils" -> "Ravi (4 pencils)"
    if "caption" in changes:
        changes["caption"] = clean_caption(changes["caption"])
    if "order_date" in changes:
        raw = changes["order_date"]
        changes["order_date"] = parse_order_date(raw) if raw else None
        if raw and changes["order_date"] is None:
            raise HTTPException(400, "Order date doesn't look right. Use a date like 2026-11-19.")
    if "charm" in changes or "product_name" in changes:  # bulk orders: one charm per name, in the same order
        now = await db().fetchrow("SELECT product_name, charm FROM orders WHERE id = $1", oid)
        if now:
            charm = changes.get("charm", now["charm"])
            tidy = piece_charms(changes.get("product_name", now["product_name"]), charm)
            if tidy != charm or "charm" in changes:
                changes["charm"] = tidy
    cols = list(changes.keys())  # keys come from the pydantic model, never from user input
    sets = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    before = await db().fetchrow(f"SELECT {ORDER_SELECT} FROM orders WHERE id = $1", oid)
    row = await db().fetchrow(
        f"UPDATE orders SET {sets} WHERE id = $1 RETURNING {ORDER_SELECT}", oid, *[changes[c] for c in cols]
    )
    if not row:
        raise HTTPException(404, "Order not found")
    try:
        await note_corrections(before, row)
    except Exception:  # noqa: BLE001  (a note for the owner never stops a save)
        log.exception("Could not note an order correction")
    return row_dict(row)


BOT_SOURCES = ("whatsapp", "screenshot", "pending", "ai")  # orders the bot (or its reader) saved
CORRECTED_FIELDS = {"product_name": "Name", "charm": "Charm", "colour": "Colour", "quantity": "Quantity", "caption": "Caption"}


async def note_corrections(before, after) -> None:
    """Rule: when staff change a detail the bot saved (it read it wrong), it's listed under Learned from chats."""
    if not before or before["source"] not in BOT_SOURCES:
        return
    for field, title in CORRECTED_FIELDS.items():
        old, new = (before[field] or "").strip(), (after[field] or "").strip()
        if old and old != new:
            await upsert_learning("correction", f"{before['id']}|{field}", f"{title}: the bot saved “{old[:300]}”",
                                  f"Staff changed it to “{new[:300]}”" if new else "Staff removed it",
                                  f"Order {before['order_id']} · {before['channel']} · +{before['customer_phone']}", replace=True)


@api.delete("/orders/{oid}")
async def delete_order(oid: str):
    res = await db().execute("DELETE FROM orders WHERE id = $1", oid)
    if res.endswith(" 0"):
        raise HTTPException(404, "Order not found")
    return {"deleted": 1}


@api.delete("/orders")
async def delete_all_orders():
    res = await db().execute("DELETE FROM orders")
    return {"deleted": int(res.split()[-1])}


@api.get("/stats")
async def stats():
    today_start = datetime.now(label_orders.IST).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = await db().fetch("SELECT source, count(*) AS n, count(*) FILTER (WHERE created_at >= $1) AS today FROM orders GROUP BY source",
                            today_start)
    by_source, today_by_source = {s: 0 for s in SOURCES}, {s: 0 for s in SOURCES}
    for r in rows:
        by_source[r["source"] or "manual"] = by_source.get(r["source"] or "manual", 0) + r["n"]
        today_by_source[r["source"] or "manual"] = today_by_source.get(r["source"] or "manual", 0) + r["today"]
    return {
        "total_orders": sum(by_source.values()),
        "today_orders": sum(today_by_source.values()),
        "whatsapp_orders": by_source["whatsapp"],
        "by_source": by_source,
        "today_by_source": today_by_source,
    }


@api.get("/label-orders/counts")
async def label_order_counts():
    """Dashboard > Orders by label: Real and Fake, all and today, per shop and marketplace, and the last 7 days."""
    return {**label_orders.summary(await label_order_rows(), datetime.now(label_orders.IST).date()), "can_list": permitted("customers")}


@api.get("/label-orders")
async def label_order_list(day: str = "", shop: Literal["", "celed", "meestuffs", "unknown"] = "",
                           market: Literal["", "flipkart", "meesho", "amazon"] = "", kind: Literal["", "real", "fake"] = "",
                           pay: Literal["", "cod", "prepaid", "unknown"] = "", limit: int = 50, offset: int = 0):
    """The label orders behind one number of the dashboard, with the customer and what to do."""
    today = datetime.now(label_orders.IST).date()
    rows, people, back = await asyncio.gather(
        label_order_rows(), shown_customers(), db().fetch("SELECT order_id, kind FROM customer_returns"))
    try:
        found = label_orders.pick(rows, today, day, shop, market, kind, pay)
    except ValueError:
        raise HTTPException(400, "day must be 'today' or a date like 2026-12-26.")
    page = found[max(0, offset): max(0, offset) + max(1, min(limit, 100))]
    person = {p["key"]: p for p in people}
    came_back = {customers.base_order(r["order_id"]): r["kind"] for r in back}
    blank: Dict[str, int] = {}
    for r in rows:
        if not r["real"]:
            k = customers.customer_key(r["buyer"], r["address"])
            blank[k] = blank.get(k, 0) + 1
    spots = [{"page": i, "matches": [r["order"]] if r["order"] else [], "detected_ids": [r["order_id"]]} for i, r in enumerate(page)]
    await label_chats(spots)
    out = []
    for r, spot in zip(page, spots):
        k = customers.customer_key(r["buyer"], r["address"])
        who, order, chat = person.get(k) if k else None, r["order"] or {}, spot.get("chat")
        level, action = label_orders.advice(r, today, cat.needs_for(r["product"]), who, came_back.get(customers.base_order(r["order_id"]), ""),
                                            bool(chat), blank.get(k, 1) - 1 if k and not r["real"] else 0)
        out.append({**{x: r[x] for x in ("order_id", "market", "payment", "real", "buyer", "address", "city", "state", "pincode",
                                         "sku", "qty")},
                    "shop": r["shop"] or "unknown", "day": r["day"].isoformat() if r["day"] else "",
                    "product": re.sub(r"\s*\[set:[^\]]*\]\s*", " ", r["product"], flags=re.I).strip(),
                    "phone": order.get("customer_phone") or (chat or {}).get("phone") or (who or {}).get("phone") or "",
                    "name": order.get("product_name") or "", "charm": order.get("charm") or "", "chat": chat, "level": level, "action": action})
    return {"total": len(found), "orders": out}

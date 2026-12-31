"""Saving, changing and reading orders in the database."""
import asyncio
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pydantic import BaseModel

import box_names
import order_names
import label_orders
from all_labels import uploaded_labels
from core import ORDER_COLUMNS, ORDER_SELECT, SOURCES, db, iso, now_utc, one_line, row_dict
from logins import api
from order_ids import clean_order_id, norm_id, parse_order_date
from whatsapp import is_bsuid
from pieces import (
    KEEP, _PAID, capitalize_engraving_name, charm_spot, clean_buyer_name, clean_caption, drop_names, pen_names, piece_charms, whole,
)


class OrderIn(BaseModel):
    order_id: str = ""
    product_name: str = ""
    charm: str = ""
    notes: str = ""
    colour: str = ""
    quantity: str = ""  # as the customer wrote it, e.g. "2"
    caption: str = ""  # passport cover caption, up to 4 lines
    extra_charms: str = ""  # charms beyond the free ones, waiting for the Rs 20 payment to be confirmed
    buyer_name: str = ""  # the customer on the marketplace order: for searching, never engraved
    source: str = "manual"
    channel: str = ""
    customer_phone: str = ""
    order_date: Optional[str] = None  # marketplace order date, e.g. 2026-11-19


def build_order(data: Dict[str, Any]) -> Dict[str, Any]:
    source = str(data.get("source") or "manual")
    if source not in SOURCES:
        source = "manual"
    name = box_names.tidy_all(str(data.get("product_name") or "").strip())
    return {
        "id": str(uuid.uuid4()),
        "order_id": clean_order_id(data.get("order_id"), data.get("channel")),  # "#3571 2345..." / "Order#3571..." -> "35712345..."
        "product_name": capitalize_engraving_name(name) if source in ("whatsapp", "pending", "screenshot") else name,
        "charm": piece_charms(name, str(data.get("charm") or "")),
        "notes": str(data.get("notes") or "").strip(),
        "colour": whole(data.get("colour"), KEEP["colour"]),
        "quantity": str(data.get("quantity") or "").strip()[:20],
        "caption": clean_caption(data.get("caption")),
        "extra_charms": whole(data.get("extra_charms"), KEEP["extra_charms"]),
        "buyer_name": clean_buyer_name(data.get("buyer_name")),
        "source": source,
        "channel": str(data.get("channel") or ""),
        "created_at": now_utc(),
        "customer_phone": (lambda v: v if is_bsuid(v) else re.sub(r"\D", "", v))(str(data.get("customer_phone") or "").strip()),
        "order_date": parse_order_date(data.get("order_date")),
        "confirmed_at": None,
    }


def order_args(d: Dict[str, Any]) -> tuple:
    return (
        d["id"], d["order_id"], d["product_name"], d["charm"], d["notes"],
        d["source"], d["channel"], d["created_at"], d["customer_phone"], d["order_date"], d["colour"], d["quantity"],
        d["caption"], d["extra_charms"], d["buyer_name"],
    )


INSERT_ORDER_SQL = f"INSERT INTO orders ({ORDER_COLUMNS}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)"


def order_base(order_id: str) -> str:
    return norm_id(re.sub(r"[_-]\d{1,2}$", "", (order_id or "").strip()))


ORDER_BASE_SQL = "regexp_replace(regexp_replace(regexp_replace(upper(order_id),'[_-][0-9]{1,2}$',''),'[^A-Z0-9]','','g'),'^OD(?=[0-9])','')"


async def save_buyer_name(customer: str, order_id: str, name: str) -> int:
    """Put the customer's name on every row of this order that has none yet. Returns how many were filled."""
    name = clean_buyer_name(name)
    if not name or len(order_base(order_id)) < 8:
        return 0
    res = await db().execute(f"UPDATE orders SET buyer_name=$3 WHERE customer_phone=$1 AND buyer_name='' AND {ORDER_BASE_SQL}=$2",
                             customer, order_base(order_id), name)
    return int(res.split()[-1])


async def insert_order(data: Dict[str, Any]) -> Dict[str, Any]:
    doc = build_order(data)
    if doc["customer_phone"] and not doc["buyer_name"] and len(order_base(doc["order_id"])) >= 8:  # another item of the same order
        doc["buyer_name"] = await db().fetchval(
            f"SELECT buyer_name FROM orders WHERE customer_phone=$1 AND buyer_name<>'' AND {ORDER_BASE_SQL}=$2 LIMIT 1",
            doc["customer_phone"], order_base(doc["order_id"])) or ""
    await db().execute(INSERT_ORDER_SQL, *order_args(doc))
    return {k: iso(v) for k, v in doc.items()}


async def load_all_orders() -> List[Dict[str, Any]]:
    rows = await db().fetch(f"SELECT {ORDER_SELECT} FROM orders ORDER BY created_at DESC")
    return [row_dict(r) for r in rows]


async def upsert_learning(kind: str, key: str, question: str, answer: str, example: str = "", times: int = 1,
                          replace: bool = False) -> None:
    """Add a suggestion, or update the same one found again (approved or ignored ones keep their status)."""
    await db().execute(
        """INSERT INTO bot_learning (id, kind, key, question, answer, example, times) VALUES ($1,$2,$3,$4,$5,$6,$7)
           ON CONFLICT (key) DO UPDATE SET
             answer = CASE WHEN bot_learning.status = 'new' OR $8 THEN EXCLUDED.answer ELSE bot_learning.answer END,
             question = CASE WHEN $8 THEN EXCLUDED.question ELSE bot_learning.question END,
             example = CASE WHEN EXCLUDED.example <> '' THEN EXCLUDED.example ELSE bot_learning.example END,
             times = CASE WHEN $8 THEN EXCLUDED.times ELSE bot_learning.times + EXCLUDED.times END,
             status = CASE WHEN $8 AND bot_learning.status = 'done' THEN 'new' ELSE bot_learning.status END,
             updated_at = now()""",
        str(uuid.uuid4()), kind, f"{kind}:{key}"[:400], question[:600], answer[:1200], example[:600], max(1, int(times)), replace)


async def settle_boxes(channel: str, customer: str, order_id: str, before: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Rule (owner, 31 Dec 2026): names for one box of pencils written in the chat, each with its number of pencils ("Asha - 5
    pencils, Ravi - 5 pencils"): the first name is the box's own, the others wait on the order for Rs 20 each. before: what a
    row held until now (id -> names). {"names": {row id: names}, "waiting": the names to pay for, "note": what to ask}."""
    out: Dict[str, Any] = {"names": {}, "waiting": "", "note": ""}
    for r in await db().fetch(f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 "
                              "ORDER BY created_at, id", channel, customer, order_id) if box_names.PIECES else []:
        size = box_names.pieces_in((order_names.items_of(dict(r)) or [""])[0])
        names = box_names.names_in(box_names.tidy_all(r["product_name"] or "", bool(size)))
        asked = box_names.names_in(r["extra_names"] or "")
        size = size or box_names.size_for(names) or box_names.size_for(asked)
        if not names or not size or not box_names.counted(names) and not box_names.counted(asked):
            continue  # names without a number: the label's quantity decides which are extra
        old = box_names.names_in((before or {}).get(r["id"], r["product_name"]) or "")
        kept, owed, fits = box_names.settle(names, box_names.boxes_for(names, size, r["quantity"] or ""), size, old, r["extra_paid"])
        full, wait = " | ".join(kept), " | ".join(owed)
        pens = [x if x.endswith(_PAID) or not (r["extra_paid"] and owed) else x + _PAID for x in pen_names(r["extra_pens"])]
        if (full, wait) != (r["product_name"], r["extra_names"]):
            await db().execute("UPDATE orders SET product_name=$2, extra_names=$3, extra_paid=$4, extra_pens=$5 WHERE id=$1",
                               r["id"], full, wait, r["extra_paid"] and not owed, " | ".join(pens))
        out["names"][r["id"]] = full
        out["waiting"] = " | ".join(filter(None, (out["waiting"], wait)))
        out["note"] = out["note"] or ("" if fits else box_names.numbers_note(size))
    return out


class ExtraCharmsIn(BaseModel):
    confirm: bool  # true: payment confirmed, the extra charms go on the label; false: drop them


@api.post("/orders/{oid}/extra-charms")
async def confirm_extra_charms(oid: str, payload: ExtraCharmsIn):
    """Staff checked the customer's Rs 20-per-charm payment screenshot: add the extra charms (or drop them)."""
    row = await db().fetchrow(f"SELECT {ORDER_SELECT} FROM orders WHERE id = $1", oid)
    if not row:
        raise HTTPException(404, "Order not found")
    if not row["extra_charms"] and not row["extra_names"] and not row["extra_pens"]:
        raise HTTPException(400, "This order has no extra names, charms or pens waiting for payment.")
    charm, name = row["charm"] or "", row["product_name"] or ""
    if payload.confirm:  # Rule (Master Prompt): the label then says "(paid for extra)"; the .txt lists them plainly
        parts, rest = [x.strip() for x in charm.split("|")], []
        for x in [x.strip() for x in row["extra_charms"].split(";") if x.strip()]:  # "Asha: 4; Ravi: 28": each on its own piece
            m = re.match(r"([^:]{1,40}):\s*(.+)$", x)
            spot = charm_spot(dict(row), m.group(1), "") if m else -1
            if spot >= 0:
                parts[spot] += f", {m.group(2)}{_PAID}"
            else:
                rest.append(x)
        charm = ", ".join(filter(None, (" | ".join(parts), "; ".join(rest) + _PAID if rest else "")))
    else:  # dropped: the order is made with the included names only
        drop = [x.strip() for x in row["extra_names"].split("|") if x.strip()]
        parts = order_names.piece_names(dict(row))
        size = box_names.size_for(parts)
        name, charm = drop_names(name, charm, drop)
        if size:  # the box's own name is on all the pencils that are left again
            name = " | ".join(box_names.dropped(parts, drop, size, row["quantity"] or ""))
        if one_line(row["caption"]) in drop:
            await db().execute("UPDATE orders SET caption='' WHERE id=$1", oid)
        # the same item's other rows (an earlier form) can hold the dropped name too
        tags = order_names.items_of(dict(row))
        for r in await db().fetch(
                "SELECT id, product_name, charm, notes, extra_names, extra_paid FROM orders WHERE order_id=$1 AND channel=$2 "
                "AND customer_phone=$3 AND id<>$4", row["order_id"], row["channel"], row["customer_phone"], oid) if drop else []:
            if order_names.items_of(dict(r)) != tags or r["extra_paid"]:
                continue
            left_name, left_charm = drop_names(r["product_name"] or "", r["charm"] or "", drop, True)
            if not left_name and r["product_name"]:
                await db().execute("DELETE FROM orders WHERE id=$1", r["id"])
            elif left_name != r["product_name"]:
                await db().execute("UPDATE orders SET product_name=$2, charm=$3 WHERE id=$1", r["id"], left_name, left_charm)
    paid_pens = " | ".join(x.removesuffix(_PAID) for x in pen_names(row["extra_pens"]) if x.endswith(_PAID))
    updated = await db().fetchrow(
        f"UPDATE orders SET charm = $2, product_name = $3, extra_charms = '', extra_names = '', extra_paid = $4, "
        f"extra_pens = $5 "  # paid pens stay on the label as "(paid for extra)", also when a later one is dropped
        f"WHERE id = $1 RETURNING {ORDER_SELECT}", oid, charm, name,
        payload.confirm or bool(paid_pens) or any(map(box_names.paid, order_names.piece_names({"product_name": name}))),
        " | ".join(x.removesuffix(_PAID) for x in pen_names(row["extra_pens"])) if payload.confirm else paid_pens)
    return row_dict(updated)


LABEL_ORDERS_S = 60  # the dashboard's label counts may be this old; a new label PDF shows straight away
_label_orders: Dict[str, Any] = {"at": 0.0, "rows": None, "version": 0}
_label_orders_lock = asyncio.Lock()


def labels_changed() -> None:
    _label_orders.update(rows=None, version=_label_orders["version"] + 1)


async def label_order_rows() -> List[Dict[str, Any]]:
    async with _label_orders_lock:
        if _label_orders["rows"] is None or time.monotonic() - _label_orders["at"] > LABEL_ORDERS_S:
            started = time.monotonic()
            version = _label_orders["version"]
            labels, orders = await asyncio.gather(
                uploaded_labels(),
                db().fetch("SELECT order_id, product_name, charm, channel, customer_phone FROM orders ORDER BY created_at DESC"))
            rows = await asyncio.to_thread(label_orders.build, labels, [dict(r) for r in orders])
            if version != _label_orders["version"]:
                return rows  # a label PDF finished meanwhile: the next look reads again
            _label_orders.update(at=started, rows=rows)
        return _label_orders["rows"]

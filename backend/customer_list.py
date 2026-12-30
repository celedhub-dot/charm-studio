"""The customer database: name, address and state from labels, phone from WhatsApp; Normal, Bulk or Suspicious.
The rules are in customers.py."""
import asyncio
import re
import time
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import catalogue as cat
import customers
import label_text
import label_orders
from core import db, log, now_utc
from logins import permitted
from order_ids import detect_ids, id_digits
from pieces import clean_buyer_name
from orders import labels_changed, load_all_orders
from all_labels import uploaded_labels


async def label_chats(pages: List[Dict[str, Any]]) -> None:
    """Set page["chat"] = {number, phone}: the chat of the label's order, or the chat where its Order ID was sent."""
    if not permitted("chats"):
        return
    owner = {p["page"]: p["matches"][0] for p in pages if p["matches"] and p["matches"][0].get("customer_phone")}
    rows = await db().fetch(
        "SELECT number_label, customer_phone FROM wa_contacts WHERE customer_phone = ANY($1::text[]) ORDER BY last_message_at DESC",
        list({o["customer_phone"] for o in owner.values()})) if owner else []
    by_phone: Dict[str, List[str]] = {}
    for r in rows:
        by_phone.setdefault(r["customer_phone"], []).append(r["number_label"])
    search: Dict[str, List[Dict[str, Any]]] = {}
    for p in pages:
        order = owner.get(p["page"])
        labels = by_phone.get(order["customer_phone"], []) if order else []
        if labels:
            p["chat"] = {"number": order["channel"] if order["channel"] in labels else labels[0], "phone": order["customer_phone"]}
            continue
        for d in p["detected_ids"]:
            digits = id_digits(re.sub(r"[_-]\d{1,2}$", "", d.strip()))
            if len(digits) >= 12:
                search.setdefault(digits, []).append(p)
    if not search:
        return
    found = await db().fetch(
        "SELECT number_label, customer_phone, concat(body, ' ', ai_note) AS said FROM wa_messages "
        "WHERE (body LIKE ANY($1::text[]) OR ai_note LIKE ANY($1::text[])) AND customer_phone NOT LIKE 'g-%' "
        "ORDER BY (direction = 'in') DESC, created_at DESC", [f"%{d}%" for d in search])
    for digits, waiting in search.items():
        hit = next((r for r in found if digits in r["said"]), None)
        for p in waiting if hit else []:
            p.setdefault("chat", {"number": hit["number_label"], "phone": hit["customer_phone"]})


def label_customer(text: str, title: str, qty: int, hit: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The customer printed on one label page, with what was ordered."""
    ids = detect_ids(text)
    addr = customers.label_address(text)
    sku, market, _ = label_text.label_sku(text)
    product = cat.product_text(hit) if hit else (title or "")
    return {"order_id": ids[0] if ids else "", "marketplace": market, "buyer_name": clean_buyer_name(addr["name"]) or addr["name"],
            "address": addr["address"], "city": addr["city"], "state": addr["state"], "pincode": addr["pincode"],
            "sku": sku, "product": (title or product)[:300], "qty": max(1, int(qty or 1)),
            "payment": label_orders.payment_of(text), "shop": label_orders.shop_of(text),
            "needs_custom": customers.label_needs(product, cat.items_in, cat.needs_for)}


async def save_label_customers(rows: List[Dict[str, Any]], batch: str) -> int:
    args = [(r["order_id"].strip().upper().replace("-", "_"), r["order_id"], r.get("marketplace") or "", r["buyer_name"],
             r.get("address") or "", r.get("city") or "", r.get("state") or "", r.get("pincode") or "", r.get("sku") or "",
             r.get("product") or "", r.get("qty") or 1, r.get("needs_custom"), batch, r.get("payment") or "", r.get("shop") or "")
            for r in rows if r.get("order_id") and r.get("buyer_name")]
    if args:  # one round trip for the whole upload
        await db().executemany(
            "INSERT INTO label_customers (order_key, order_id, marketplace, buyer_name, address, city, state, pincode, sku, product, "
            "qty, needs_custom, batch, payment, shop) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15) ON CONFLICT (order_key) DO UPDATE SET "
            "buyer_name=EXCLUDED.buyer_name, address=CASE WHEN EXCLUDED.address<>'' THEN EXCLUDED.address ELSE label_customers.address END, "
            "city=EXCLUDED.city, state=EXCLUDED.state, pincode=EXCLUDED.pincode, sku=EXCLUDED.sku, product=EXCLUDED.product, qty=EXCLUDED.qty, "
            "needs_custom=COALESCE(EXCLUDED.needs_custom, label_customers.needs_custom), "
            "payment=COALESCE(NULLIF(EXCLUDED.payment, ''), label_customers.payment), "
            "shop=COALESCE(NULLIF(EXCLUDED.shop, ''), label_customers.shop), last_seen=now()", args)
        labels_changed()
    return len(args)


async def note_label_facts(facts: List[Tuple[str, str, str]]) -> None:
    """Labels made before 26 Dec 2026 have no COD / Prepaid saved: opening their PDF in Label Studio fills it in. Only what is
    empty is written, and never stops the upload."""
    facts = [(i.strip().upper().replace("-", "_"), p, s) for i, p, s in facts if i and (p or s)]
    if not facts:
        return
    try:
        res = await db().execute(
            "UPDATE label_customers l SET payment=COALESCE(NULLIF(l.payment, ''), f.p), shop=COALESCE(NULLIF(l.shop, ''), f.s) "
            "FROM unnest($1::text[], $2::text[], $3::text[]) AS f(k, p, s) "
            "WHERE l.order_key = f.k AND ((l.payment = '' AND f.p <> '') OR (l.shop = '' AND f.s <> ''))", *(list(x) for x in zip(*facts)))
        if res != "UPDATE 0":
            labels_changed()
    except Exception:  # noqa: BLE001
        log.exception("Saving COD / Prepaid of the labels failed")


async def note_label_details(order_ids) -> None:
    if not order_ids:
        return
    try:
        await db().execute("UPDATE label_customers SET has_details = true WHERE order_key = ANY($1::text[]) AND NOT has_details",
                           [i.strip().upper().replace("-", "_") for i in order_ids])
        labels_changed()
    except Exception:  # noqa: BLE001
        log.exception("Marking the labels with details failed")


async def record_label_customers(rows: List[Dict[str, Any]], filename: str) -> List[str]:
    """Rule: every downloaded label's customer goes into the customer database; returns, per label, the red line
    for a suspicious customer ('' for everyone else). Never stops the label download."""
    try:
        await save_label_customers(rows, f"{filename[:80]}|{uuid.uuid4().hex[:8]}")
        people = await customer_list()
        return [customers.label_warning(customers.match_on_label(people, r.get("buyer_name"), r.get("address"))) for r in rows]
    except Exception:  # noqa: BLE001
        log.exception("Recording label customers failed")
        return [""] * len(rows)


CUSTOMER_LIST_S = 120  # the page may show a list this old; label downloads and the Excel file always build a new one
_customers: Dict[str, Any] = {"at": 0.0, "people": None}
_customers_lock = asyncio.Lock()


async def shown_customers() -> List[Dict[str, Any]]:
    """For the Customer Database page: every order and label is read once per 2 minutes, not once per typed letter."""
    async with _customers_lock:
        if _customers["people"] is None or time.monotonic() - _customers["at"] > CUSTOMER_LIST_S:
            await customer_list()
        return _customers["people"]


_bulk: Dict[str, Any] = {"at": 0.0, "chats": {}, "said": set(), "since": None}
_bulk_lock = asyncio.Lock()


async def bulk_chats() -> Dict[Tuple[str, str], str]:
    """Owner's rule (25 Dec 2026): the chats that count as bulk and why, by (number, customer): 5 pieces or more over all
    the chat's orders, on any days, or the customer writes about a bulk order. Read once per 2 minutes; the messages
    already looked through are not read again."""
    async with _bulk_lock:
        if _bulk["at"] and time.monotonic() - _bulk["at"] < CUSTOMER_LIST_S:
            return _bulk["chats"]
        try:
            since, now = _bulk["since"], now_utc()
            orders, messages = await asyncio.gather(
                db().fetch(
                    "SELECT channel, customer_phone, sum(n)::int AS pieces FROM (SELECT channel, customer_phone, order_id, max(greatest("
                    "coalesce(substring(quantity from '[0-9]{1,3}')::int, 1), "  # no quantity: one, or one per name of a bulk order
                    "CASE WHEN product_name LIKE '%:%' THEN 1 ELSE length(product_name) - length(replace(product_name, '|', '')) + 1 END "
                    "* (length(product_name) - length(replace(product_name, '|', '')) + 1 >= $1)::int)) AS n FROM orders "
                    "WHERE customer_phone <> '' AND source NOT IN ('screenshot','pending') AND order_id NOT LIKE 'wa-%' "
                    "GROUP BY 1, 2, 3) o GROUP BY 1, 2 HAVING sum(n) >= $1", customers.BULK_FROM),
                db().fetch(
                    "SELECT m.number_label, m.customer_phone, m.body FROM wa_messages m WHERE m.direction='in' "
                    "AND ($1::timestamptz IS NULL OR m.created_at > $1) AND m.customer_phone NOT LIKE 'g-%' "
                    "AND m.body ~* '(bulk|wholesale|corporate|thok|थोक|बल्क|[0-9] *(pc|piece|unit|nos))' "
                    "AND NOT EXISTS (SELECT 1 FROM saved_contacts s WHERE s.phone = m.customer_phone)", since))
            _bulk["said"] |= {(m["number_label"], m["customer_phone"]) for m in messages if customers.said_bulk(m["body"])}
            chats = {k: "The customer wrote about a bulk order" for k in _bulk["said"]}
            chats.update({(o["channel"], o["customer_phone"]): f"{o['pieces']} pieces ordered in this chat" for o in orders})
            _bulk.update(at=time.monotonic(), chats=chats, since=now - timedelta(hours=1))
        except Exception:  # noqa: BLE001  (chats and orders still open, with the marks of the last time)
            log.exception("Could not work out the bulk chats")
            _bulk["at"] = time.monotonic()
        return _bulk["chats"]


async def customer_list() -> List[Dict[str, Any]]:
    started = time.monotonic()
    bulk, labels, returns, orders, contacts = await asyncio.gather(bulk_chats(),   # at the same time: the database is far away
        uploaded_labels(), db().fetch("SELECT order_id, kind FROM customer_returns"), load_all_orders(),
        db().fetch("SELECT DISTINCT ON (customer_phone) customer_phone, name FROM wa_contacts WHERE name <> '' "
                   "ORDER BY customer_phone, last_message_at DESC"))
    labels = [r for r in labels if r["buyer_name"]]  # a label nobody could read is an order on the Dashboard, not a customer
    returns = [{"order_id": r["order_id"], "kind": r["kind"]} for r in returns]
    names = {r["customer_phone"]: r["name"] for r in contacts}
    for o in orders:  # a WhatsApp-only customer's name: the label name they gave, else their WhatsApp name
        if not o.get("buyer_name") and o.get("customer_phone"):
            o["buyer_name"] = names.get(o["customer_phone"], "")
    people = await asyncio.to_thread(customers.build, labels, orders, returns, [phone for _, phone in bulk])
    _customers.update(at=started, people=people)
    return people

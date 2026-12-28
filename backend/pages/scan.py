"""Scan to Chat (owner, 28 Dec 2026): scan the barcode of a label, and the chat of its order opens.
The team shares the list of scanned labels; each leaves it 24 hours after its last scan."""
import re
from typing import Any, Dict, List

from fastapi import HTTPException
from pydantic import BaseModel, Field

from core import db
from logins import api
from customer_list import label_chats
from label_record import label_details, load_photos, orders_of


SCAN_HOURS = 24


class ScanIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=500)


async def scanned_labels(code: str = "") -> List[Dict[str, Any]]:
    await load_photos()
    rows = await db().fetch(
        "SELECT s.code AS scanned, s.scanned_at, s.number_label, s.customer_phone, r.*, c.name AS chat_name, c.last_preview, c.last_message_at, "
        "c.unread, c.customer_phone AS has_chat FROM label_scans s "
        "LEFT JOIN LATERAL (SELECT * FROM label_record l WHERE l.order_key = s.order_key OR (s.order_key = '' AND l.code = s.code) "
        "ORDER BY (l.code = s.code) DESC, l.last_seen DESC LIMIT 1) r ON true "
        "LEFT JOIN wa_contacts c ON c.number_label = s.number_label AND c.customer_phone = s.customer_phone "
        "WHERE s.scanned_at > now() - make_interval(hours => $1) AND ($2 = '' OR s.code = $2) ORDER BY s.scanned_at DESC LIMIT 500", SCAN_HOURS, code)
    labels = iter(await label_details([r for r in rows if r["order_key"] is not None]))
    return [{"scanned": r["scanned"], "at": r["scanned_at"].isoformat(),
             "label": {k: v for k, v in next(labels).items() if k not in ("address", "city", "state", "pincode", "file")} if r["order_key"] is not None else None,
             "chat": {"number": r["number_label"], "phone": r["customer_phone"], "name": r["chat_name"], "preview": r["last_preview"],
                      "at": r["last_message_at"].isoformat(), "unread": r["unread"]} if r["has_chat"] else None} for r in rows]


@api.get("/label-scans")
async def label_scans():
    return {"scans": await scanned_labels(), "hours": SCAN_HOURS}


@api.post("/label-scans")
async def scan_label(body: ScanIn):
    """What the scanner read: the courier's barcode number, or an order ID (also inside a longer text of a square code)."""
    text = " ".join(body.code.upper().split())
    if not text:
        raise HTTPException(400, "Nothing was scanned.")
    parts = list(dict.fromkeys([text, text.replace(" ", ""), *re.findall(r"[A-Z0-9_-]{8,}", text)]))[:20]
    rows = await db().fetch("SELECT * FROM label_record WHERE code = ANY($1::text[]) OR order_key = ANY($2::text[]) "
                            "OR regexp_replace(order_key, '_\\d{1,2}$', '') = ANY($2::text[]) ORDER BY (code = ANY($1::text[])) DESC, last_seen DESC LIMIT 10",
                            parts, [p.replace("-", "_") for p in parts])
    label, chat = rows[0] if rows else None, None
    if rows:  # one parcel can hold several orders: the first with a chat opens
        saved = await orders_of(r["order_id"] for r in rows)
        orders = [saved.find(r["order_id"], r["channel"]) if r["order_id"] else None for r in rows]
        spots = [{"page": i, "matches": [o] if o else [], "detected_ids": [r["order_id"]]} for i, (r, o) in enumerate(zip(rows, orders))]
        await label_chats(spots)
        at = next((i for i, s in enumerate(spots) if s.get("chat")), None)
        if at is not None:
            label, chat = rows[at], spots[at]["chat"]
    code = (label["code"] or label["order_key"]) if label else text[:200]
    await db().execute("DELETE FROM label_scans WHERE scanned_at <= now() - make_interval(hours => $1)", SCAN_HOURS)
    await db().execute("INSERT INTO label_scans (code, order_key, number_label, customer_phone) VALUES ($1, $2, $3, $4) ON CONFLICT (code) DO UPDATE "
                       "SET order_key = EXCLUDED.order_key, number_label = EXCLUDED.number_label, customer_phone = EXCLUDED.customer_phone, scanned_at = now()",
                       code, label["order_key"] if label else "", chat["number"] if chat else "", chat["phone"] if chat else "")
    return (await scanned_labels(code))[0]


@api.delete("/label-scans")
async def remove_label_scan(code: str):
    """Takes one label off the list. The label and the chat stay."""
    await db().execute("DELETE FROM label_scans WHERE code = $1", code)
    return {"ok": True}

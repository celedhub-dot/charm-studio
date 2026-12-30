"""The Label Record page, and the connection to the CELED Business OS."""
import asyncio
import base64
import csv
import io
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Tuple

import httpx
from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

import label_full
import label_sync
from core import breathe, db, now_utc, save_setting, secret_box
from logins import api
from order_ids import shop_today
from os_exchange import exchange, exchange_state
from orders import label_order_rows
from business_os import _label_sync_wake, business_os, queue_labels, recorded_labels
from label_record import (
    PHOTO_ROOM, _photo_bytes, _photo_turns, _photos, fresh_photos, in_background, label_details, label_filter,
    load_photos, picture_kind, shared_by, small_photo, take_codes, take_new_skus, take_packets, take_photos,
)


class ShareIn(BaseModel):
    photos: Dict[str, str] = Field(default_factory=dict, max_length=30000)
    skus: List[Tuple[str, str, str]] = Field(default_factory=list, max_length=20000)
    codes: List[Tuple[str, str]] = Field(default_factory=list, max_length=20000)
    packets: List[Tuple[str, str, str, str]] = Field(default_factory=list, max_length=20000)  # code, kind, marketplace, day


@api.post("/business-os/share")
async def share_from_business_os(body: ShareIn):
    """The Business OS on the owner's PC sends its SKUs and photo names here, without the online app in between.
    The answer says which pictures and which orders' barcode numbers are still missing."""
    if body.photos:
        await take_photos(body.photos)
    await take_new_skus(body.skus)
    await take_codes(body.codes)
    await take_packets(body.packets)
    await shared_by("pc")
    await load_photos()
    have = {r["name"] for r in await db().fetch("SELECT name FROM product_photo_files")}
    return {"photos": sorted(_photos["files"] - have),
            "orders": [r["order_id"] for r in await db().fetch("SELECT order_id FROM label_record WHERE code = '' AND order_id <> '' ORDER BY last_seen DESC LIMIT 20000")]}


class SharedPhotosIn(BaseModel):
    files: Dict[str, str] = Field(..., max_length=60)  # name -> the picture in base64


@api.post("/business-os/photos")
async def photos_from_business_os(body: SharedPhotosIn):
    await load_photos()
    saved = 0
    for name, text in body.files.items():
        if name not in _photos["files"] or len(text) > 12_000_000:
            continue
        try:
            data = base64.b64decode(text, validate=True)
        except ValueError:
            continue
        data = await asyncio.to_thread(small_photo, data)
        await breathe()
        if picture_kind(data) and len(data) <= 1_500_000:
            await db().execute("INSERT INTO product_photo_files (name, data) VALUES ($1, $2) ON CONFLICT (name) DO UPDATE SET data = EXCLUDED.data", name, data)
            _photo_bytes.pop(name, None)
            saved += 1
    return {"saved": saved}


@api.post("/business-os/look")
async def look_at_business_os():
    """The Business OS calls this after it has read new data, so that its new SKUs and photos come over at once."""
    in_background(fresh_photos(now=True))
    return {"ok": True}


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if seconds else ""


@api.get("/business-os/sync")
async def business_os_sync():
    """Products & SKUs: when labels, packet scans and SKU items last went to the Business OS, when its own last came, and what holds any of it up."""
    await load_photos()
    out = await db().fetchrow("SELECT max(done_at) AS sent, count(*) FILTER (WHERE done_at IS NULL) AS waiting, "
                              "(array_agg(error ORDER BY created_at DESC) FILTER (WHERE done_at IS NULL AND error <> ''))[1] AS error FROM label_outbox")
    took = await db().fetchval("SELECT value FROM app_settings WHERE key = 'business_os_took'") or {}
    both = await exchange_state()
    return {"scans_sent": both["sent"], "scans_took": both["took"], "scans_waiting": await db().fetchval("SELECT count(*) FROM packet_changes"),
            "scans_refused": both["refused"], "items_sent": both["items"], "both_error": both["error"],
            "connected": bool(await business_os()), "sent": out["sent"].isoformat() if out["sent"] else "", "waiting": out["waiting"], "send_error": out["error"] or "",
            "took": took.get("at", ""), "took_from": took.get("by", ""), "online": _photos["online"], "error": _photos["error"],
            "asked": _iso(_photos["asked"]), "next": _iso(_photos["next"])}


@api.post("/business-os/sync")
async def sync_business_os_now():
    """The Sync now button: sends what is waiting, asks for new SKUs (at most once a minute), and exchanges the packet scans and SKU items."""
    if not await business_os():
        raise HTTPException(400, "The Business OS isn't connected. Open Labels there and press Connect Label Studio.")
    await db().execute("UPDATE label_outbox SET next_at = now() WHERE done_at IS NULL AND next_at > now() AND error <> ''")
    _label_sync_wake.set()
    await load_photos()
    await fresh_photos(now=True, gap=60)
    await exchange(now=True)
    return await business_os_sync()


@api.get("/catalogue/photo/{name}")
async def product_photo(name: str):
    """One product photo of the Business OS: the copy kept here, else asked for once. Its name changes with the picture, so browsers may keep it."""
    await load_photos()
    if name not in _photos["files"]:
        raise HTTPException(404, "No such photo.")
    data = _photo_bytes.get(name)
    if data is None:
        data = await db().fetchval("SELECT data FROM product_photo_files WHERE name = $1", name)
    if data is None:
        link = await business_os() if _photos["online"] else None
        if not link:
            raise HTTPException(404, "This photo hasn't come from the Business OS yet.")
        try:
            async with _photo_turns, httpx.AsyncClient(timeout=20) as client:
                r = await client.get(f"{link['url']}/photo/{name}", headers={"Authorization": f"Bearer {link['key']}"})
        except httpx.HTTPError:
            raise HTTPException(503, "The Business OS doesn't answer.") from None
        if r.status_code != 200 or len(r.content) > 5_000_000:
            raise HTTPException(404, "No such photo.")
        data = await asyncio.to_thread(small_photo, r.content)
        await breathe()
        await db().execute("INSERT INTO product_photo_files (name, data) VALUES ($1, $2) ON CONFLICT DO NOTHING", name, data)
    _photo_bytes[name] = data
    while len(_photo_bytes) > 1 and sum(map(len, _photo_bytes.values())) > PHOTO_ROOM:
        _photo_bytes.popitem(last=False)
    return Response(content=data, media_type=picture_kind(data) or "application/octet-stream", headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@api.get("/label-record")
async def label_record(q: str = "", sku: str = "", channel: Literal["", "flipkart", "meesho", "amazon"] = "", shop: Literal["", "celed", "meestuffs"] = "",
                       pay: Literal["", "cod", "prepaid"] = "", start: str = "", end: str = "", limit: int = 50, offset: int = 0):
    """Database > Label database, and Products & SKUs: the uploaded labels of one SKU, or all of them, newest first, with
    barcode number, order ID, customisation and customer. start and end: the days they were uploaded."""
    await load_photos()
    where, args = label_filter(q, sku, channel, shop, pay, start, end)
    found = await db().fetchval("SELECT count(*) FROM label_record" + where, *args)
    rows = await db().fetch(f"SELECT * FROM label_record{where} ORDER BY first_seen DESC, order_key, code LIMIT {max(1, min(limit, 100))} OFFSET {max(0, offset)}", *args)
    count = await db().fetchrow("SELECT count(*) AS total, count(*) FILTER (WHERE code = '') AS nocode, count(*) FILTER (WHERE "
                                "(first_seen AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date) AS today FROM label_record")
    return {"labels": await label_details(rows), "found": found, "total": count["total"], "nocode": count["nocode"], "today": count["today"],
            "connected": bool(await business_os())}


@api.get("/label-record/full")
async def label_everything(key: str, code: str = ""):
    """All that is on one label: every code, every detail, its whole text, and the picture of a label without text."""
    row = await db().fetchrow("SELECT f.* FROM label_record r LEFT JOIN label_full f USING (order_key, code) WHERE r.order_key = $1 AND r.code = $2", key, code)
    if not row:
        raise HTTPException(404, "This label is no longer in the Label database.")
    if row["body"] is None:
        return {"saved": False, "codes": [code] if code else [], "details": {}, "text": "", "picture": ""}
    return {"saved": True, "codes": row["said"] or ([code] if code else []), "details": label_full.details(row["body"], row["said"]), "text": row["body"],
            "picture": "data:image/png;base64," + base64.b64encode(row["picture"]).decode() if row["picture"] else ""}


LABEL_CSV = [("code", "Barcode number"), ("order_id", "Order ID"), ("order_day", "Order date"), ("channel", "Platform"), ("shop", "Shop"),
             ("pay", "Payment"), ("sku", "SKU"), ("title", "Product"), ("qty", "Quantity"), ("custom", "Customisation"), ("buyer", "Customer name"),
             ("address", "Address"), ("city", "City"), ("state", "State"), ("pincode", "Pincode"), ("day", "Label uploaded on"), ("file", "PDF file")]
LABEL_WORDS = {"flipkart": "Flipkart", "meesho": "Meesho", "amazon": "Amazon", "celed": "CELED HUB", "meestuffs": "Meestuffs", "cod": "COD", "prepaid": "Prepaid"}


def csv_cell(value: Any) -> str:
    """Excel keeps a long number whole (not 1.23E+15), and never runs a customer's text as a formula."""
    text = str(value if value is not None else "")
    if re.fullmatch(r"\d{12,}", text):
        return f'="{text}"'
    return "'" + text if re.match(r"\s*[=+\-@]", text) else text


@api.get("/label-record/export.csv")
async def export_label_record(q: str = "", channel: Literal["", "flipkart", "meesho", "amazon"] = "", shop: Literal["", "celed", "meestuffs"] = "",
                              pay: Literal["", "cod", "prepaid"] = "", start: str = "", end: str = ""):
    """The labels that the filters show, all pages, as a CSV file."""
    await load_photos()
    where, args = label_filter(q, "", channel, shop, pay, start, end)
    labels = await label_details(await db().fetch(f"SELECT * FROM label_record{where} ORDER BY first_seen DESC, order_key, code", *args))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([*(name for _, name in LABEL_CSV), *label_full.DETAILS, "All barcodes and square codes"])
    for at in range(0, len(labels), 500):  # the texts are read a part at a time: together they are too much for this small server
        part = labels[at: at + 500]
        full = {(f["order_key"], f["code"]): f for f in await db().fetch(
            "SELECT f.order_key, f.code, f.said, f.body FROM label_full f JOIN unnest($1::text[], $2::text[]) AS w(k, c) ON f.order_key = w.k AND f.code = w.c",
            [r["key"] for r in part], [r["code"] for r in part])}
        for r in part:
            f = full.get((r["key"], r["code"]))
            more = label_full.details(f["body"], f["said"]) if f else {}
            writer.writerow([*(csv_cell(LABEL_WORDS.get(r[k], r[k]) if k in ("channel", "shop", "pay") else r[k]) for k, _ in LABEL_CSV),
                             *(csv_cell(more.get(k, "")) for k in label_full.DETAILS), csv_cell("  ".join(f["said"]) if f else r["code"])])
        await breathe()
    return Response(content=buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="label-database-{shop_today().isoformat()}.csv"'})


class BusinessOsIn(BaseModel):
    url: str = Field("", max_length=200)
    key: str = Field("", max_length=200)
    history: bool = False


@api.post("/business-os")
async def connect_business_os(body: BusinessOsIn):
    """The Business OS calls this with the owner's login when "Connect Label Studio" is pressed there. Empty = disconnect."""
    if not body.url:
        await save_setting("business_os", {})
        await db().execute("DELETE FROM label_outbox WHERE done_at IS NULL")
        return {"ok": True}
    url = body.url.strip().rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?|http://(localhost|127\.0\.0\.1):\d+", url) or not body.key.startswith("label_"):
        raise HTTPException(400, "This is not the address of a Business OS.")
    start = {"next": 0.0, "online": False, "error": "", "asked": 0.0}
    await save_setting("business_os_next", start)
    _photos.update(start)
    await save_setting("business_os", {"url": url, "key_enc": secret_box.encrypt(body.key), "at": now_utc().isoformat()})
    if body.history:  # labels made before: their details only, because the PDFs weren't kept
        old = [{"page": 0, "order_id": "" if r["code"] else r["order_id"], "code": r["code"], "channel": label_sync.market_of(r["market"], r["order_id"]), "sku": r["sku"],
                "title": r["product"], "qty": r["qty"], "shop": r["shop"], "pay": r["payment"], "buyer": r["buyer"], "address": r["address"],
                "city": r["city"], "state": r["state"], "pincode": r["pincode"], "custom": label_sync.custom_text([r["order"]] if r["order"] else []),
                "at": r["at"].isoformat() if r["at"] else None} for r in await label_order_rows()]
        for rows in (old, await recorded_labels()):
            for part in label_sync.chunks(rows):
                await queue_labels("history", part, "Labels from before")
    await db().execute("UPDATE label_outbox SET next_at = now() WHERE done_at IS NULL")
    _label_sync_wake.set()
    return {"ok": True}

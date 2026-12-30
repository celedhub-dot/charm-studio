"""Label Record: every uploaded label with its barcode number, and the product photos of the Business OS."""
import asyncio
import re
import time
from collections import OrderedDict
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
import pymupdf as fitz
from fastapi import HTTPException

import label_full
import label_orders
import label_sync
from core import db, log, now_utc, save_setting
from customer_list import _customers
from order_ids import id_digits, shop_today
from orders import labels_changed
from products import SKU_KEY, list_label_skus, sku_key
from business_os import business_os


def record_key(row: Dict[str, Any]) -> str:
    return row["order_id"].strip().upper().replace("-", "_") or (f"code:{row['code']}" if row.get("code") else f"page:{row.get('mark') or ''}")


async def record_labels(rows: List[Dict[str, Any]], filename: str, full: Iterable[Dict[str, Any]] = ()) -> None:
    """One row for each order and barcode number, and with it all that is on the label (full, one for each row). A label from
    before, saved without its number, is completed. A problem here never stops Label Studio."""
    try:
        args = [(record_key(r), r.get("code") or "", r["order_id"], r.get("channel") or "", r.get("shop") or "", r.get("pay") or "", r.get("sku") or "",
                 r.get("asin") or "", r.get("title") or "", int(r.get("qty") or 1), r.get("buyer") or "", r.get("address") or "", r.get("city") or "",
                 r.get("state") or "", r.get("pincode") or "", r.get("custom") or "",
                 date.fromisoformat(r["order_day"]) if r.get("order_day") else None, filename[:200]) for r in rows]
        if not args:
            return
        async with db().acquire() as conn, conn.transaction():
            await conn.executemany(
                "UPDATE label_record SET code = $2 WHERE order_key = $1 AND code = '' AND $2 <> '' "
                "AND NOT EXISTS (SELECT 1 FROM label_record x WHERE x.order_key = $1 AND x.code = $2)", [a[:2] for a in args])
            keep = ", ".join(f"{c} = COALESCE(NULLIF(EXCLUDED.{c}, ''), label_record.{c})" for c in (
                "channel", "shop", "pay", "sku", "asin", "title", "buyer", "address", "city", "state", "pincode", "custom", "file"))
            await conn.executemany(
                "INSERT INTO label_record (order_key, code, order_id, channel, shop, pay, sku, asin, title, qty, buyer, address, city, state, "
                "pincode, custom, order_day, file) SELECT $1::text,$2::text,$3::text,$4::text,$5::text,$6::text,$7::text,$8::text,$9::text,$10::int,"
                "$11::text,$12::text,$13::text,$14::text,$15::text,$16::text,$17::date,$18::text "
                "WHERE $2::text <> '' OR NOT EXISTS (SELECT 1 FROM label_record x WHERE x.order_key = $1::text AND x.code <> '') "
                f"ON CONFLICT (order_key, code) DO UPDATE SET {keep}, qty = EXCLUDED.qty, "
                "order_day = COALESCE(EXCLUDED.order_day, label_record.order_day), last_seen = now()", args)
            await conn.executemany(
                "INSERT INTO label_full (order_key, code, codes, said, body, picture) SELECT $1::text, $2::text, $3::text[], $4::text[], $5::text, $6::bytea "
                "WHERE EXISTS (SELECT 1 FROM label_record WHERE order_key = $1::text AND code = $2::text) ON CONFLICT (order_key, code) DO UPDATE "
                "SET codes = EXCLUDED.codes, said = EXCLUDED.said, body = EXCLUDED.body, picture = EXCLUDED.picture, saved_at = now()",
                [(*a[:2], f["codes"], f["said"], f["body"], f["picture"]) for a, f in zip(args, full)])
        labels_changed()  # the Dashboard and the Database page show them at once
        _customers["people"] = None
        await list_label_skus()
    except Exception:  # noqa: BLE001
        log.exception("Recording the labels failed")


async def record_printed(rows: List[Dict[str, Any]]) -> None:
    """The names and charms as they were printed."""
    try:
        if rows:
            await db().executemany("UPDATE label_record SET custom = $2 WHERE order_key = $1", [(record_key(r), r["custom"]) for r in rows])
    except Exception:  # noqa: BLE001
        log.exception("Recording the printed names failed")


SHARE_S = 3 * 3600  # the online Business OS is asked for its SKUs, photos and barcode numbers this often; after a sleep of this server, at once
SHARE_RETRY_S = 3600  # after a try that failed
SHARE_LOOK_S = 60  # how often the worker looks whether its time has come
PHOTO_NAME = re.compile(r"[0-9a-f]{24}\.[a-z]{3,4}")
PHOTO_ROOM = 6_000_000  # bytes of pictures kept in memory: browsers keep them too
_photos: Dict[str, Any] = {"next": 0.0, "online": False, "error": "", "asked": 0.0, "map": None, "near": {}, "files": set()}
_photos_lock = asyncio.Lock()
_photo_bytes: "OrderedDict[str, bytes]" = OrderedDict()
_photo_turns = asyncio.Semaphore(6)


def _plain_sku(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def set_photos(photos: Dict[str, str]) -> None:
    near: Dict[str, Optional[str]] = {}
    for sku, f in photos.items():
        k = _plain_sku(sku)
        near[k] = f if near.get(k, f) == f else None  # two pictures for one spelling: none is shown
    _photos.update(map=photos, near=near, files=set(photos.values()))


def photo_of(*names: str) -> str:
    """The Business OS's photo of a product, by SKU or by its marketplace number; '' when it has none."""
    for n in names:
        f = (_photos["map"] or {}).get((n or "").strip().lower()) or (_photos["near"].get(_plain_sku(n)) if _plain_sku(n) else None)
        if f:
            return f
    return ""


async def load_photos() -> None:
    if _photos["map"] is None:
        saved = {r["key"]: r["value"] for r in await db().fetch("SELECT key, value FROM app_settings WHERE key IN ('product_photos', 'business_os_next')")}
        set_photos(saved.get("product_photos") or {})
        state = saved.get("business_os_next") or {}
        _photos.update(state if "asked" in state else {})  # saved before 29 Dec 2026: it could put the next question off for a day


class NotShared(Exception):
    pass


def why_not_shared(r: httpx.Response) -> str:
    """An older version of the online Business OS doesn't know the question and answers it like a visitor's: "Please sign in"."""
    if r.status_code == 401 and "key" in r.text.lower():
        return "The online CELED OS no longer accepts this connection. Connect Label Studio again there."
    if r.status_code in (401, 404):
        return "The online CELED OS is an older version that doesn't know all of this yet. Its newest version has to be put online."
    return f"The online CELED OS answered with error {r.status_code}."


async def shared_by(who: str) -> None:
    """When SKUs and photos last came over: 'pc' (the Business OS on the owner's PC) or 'online'."""
    await save_setting("business_os_took", {"at": now_utc().isoformat(), "by": who})


async def fresh_photos(now: bool = False, gap: float = 0) -> None:
    """What the online Business OS knows about SKUs. Each question costs it hosting credits, so it is asked every few hours: it says
    itself when it has read something new (now=True), and the time of the next question outlives a restart of this server.
    gap: seconds that must have passed since the last answer."""
    await load_photos()
    if not now and time.time() < _photos["next"]:
        return
    async with _photos_lock:
        if (not now and time.time() < _photos["next"]) or time.time() - _photos["asked"] < gap:
            return
        link = await business_os()
        if not link:
            return
        error = ""
        try:
            async with httpx.AsyncClient(timeout=55) as client:
                r = await client.get(f"{link['url']}/api/labelshare", headers={"Authorization": f"Bearer {link['key']}"})
            if r.status_code != 200:
                raise NotShared(why_not_shared(r))
            got = r.json()
            await take_photos(got["photos"])
            await take_new_skus(got.get("skus") or [])
            await take_codes([(o, c) for _, o, c in got.get("codes") or []])
            await take_packets(got.get("packets") or [])
            await shared_by("online")
        except Exception as exc:  # noqa: BLE001
            error = str(exc) if isinstance(exc, NotShared) else "The online CELED OS didn't answer."
            log.warning("SKUs and photos not read from the Business OS: %s", str(exc)[:200] or type(exc).__name__)
        state = {"next": time.time() + (SHARE_RETRY_S if error else SHARE_S), "online": not error, "error": error, "asked": time.time()}
        _photos.update(state)
        await save_setting("business_os_next", state)


async def take_photos(photos: Dict[str, Any]) -> None:
    """The photo of each SKU. The app on the PC and the online app both tell it, so what only one of them knows stays."""
    await load_photos()
    new = {**_photos["map"], **{str(k): str(v) for k, v in photos.items() if PHOTO_NAME.fullmatch(str(v))}}
    if new != _photos["map"]:
        await save_setting("product_photos", new)
        set_photos(new)
        await db().execute("DELETE FROM product_photo_files WHERE name <> ALL($1::text[])", list(_photos["files"]))


async def take_codes(codes: List[Tuple[Any, Any]]) -> None:
    """Barcode numbers of labels that were uploaded before these were kept."""
    known = {str(o).upper().replace("-", "_"): str(c).upper()[:40] for o, c in codes if o and c}
    if known:
        await db().execute(
            "UPDATE label_record l SET code = f.c FROM unnest($1::text[], $2::text[]) AS f(k, c) WHERE l.order_key = f.k AND l.code = '' "
            "AND NOT EXISTS (SELECT 1 FROM label_record x WHERE x.order_key = f.k AND x.code <> '')", list(known), list(known.values()))


def picture_kind(data: bytes) -> str:
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"\x89PNG":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/gif" if data[:3] == b"GIF" else ""


def small_photo(data: bytes) -> bytes:
    """At most 480 pixels wide and high: enough for the list and its large view. A kind of picture that can't be read here stays as it is.
    Drawn as a page: the library's own way to scale a picture, Pixmap(pix, w, h), never gives its memory back."""
    try:
        with fitz.open(stream=data) as doc:
            page, pix = doc[0], fitz.Pixmap(data)
            alpha, side = bool(pix.alpha), max(pix.width, pix.height)
            k = min(1, 480 / side) * side / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(k, k), colorspace=fitz.csRGB, alpha=alpha)
        out = pix.tobytes("png") if alpha else pix.tobytes("jpg", jpg_quality=60)
        return out if len(out) < len(data) else data
    except Exception:  # noqa: BLE001
        return data


_photo_tasks: set = set()  # kept here, or Python may drop a running one


def in_background(work: Any) -> None:
    task = asyncio.create_task(work)
    _photo_tasks.add(task)
    task.add_done_callback(_photo_tasks.discard)


async def take_new_skus(found: List[Any]) -> None:
    """Owner (26 Dec 2026): SKUs that came into the Business OS and aren't in Products yet wait there for their details.
    Nothing saved here is changed, and one written with other capitals or spaces is the same SKU."""
    rows = {(m, sku_key(s)): (m, " ".join(s.split())[:120], str(t or "")[:300]) for m, s, t in found
            if isinstance(s, str) and sku_key(s) and m in ("meesho", "flipkart", "")}
    if rows:
        await db().execute(
            "INSERT INTO label_new_skus (marketplace, sku, title, seen, source) SELECT f.m, f.s, f.t, 0, 'bos' "
            "FROM unnest($1::text[], $2::text[], $3::text[]) AS f(m, s, t) "
            f"WHERE NOT EXISTS (SELECT 1 FROM catalogue_products c WHERE {SKU_KEY.format('c.sku')} = {SKU_KEY.format('f.s')} AND f.m IN ('', c.marketplace)) "
            f"AND NOT EXISTS (SELECT 1 FROM label_new_skus n WHERE {SKU_KEY.format('n.sku')} = {SKU_KEY.format('f.s')} AND f.m IN ('', n.marketplace)) "
            "ON CONFLICT DO NOTHING", *(list(x) for x in zip(*rows.values())))


async def label_counts() -> Dict[Tuple[str, str], int]:
    """How many labels were uploaded for each SKU of each marketplace."""
    return {(r["channel"], r["sku"]): r["n"] for r in await db().fetch(
        "SELECT channel, lower(sku) AS sku, count(*) AS n FROM label_record WHERE sku <> '' GROUP BY 1, 2")}


def label_filter(q: str, sku: str, channel: str, shop: str, pay: str, start: str, end: str) -> Tuple[str, List[Any]]:
    conds, args = [], []

    def add(cond: str, value: Any) -> None:
        args.append(value)
        conds.append(cond.replace("?", f"${len(args)}"))
    if channel:
        add("channel = ?", channel)
    if shop:
        add("shop = ?", shop)
    if sku:
        add("lower(sku) = lower(?)", sku.strip())
    if pay:
        add("pay = ?", pay)
    for value, sign in ((start, ">="), (end, "<=")):
        if value:
            try:
                add(f"(first_seen AT TIME ZONE 'Asia/Kolkata')::date {sign} ?", date.fromisoformat(value))
            except ValueError:
                raise HTTPException(400, "start and end must be dates like 2026-12-26.") from None
    for word in q[:100].split():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        add("(concat_ws(' ', order_id, code, sku, title, buyer, custom, city, pincode) ILIKE ? OR order_key IN "
            "(SELECT upper(replace(order_id, '-', '_')) FROM orders WHERE product_name ILIKE ? OR charm ILIKE ?) OR (order_key, code) IN "
            "(SELECT order_key, code FROM label_full WHERE body ILIKE ? OR array_to_string(said, ' ') ILIKE ?))", like)
    return (" WHERE " + " AND ".join(conds)) if conds else "", args


async def last_asked() -> float:
    """When the Business OS was last asked for its SKUs, in seconds."""
    await load_photos()
    return _photos["asked"]


PACKET_WAYS = {"sent": "out", "cancelled": "out", "rto": "back", "return": "back", "back": "back"}


async def own_codes(codes: Iterable[Any]) -> List[str]:
    """The numbers that packets have here. The OS may name a packet by its order ID, this app by its barcode number."""
    said, own = [re.sub(r"\s", "", str(c or "")).upper() for c in codes], {}
    for r in await db().fetch("SELECT order_key, code FROM label_record WHERE order_key = ANY($1::text[])", [c.replace("-", "_") for c in said]):
        own[r["order_key"]] = r["code"] or own.get(r["order_key"]) or r["order_key"]
    return [own.get(c.replace("-", "_"), c) for c in said]


async def take_back(found: Iterable[Tuple[Any, Any, datetime]]) -> None:
    """Scans that were taken back in the Business OS: (code, 'out' or 'back', when). One that was scanned here after that stays."""
    found = list(found)
    rows = [(c, way, at) for c, (_, way, at) in zip(await own_codes(x[0] for x in found), found)]
    if rows:
        await db().executemany("DELETE FROM packet_scans p WHERE code = $1 AND way = $2 AND kind <> 'cancelled' AND (who = 'os' OR at < $3) "
                               "AND NOT EXISTS (SELECT 1 FROM packet_changes c WHERE c.code = p.code AND c.way = p.way)", rows)


async def take_packets(found: Iterable[Any]) -> int:
    """Scans of the CELED Business OS: [code, kind, marketplace, day]. What was scanned here stays as it is, only a label marked here
    as cancelled counts as sent when its packet left all the same. A packet whose change here is still on its way there is left alone."""
    found, rows, today = list(found), {}, shop_today()
    for code, (_, kind, channel, day) in zip(await own_codes(x[0] for x in found), found):
        try:
            when = date.fromisoformat(str(day)[:10])
        except ValueError:
            continue
        if kind in PACKET_WAYS and kind != "cancelled" and re.fullmatch(r"[A-Z0-9_./-]{5,60}", code) and when <= today:
            rows[(code, PACKET_WAYS[kind])] = (code, PACKET_WAYS[kind], kind, channel if channel in ("flipkart", "meesho", "amazon") else "", when)
    if rows:
        await db().executemany(
            "INSERT INTO packet_scans (code, way, kind, channel, day, at, who) SELECT $1::text, $2::text, $3::text, $4::text, $5::date, "
            "($5::date + time '12:00') AT TIME ZONE 'Asia/Kolkata', 'os' WHERE NOT EXISTS (SELECT 1 FROM packet_changes c WHERE c.code = $1 AND c.way = $2) "
            "ON CONFLICT (code, way) DO UPDATE SET kind = EXCLUDED.kind, day = EXCLUDED.day, who = 'os' "
            "WHERE packet_scans.kind = 'cancelled' OR (packet_scans.who = 'os' AND packet_scans.kind <> EXCLUDED.kind)", list(rows.values()))
    return len(rows)


async def labels_by_code(said: str) -> List[Any]:
    """The labels that a scanner's text belongs to, whichever code of the label it read (owner, 29 Dec 2026): the courier's barcode,
    an order ID, or any other number that a barcode or square code of the label holds. One parcel can hold several orders."""
    parts = label_full.pieces(said)
    rows = await db().fetch("SELECT * FROM label_record WHERE code = ANY($1::text[]) OR order_key = ANY($2::text[]) "
                            "OR regexp_replace(order_key, '_\\d{1,2}$', '') = ANY($2::text[]) ORDER BY (code = ANY($1::text[])) DESC, last_seen DESC LIMIT 10",
                            parts, [p.replace("-", "_") for p in parts])
    if not rows:
        rows = await db().fetch("SELECT r.* FROM label_full f JOIN label_record r USING (order_key, code) WHERE f.codes && $1::text[] "
                                "ORDER BY r.last_seen DESC LIMIT 10", parts)
        if len({r["code"] or r["order_key"] for r in rows}) > 1:  # a number that several parcels carry says nothing
            return []
    return rows


def not_a_label(said: str) -> str:
    """What to tell the person who scanned a square code that no saved label has. '' for a normal barcode number."""
    if "|" in said or re.search(r"_\d{3}_V$", said) or said.upper().startswith("UPI:"):
        return ("This square code isn't saved: the label was uploaded before 29 Dec 2026. Scan its long barcode, "
                "or upload its PDF again in Label Studio.")
    return ""


async def orders_of(order_ids: Iterable[str]) -> label_orders.Saved:
    """The saved orders that can belong to these labels (the first 8 digits decide what is read)."""
    starts = {d[:8] for d in (id_digits(o or "") for o in order_ids) if len(d) >= 8}
    return label_orders.Saved([dict(o) for o in await db().fetch(
        "SELECT * FROM orders WHERE left(regexp_replace(order_id, '\\D', '', 'g'), 8) = ANY($1::text[]) ORDER BY created_at DESC",
        list(starts))] if starts else [])


async def label_details(rows: List[Any]) -> List[Dict[str, Any]]:
    """Labels of the Label Record as the app shows them. The name, the charm and the order date may have been saved in the
    order after the label was made."""
    later = await orders_of(r["order_id"] for r in rows if not r["custom"] or not r["order_day"])
    out = []
    for r in rows:
        order = later.find(r["order_id"], r["channel"]) if r["order_id"] else None
        ordered = r["order_day"] or (order or {}).get("order_date")
        out.append({**{k: r[k] for k in ("order_id", "code", "channel", "shop", "pay", "sku", "qty", "buyer", "address", "city", "state",
                                         "pincode", "file")},
                    "key": r["order_key"], "title": re.sub(r"\s*\[set:[^\]]*\]\s*", " ", r["title"], flags=re.I).strip(),
                    "custom": r["custom"] or label_sync.custom_text([order] if order else []), "photo": photo_of(r["sku"], r["asin"]),
                    "order_day": ordered.isoformat() if ordered else "",
                    "day": r["first_seen"].astimezone(label_orders.IST).date().isoformat()})
    return out


async def share_worker() -> None:
    """Owner (29 Dec 2026): the two apps are kept the same regularly, without anybody opening a page. Labels go out by themselves
    (label_sync_worker); this brings the Business OS's new SKUs, photos and barcode numbers in when their time has come."""
    first = True
    while True:
        try:
            if first:
                await list_label_skus()
                first = False
            await fresh_photos()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Share worker error")
        await asyncio.sleep(SHARE_LOOK_S)

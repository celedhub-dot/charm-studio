"""Labels for the CELED Business OS (owner, 26 Dec 2026). An upload first goes into label_outbox, then a worker sends it, so
nothing is lost when the Business OS is away or this server restarts. A problem here never stops Label Studio."""
import asyncio
import hashlib
import uuid
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

import httpx

import label_text
import label_sync
from core import _decrypt_or_none, breathe, db, log, now_utc
from customer_list import label_customer
from labels import open_pdf


_label_sync_wake = asyncio.Event()
LABEL_SYNC_WAIT_S = 60


async def business_os() -> Optional[Dict[str, str]]:
    """{url, key} of the connected Business OS, or None. Read from the database each time: two servers may share it."""
    saved = await db().fetchval("SELECT value FROM app_settings WHERE key = 'business_os'")
    key = _decrypt_or_none(saved["key_enc"]) if isinstance(saved, dict) and saved.get("url") and saved.get("key_enc") else None
    return {"url": saved["url"], "key": key} if key else None


def label_sync_row(page: int, text: str, detected: List[str], title: str, qty: int, hit: Optional[Dict[str, Any]],
                   ordered: Optional[date], pix: Any, barcode: str = "") -> Dict[str, Any]:
    code = label_sync.tracking_of(text) or barcode
    who = label_customer(text, title, qty, hit)
    order_id = label_sync.order_of(detected, text, code)
    return {"page": page, "order_id": order_id, "code": code, "channel": label_sync.market_of(who["marketplace"], order_id, text),
            "mark": "" if order_id or code else hashlib.sha256(pix.samples).hexdigest(), "sku": who["sku"] or label_sync.long_sku(text), "title": who["product"],
            "qty": who["qty"], "shop": who["shop"], "pay": who["payment"], "buyer": who["buyer_name"], "address": who["address"],
            "city": who["city"], "state": who["state"], "pincode": who["pincode"], "order_day": ordered.isoformat() if ordered else None,
            "at": now_utc().isoformat()}


def printed_rows(labels: List[tuple], page_names: Dict[int, tuple]) -> List[Dict[str, Any]]:
    rows = []
    for i, (orders, *_rest) in page_names.items():
        text, detected = labels[i][0], labels[i][1]
        order_id = label_sync.order_of(detected, text, label_sync.tracking_of(text))
        custom = label_sync.custom_text(orders)
        if order_id and custom:
            rows.append({"order_id": order_id, "channel": label_sync.market_of(label_text.label_sku(text)[1], order_id, text), "custom": custom})
    return rows


def with_codes(rows: List[Dict[str, Any]], codes: Iterable[List[str]]) -> List[Dict[str, Any]]:
    """Each label with what its other barcodes and square codes read, so that a scan of any of them finds the packet and counts
    it once (owner, 30 Dec 2026)."""
    return [{**r, "also": [c for c in own if c != r["code"]]} for r, own in zip(rows, codes)]


async def recorded_labels() -> List[Dict[str, Any]]:
    """Every label of the Label Record that has a barcode number, for a Business OS that is newly connected."""
    rows = await db().fetch("SELECT r.*, COALESCE(f.codes, '{}') AS codes FROM label_record r LEFT JOIN label_full f USING (order_key, code) "
                            "WHERE r.code <> '' ORDER BY r.first_seen")
    keep = ("order_id", "code", "channel", "sku", "asin", "title", "qty", "shop", "pay", "buyer", "address", "city", "state", "pincode", "custom")
    return with_codes([{"page": 0, **{k: r[k] for k in keep}, "order_day": r["order_day"].isoformat() if r["order_day"] else None,
                        "at": r["first_seen"].isoformat()} for r in rows], [list(r["codes"]) for r in rows])


async def queue_labels(kind: str, rows: List[Dict[str, Any]], filename: str, pdf: Optional[bytes] = None) -> str:
    """Puts labels in the outbox. Returns its ID, '' when the Business OS isn't connected or saving failed."""
    try:
        if not rows or not await business_os():
            return ""
        box = str(uuid.uuid4())
        await db().execute("INSERT INTO label_outbox (id, kind, file, rows, pdf) VALUES ($1, $2, $3, $4, $5)", box, kind, filename[:200], rows, pdf)
        _label_sync_wake.set()
        return box
    except Exception:  # noqa: BLE001
        log.exception("Keeping labels for the Business OS failed")
        return ""


class LabelSyncRefused(Exception):
    pass


async def post_labels(client: httpx.AsyncClient, link: Dict[str, str], body: Dict[str, Any]) -> Dict[str, Any]:
    r = await client.post(f"{link['url']}/api/labelsin", json=body, headers={"Authorization": f"Bearer {link['key']}"})
    if r.status_code == 401:
        raise LabelSyncRefused("The Business OS no longer accepts this connection. Connect Label Studio again there.")
    if r.status_code != 200:
        raise RuntimeError(f"The Business OS answered with error {r.status_code}.")
    return r.json()


async def send_labels(link: Dict[str, str], job: Dict[str, Any]) -> Dict[str, int]:
    """Sends one upload in small messages. The Business OS knows a message that comes twice by its batch and page."""
    done = {"saved": 0, "twice": 0}
    base = {"batch": job["id"], "file": job["file"], "printed": job["kind"] == "printed", "history": job["kind"] == "history"}
    doc = open_pdf(job["pdf"]) if job["pdf"] else None
    try:
        async with httpx.AsyncClient(timeout=55) as client:
            part: List[Dict[str, Any]] = []

            async def flush() -> None:
                if part:
                    got = await post_labels(client, link, {**base, "rows": part})
                    for k in done:
                        done[k] += int(got.get(k) or 0)
                    part.clear()

            for row in job["rows"]:
                part.append(label_sync.with_pdf(row, doc) if doc else row)
                if doc:
                    await breathe()
                if label_sync.full(part):
                    await flush()
            await flush()
    finally:
        if doc:
            doc.close()
    return done


async def run_label_outbox() -> int:
    """Sends what is due, one upload at a time. Returns how many went out."""
    link, sent = await business_os(), 0
    while link:
        job = await db().fetchrow(
            "UPDATE label_outbox SET next_at = now() + interval '10 minutes', tries = tries + 1 WHERE id = (SELECT id FROM label_outbox "
            "WHERE done_at IS NULL AND next_at <= now() ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *")
        if not job:
            break
        try:
            done = await send_labels(link, dict(job))
            # the labels are in the Business OS now: only the count stays here, for a week
            await db().execute("UPDATE label_outbox SET done_at = now(), result = $2, pdf = NULL, rows = '[]'::jsonb, error = '' WHERE id = $1", job["id"], done)
            sent += 1
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            refused = isinstance(exc, LabelSyncRefused)
            log.warning("Labels not sent to the Business OS (try %s): %s", job["tries"], str(exc)[:200] or type(exc).__name__)
            wait = 3600 if refused else min(3600, 30 * 2 ** min(job["tries"], 7))
            await db().execute("UPDATE label_outbox SET error = $2, next_at = now() + make_interval(secs => $3) WHERE id = $1", job["id"],
                               str(exc)[:200] or "No answer", float(wait))
            if refused:
                break
    await db().execute("DELETE FROM label_outbox WHERE done_at < now() - interval '7 days' OR created_at < now() - interval '30 days'")
    return sent


async def label_sync_worker() -> None:
    while True:
        try:
            _label_sync_wake.clear()
            await run_label_outbox()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Label sync worker error")
        try:
            await asyncio.wait_for(_label_sync_wake.wait(), LABEL_SYNC_WAIT_S)
        except asyncio.TimeoutError:
            pass

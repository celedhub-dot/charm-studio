"""Packet scans and SKU items, between this app and the CELED Business OS (owner, 30 Dec 2026): a packet that is scanned in one app
counts in both, and what each SKU holds reaches the Business OS without anybody signing in there. Both go over the connection of the
labels (business_os). A problem here never stops a scan."""
import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict

import httpx

from business_os import business_os
from core import db, log, now_utc, save_setting
from label_orders import IST
from label_record import NotShared, fresh_photos, last_asked, take_back, take_packets, why_not_shared
from products import product_table

EXCHANGE_LOOK_S = 60  # new scans go out this often
LIST_S = 600  # the scans of the Business OS are asked for this often, while the team works
WORK_HOURS = range(9, 21)  # Indian time. At other times they come with its SKUs, every 3 hours: each question wakes its database
REST_S = 600  # after a try that failed
OLD_REST_S = 3600  # after the answer of a version that doesn't know the question
PART = 15  # scans in one message: the Business OS looks each packet up in its reports and labels, which takes a second or two
ITEMS_DAY_S = 86400  # unchanged items are sent again after a day, so that the Business OS knows that the connection is alive
_state: Dict[str, Any] = {"read": False, "url": "", "sent": "", "took": "", "error": "", "refused": "", "items": "", "items_sign": ""}
_due: Dict[str, Any] = {"hold": 0.0, "list": 0.0, "items": 0.0, "stamp": None}  # these may start anew with the server
_lock = asyncio.Lock()


async def scan_changed(code: str, way: str) -> None:
    """A packet was scanned here or taken back. What to send is looked up when it goes out, so the last state counts."""
    await db().execute("INSERT INTO packet_changes (code, way) VALUES ($1, $2) ON CONFLICT (code, way) DO UPDATE SET at = clock_timestamp()", code, way)


async def exchange_state() -> Dict[str, Any]:
    if not _state["read"]:
        _state.update(await db().fetchval("SELECT value FROM app_settings WHERE key = 'business_os_exchange'") or {}, read=True)
    return _state


async def _keep(**new: Any) -> None:
    if any(_state.get(k) != v for k, v in new.items()):
        _state.update(new)
        await save_setting("business_os_exchange", {k: v for k, v in _state.items() if k != "read"})


async def _ask(client: httpx.AsyncClient, link: Dict[str, str], what: str, body: Dict[str, Any]) -> Dict[str, Any]:
    r = await client.post(f"{link['url']}/api/{what}", json=body, headers={"Authorization": f"Bearer {link['key']}"})
    if r.status_code != 200:
        if r.status_code in (401, 404):
            _due["hold"] = time.time() + OLD_REST_S
        raise NotShared(why_not_shared(r))
    return r.json()


async def _scans(client: httpx.AsyncClient, link: Dict[str, str], listed: bool) -> None:
    """Sends what changed here and, with listed, takes over what changed there."""
    while True:
        changes = await db().fetch(
            "SELECT c.code, c.way, c.at AS changed, p.kind, p.at, COALESCE(NULLIF(l.channel, ''), p.channel) AS channel FROM packet_changes c "
            "LEFT JOIN packet_scans p USING (code, way) LEFT JOIN LATERAL (SELECT channel FROM label_record r WHERE r.code = c.code OR r.order_key = c.code "
            f"ORDER BY r.last_seen DESC LIMIT 1) l ON true ORDER BY c.at LIMIT {PART}")
        if not changes and not listed:
            return
        more = len(changes) == PART
        got = await _ask(client, link, "labelscans", {
            "scans": [[r["code"], r["kind"], r["channel"], r["at"].isoformat()] for r in changes if r["kind"] and r["kind"] != "cancelled"],
            "gone": [[r["code"], r["way"]] for r in changes if not r["kind"]], "list": listed and not more})
        # one that changed again in the meantime stays, and goes out once more
        await db().executemany("DELETE FROM packet_changes WHERE code = $1 AND way = $2 AND at = $3", [(r["code"], r["way"], r["changed"]) for r in changes])
        refused = [str(why) for _, why in got.get("refused") or []]
        if refused:
            log.warning("The Business OS could not save %s scans: %s", len(refused), refused[0][:200])
        if changes:
            await _keep(sent=now_utc().isoformat(), refused=f"{len(refused)} of the last scans could not be saved there: {refused[0][:200]}" if refused else "", error="")
        if more:
            continue
        if listed:
            await take_back((c, w, datetime.fromtimestamp(ms / 1000, timezone.utc)) for c, w, ms in got.get("gone") or [])
            await take_packets(got.get("packets") or [])
            await _keep(took=now_utc().isoformat(), error="")
            if float(got.get("news") or 0) / 1000 > await last_asked():
                await fresh_photos(now=True, gap=60)  # it read new reports: its new SKUs and barcode numbers come over at once
        return


async def _items(client: httpx.AsyncClient, link: Dict[str, str], now: bool) -> None:
    """The item names that the team can choose from, and what each SKU holds: sent after a change, else once a day."""
    names = sorted(n for n, _ in product_table().values())
    stamp = (tuple(await db().fetchrow("SELECT count(*), max(updated_at) FROM catalogue_products")), len(names), hash(tuple(names)))
    fresh = _state["items"] and time.time() - datetime.fromisoformat(_state["items"]).timestamp() < ITEMS_DAY_S
    if stamp == _due["stamp"] and fresh and not now:
        return
    rows = [[r["sku"], r["products_fixed"]] for r in await db().fetch(
        "SELECT sku, products_fixed FROM catalogue_products WHERE products_fixed <> '' AND sku <> '' ORDER BY sku, marketplace, shop, product_id")]
    sign = hashlib.sha256(json.dumps([names, rows]).encode()).hexdigest()
    if sign != _state["items_sign"] or not fresh or now:
        await _ask(client, link, "labelitems", {"names": names, "listings": rows})
        await _keep(items=now_utc().isoformat(), items_sign=sign, error="")
    _due["stamp"] = stamp


async def exchange(now: bool = False) -> None:
    """One round. now: the Sync now button."""
    async with _lock:
        await exchange_state()
        link, clock = await business_os(), time.time()
        if not link or (clock < _due["hold"] and not now):
            return
        if _state["url"] != link["url"]:  # another Business OS than before: it gets the scans of the last days too
            await db().execute("INSERT INTO packet_changes (code, way) SELECT code, way FROM packet_scans WHERE who <> 'os' AND kind <> 'cancelled' "
                               "AND at > now() - interval '14 days' ON CONFLICT DO NOTHING")
            await _keep(url=link["url"], items="", items_sign="")
            _due.update(list=0.0, items=0.0)
        listed = now or (clock >= _due["list"] and now_utc().astimezone(IST).hour in WORK_HOURS)
        if not (listed or clock >= _due["items"] or await db().fetchval("SELECT EXISTS (SELECT 1 FROM packet_changes)")):
            return
        try:
            async with httpx.AsyncClient(timeout=55) as client:
                await _scans(client, link, listed)
                if listed:
                    _due["list"] = clock + LIST_S
                if now or clock >= _due["items"]:
                    await _items(client, link, now)
                    _due["items"] = clock + LIST_S
        except Exception as exc:  # noqa: BLE001
            _due["hold"] = max(_due["hold"], time.time() + REST_S)
            log.warning("Scans and items not exchanged with the Business OS: %s", str(exc)[:200] or type(exc).__name__)
            await _keep(error=str(exc) if isinstance(exc, NotShared) else "The online CELED OS didn't answer.")


async def exchange_worker() -> None:
    while True:
        try:
            await exchange()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Exchange worker error")
        await asyncio.sleep(EXCHANGE_LOOK_S)

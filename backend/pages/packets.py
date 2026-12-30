"""Packets on the Dashboard and the Scan to Chat page (owner, 29 Dec 2026): scan one out, scan one that came back, and the labels
whose packet still waits."""
import asyncio
import re
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

import packets
from core import db
from label_record import PACKET_WAYS, labels_by_code, not_a_label
from logins import api, current_user
from order_ids import shop_today
from os_exchange import scan_changed


class PacketIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=2000)
    kind: Literal["sent", "cancelled", "rto", "return"]
    # only for a packet whose label isn't in the Label Database
    channel: Literal["", "flipkart", "meesho", "amazon"] = ""
    shop: Literal["", "celed", "meestuffs"] = ""


@api.get("/packets/counts")
async def packet_counts():
    """The last 7 days for each shop on each marketplace: labels, dispatched, return / RTO, and labels not dispatched yet."""
    return await packets.counts()


@api.get("/packets")
async def packet_list():
    return {"packets": await packets.packet_rows()}


@api.get("/packets/pending")
async def packets_pending(day: str = "", shop: Literal["", "celed", "meestuffs", "unknown"] = "",
                          market: Literal["", "flipkart", "meesho", "amazon", "unknown"] = "", limit: int = 50, offset: int = 0):
    try:
        when = date.fromisoformat(day) if day else None
    except ValueError:
        raise HTTPException(400, "day must be a date like 2026-12-29.") from None
    return await packets.pending(when, shop, market, max(1, min(limit, 100)), max(0, offset))


@api.post("/packets")
async def scan_packet(body: PacketIn):
    """One packet went out, came back, or will not go out (cancelled). result: new, changed, or twice (it was scanned before)."""
    found = await labels_by_code(body.code)
    if found:
        code = found[0]["code"] or found[0]["order_key"]
    else:
        code = re.sub(r"\s", "", body.code).upper()
        if not_a_label(code) or not re.fullmatch(r"[A-Z0-9_./-]{5,60}", code):
            raise HTTPException(404, not_a_label(code) or "This is not the barcode of a packet. Scan the long barcode with the tracking number.")
    way = PACKET_WAYS[body.kind]
    old = await db().fetchrow("SELECT kind, day FROM packet_scans WHERE code = $1 AND way = $2", code, way)
    if old and body.kind == "cancelled" and old["kind"] == "sent":
        raise HTTPException(409, "This packet was already scanned as dispatched.")
    result = "new" if not old else "twice" if old["kind"] == body.kind else "changed"
    # a packet keeps the day of its first scan; one that was marked as cancelled leaves today
    await db().execute(
        "INSERT INTO packet_scans (code, way, kind, channel, shop, day, who) VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT (code, way) DO UPDATE SET "
        "kind = EXCLUDED.kind, channel = COALESCE(NULLIF(EXCLUDED.channel, ''), packet_scans.channel), shop = COALESCE(NULLIF(EXCLUDED.shop, ''), packet_scans.shop), "
        "day = CASE WHEN packet_scans.kind = 'cancelled' AND EXCLUDED.kind = 'sent' THEN EXCLUDED.day ELSE packet_scans.day END, "
        "at = CASE WHEN packet_scans.kind = 'cancelled' AND EXCLUDED.kind = 'sent' THEN now() ELSE packet_scans.at END",
        code, way, body.kind, body.channel or ("flipkart" if code.startswith("FMP") else ""), body.shop, shop_today(), current_user.get())
    # it counts in the Business OS too; a packet that will not go out is only a mark on this app's own list
    rows, _ = await asyncio.gather(packets.packet_rows(code), scan_changed(code, way) if body.kind != "cancelled" else asyncio.sleep(0))
    row = next(r for r in rows if r["way"] == way)
    return {**row, "result": result}


@api.delete("/packets")
async def remove_packet(code: str, way: Literal["out", "back"]):
    """Takes back a wrong scan, in the Business OS too. The label stays."""
    if await db().fetchval("DELETE FROM packet_scans WHERE code = $1 AND way = $2 RETURNING kind", code, way) not in (None, "cancelled"):
        await scan_changed(code, way)
    return {"ok": True}
